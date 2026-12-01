import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.store import Store
from shotledger.ingest import ingest
from conftest import REPORT_ID

SHARE_URL = f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"


def make_ok_post(payload):
    def post(url, json=None, timeout=None, headers=None):
        class Resp:
            status_code = 200
            def raise_for_status(self):
                pass
            def json(self):
                return payload
        return Resp()
    return post


@pytest.fixture
def empty_client(tmp_path):
    app = create_app(data_dir=tmp_path, ingest_fn=lambda url, **kw: None)
    return TestClient(app)


@pytest.fixture
def loaded_client(tmp_path, sample_report):
    def ingest_fn(url, **kwargs):
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_ok_post(sample_report))
    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    c = TestClient(app)
    c.post("/api/reports", json={"url": SHARE_URL}, headers={"origin": "http://testserver"})
    return c


def test_overview_guides_when_empty(empty_client):
    resp = empty_client.get("/")
    assert resp.status_code == 200
    assert "scrape" in resp.text.lower()


def test_overview_shows_clubs_and_charts(loaded_client):
    resp = loaded_client.get("/")
    assert resp.status_code == 200
    for club in ("7 Iron", "8 Iron", "Pitching Wedge", "50 Wedge"):
        assert club in resp.text
    assert "plotly" in resp.text.lower()  # chart figures embedded
    assert "plotly-data" in resp.text or "Plotly.newPlot" in resp.text


def test_club_page(loaded_client):
    resp = loaded_client.get("/club/7 Iron")
    assert resp.status_code == 200
    assert "156.7" in resp.text  # avg carry from the fixture
    assert "Fixture Golf Club" in resp.text or "2026-12-01" in resp.text


def test_club_page_unknown_club_404(loaded_client):
    resp = loaded_client.get("/club/9 Iron")
    assert resp.status_code == 404


def test_trends_page(loaded_client):
    resp = loaded_client.get("/trends")
    assert resp.status_code == 200
    assert "carry" in resp.text.lower()


def test_shots_page_and_filters(loaded_client):
    resp = loaded_client.get("/shots")
    assert resp.status_code == 200
    assert "118.5" in resp.text  # a carry value, rounded for display
    filtered = loaded_client.get("/shots?club=7 Iron")
    assert filtered.status_code == 200
    assert filtered.text.count("7 Iron") >= 10


def test_shots_csv_export(loaded_client):
    resp = loaded_client.get("/shots.csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert resp.text.count("\n") == 41  # header + 40 rows


def test_scrape_page(loaded_client):
    resp = loaded_client.get("/scrape")
    assert resp.status_code == 200
    assert "<textarea" in resp.text


def test_report_page_for_session(loaded_client):
    resp = loaded_client.get(f"/report/{REPORT_ID}")
    assert resp.status_code == 200
    assert "40" in resp.text
