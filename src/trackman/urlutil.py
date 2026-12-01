"""Parsing of TrackMan share-report URLs."""

import re
from dataclasses import dataclass
from urllib.parse import urlparse, parse_qs

_REPORT_ID_RE = re.compile(r"^[0-9a-fA-F-]{8,}$")


@dataclass(frozen=True)
class ReportRef:
    report_id: str
    ball_type: str | None = None
    altitude: float | None = None
    temperature: float | None = None


def parse_share_url(url: str) -> ReportRef:
    """Extract the report id and normalization settings from a share URL.

    Accepts a full web-dynamic-reports URL (or a bare report id) and reads the
    ``r`` plus ``nd_ballType`` / ``nd_altitude`` / ``nd_temperature`` params.
    """
    url = url.strip()
    if "://" not in url:
        candidate = url
    else:
        query = parse_qs(urlparse(url).query)
        ids = query.get("r") or []
        if not ids:
            raise ValueError(
                "No report id found: expected an 'r=<id>' query parameter "
                "in the TrackMan share URL."
            )
        candidate = ids[0]
        return ReportRef(
            report_id=candidate,
            ball_type=(query.get("nd_ballType") or [None])[0],
            altitude=_to_float((query.get("nd_altitude") or [None])[0]),
            temperature=_to_float((query.get("nd_temperature") or [None])[0]),
        )
    if not _REPORT_ID_RE.match(candidate):
        raise ValueError(f"Could not find a TrackMan report id in: {url!r}")
    return ReportRef(report_id=candidate)


def _to_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None
