import pytest

from shotledger.scraper import fetch_report, ReportFetchError
from shotledger.urlutil import parse_share_url
from conftest import SHARE_URL, REPORT_ID


def make_fake_post(payload, status=200, calls=None):
    def fake_post(url, json=None, timeout=None, headers=None):
        if calls is not None:
            calls.append((url, json))

        class Resp:
            def __init__(self):
                self.status_code = status
            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")
            def json(self):
                return payload
        return Resp()
    return fake_post


def test_fetch_report_posts_report_id_and_normalization(sample_report):
    calls = []
    ref = parse_share_url(SHARE_URL)
    payload = fetch_report(ref, post=make_fake_post(sample_report, calls=calls))
    url, body = calls[0]
    assert url == "https://golf-player-activities.trackmangolf.com/api/reports/getreport"
    assert body["ReportId"] == REPORT_ID
    assert body["BallType"] == "Premium"
    assert body["Altitude"] == 0.0
    assert body["Temperature"] == 25.0
    assert payload["Id"] == REPORT_ID


def test_fetch_report_allows_none_normalization(sample_report):
    calls = []
    ref = parse_share_url("https://web-dynamic-reports.trackmangolf.com/?r=xyz")
    fetch_report(ref, post=make_fake_post(sample_report, calls=calls))
    _, body = calls[0]
    assert body == {"ReportId": "xyz", "Altitude": None, "Temperature": None, "BallType": None}


def test_fetch_report_http_error_raises_clean_error():
    ref = parse_share_url(SHARE_URL)
    with pytest.raises(ReportFetchError):
        fetch_report(ref, post=make_fake_post({}, status=404))


def test_fetch_report_empty_body_raises_clean_error():
    ref = parse_share_url(SHARE_URL)
    with pytest.raises(ReportFetchError):
        fetch_report(ref, post=make_fake_post({}, status=200))
