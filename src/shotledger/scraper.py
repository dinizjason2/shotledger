"""Fetch report JSON from the TrackMan reports API (no login required)."""

import requests

from .urlutil import ReportRef

DEFAULT_API_URL = "https://golf-player-activities.trackmangolf.com/api/reports/getreport"


class ReportFetchError(Exception):
    """Raised when a report cannot be fetched or is empty/expired."""


def _default_post(url, json, timeout, headers):
    resp = requests.post(url, json=json, timeout=timeout, headers=headers)
    resp.raise_for_status()

    class _R:
        status_code = resp.status_code

        def raise_for_status(self):
            pass

        @staticmethod
        def json():
            return resp.json()
    return _R()


def fetch_report(ref: ReportRef, post=None, api_url: str | None = None, timeout: float = 30.0):
    """POST to the reports API and return the raw report payload."""
    post = post or _default_post
    api_url = api_url or _api_url_from_env()
    body = {
        "ReportId": ref.report_id,
        "Altitude": ref.altitude,
        "Temperature": ref.temperature,
        "BallType": ref.ball_type,
    }
    headers = {
        "origin": "https://web-dynamic-reports.trackmangolf.com",
        "referer": "https://web-dynamic-reports.trackmangolf.com/",
        "user-agent": "shotledger/0.1",
    }
    try:
        resp = post(api_url, json=body, timeout=timeout, headers=headers)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001 - normalize all transport errors
        raise ReportFetchError(
            f"Could not fetch report {ref.report_id}: {exc}. "
            "The report link may have expired or the network may be unavailable."
        ) from exc
    if not isinstance(payload, dict) or not payload.get("StrokeGroups"):
        raise ReportFetchError(
            f"Report {ref.report_id} came back empty. The link may have expired, "
            "or no shots were included in it."
        )
    return payload


def _api_url_from_env() -> str:
    import os
    return os.environ.get("SHOTLEDGER_API_URL", DEFAULT_API_URL)
