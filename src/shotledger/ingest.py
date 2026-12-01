"""Shared scrape-and-store flow used by both the CLI and the web app."""

import json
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
           post=None) -> IngestResult:
    """Fetch a share report and append it to the database.

    Nothing is written unless fetch + parse fully succeed, so a failed
    scrape leaves the database and raw archive untouched. Idempotent:
    re-ingesting a report updates the same rows.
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
    (raw_dir / f"{ref.report_id}.json").write_text(json.dumps(payload))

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
