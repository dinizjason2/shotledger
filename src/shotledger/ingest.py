"""Shared scrape-and-store flow used by both the CLI and the web app."""

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .parser import parse_report
from .scraper import fetch_report, ReportFetchError
from .store import Store
from .urlutil import parse_share_url, ReportRef


class IngestError(Exception):
    """User-facing failure during scrape-and-store."""


@dataclass
class IngestResult:
    report_id: str
    shot_count: int
    session_date: str
    clubs: list = field(default_factory=list)
    url: str = ""


def ingest(share_url: str, data_dir: Path, api_url: str | None = None,
           post=None, archive_dir: Path | None = None) -> IngestResult:
    """Fetch a share report and append it to the database.

    Nothing is written unless fetch + parse fully succeed, so a failed
    scrape leaves the database and raw archive untouched. Idempotent:
    re-ingesting a report updates the same rows.

    `archive_dir` additionally writes the verbatim raw JSON outside `data_dir`,
    for long-term storage on separate media. Failures there are reported on
    stderr but never lose the scrape.
    """
    try:
        ref: ReportRef = parse_share_url(share_url)
    except ValueError as exc:
        raise IngestError(str(exc)) from exc
    try:
        payload = fetch_report(ref, post=post, api_url=api_url)
    except ReportFetchError as exc:
        raise IngestError(str(exc)) from exc

    shots = parse_report(payload, ball_type=ref.ball_type,
                         altitude=ref.altitude, temperature=ref.temperature)
    if not shots:
        raise IngestError(f"Report {ref.report_id} contained no usable shots.")
    session_date = max((s["session_date"] for s in shots if s["session_date"]), default="")

    data_dir = Path(data_dir)
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_json = json.dumps(payload)
    (raw_dir / f"{ref.report_id}.json").write_text(raw_json)
    if archive_dir:
        _archive(Path(archive_dir), ref.report_id, raw_json)

    store = Store(data_dir / "shotledger.db")
    store.upsert_report(
        ref.report_id, url=share_url,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        session_date=session_date, ball_type=ref.ball_type,
        altitude=ref.altitude, temperature=ref.temperature, shot_count=len(shots))
    store.append_shots(shots)

    return IngestResult(
        report_id=ref.report_id, shot_count=len(shots), session_date=session_date,
        clubs=sorted({s["club"] for s in shots}), url=share_url)


def _archive(archive_dir: Path, report_id: str, raw_json: str) -> None:
    """Copy raw JSON to long-term storage. Best-effort: the scrape is already
    committed to data_dir, so an unreadable mount (full NAS, wrong permissions,
    volume forgotten in a compose file) warns rather than fails."""
    try:
        archive_dir.mkdir(parents=True, exist_ok=True)
        (archive_dir / f"{report_id}.json").write_text(raw_json)
    except OSError as exc:
        print(f"warning: could not archive report {report_id} to {archive_dir}: {exc}",
              file=sys.stderr)
