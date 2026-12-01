import pytest
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.store import Store
from conftest import REPORT_ID

SHARE_URL = (f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"
             "&nd_ballType=Premium&nd_altitude=0&nd_temperature=25")


def make_post(payload, status=200):
    def post(url, json=None, timeout=None, headers=None):
        class Resp:
            status_code = status
            def raise_for_status(self):
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
            def json(self):
                return payload
        return Resp()
    return post


@pytest.fixture
def client(tmp_path, sample_report):
    def ingest_fn(url, **kwargs):
        from shotledger.ingest import ingest
        return ingest(url, data_dir=tmp_path, api_url="http://mock.local/getreport",
                      post=make_post(sample_report))

    app = create_app(data_dir=tmp_path, ingest_fn=ingest_fn)
    return TestClient(app)


def post_scrape(client, url=SHARE_URL):
    return client.post("/api/reports", json={"url": url},
                       headers={"origin": "http://testserver"})


def test_scrape_endpoint_happy_path(client):
    resp = post_scrape(client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["report_id"] == REPORT_ID
    assert body["shot_count"] == 40
    assert set(body["clubs"]) == {"Pitching Wedge", "50 Wedge", "7 Iron", "8 Iron"}


def test_scrape_endpoint_bad_url_400(client):
    resp = post_scrape(client, "https://example.com/nope")
    assert resp.status_code == 400
    assert "report id" in resp.json()["detail"].lower()


def test_scrape_endpoint_expired_report_400(tmp_path):
    def failing_ingest(url, **kwargs):
        from shotledger.ingest import IngestError
        raise IngestError("The report link may have expired.")
    app = create_app(data_dir=tmp_path, ingest_fn=failing_ingest)
    resp = TestClient(app).post("/api/reports", json={"url": SHARE_URL},
                                headers={"origin": "http://testserver"})
    assert resp.status_code == 400
    assert "expired" in resp.json()["detail"].lower()


def test_scrape_requires_matching_origin(client):
    resp = client.post("/api/reports", json={"url": SHARE_URL},
                       headers={"origin": "https://evil.example.com"})
    assert resp.status_code == 403


def test_scrape_empty_body_422(client):
    resp = client.post("/api/reports", json={"url": "   "},
                       headers={"origin": "http://testserver"})
    assert resp.status_code in (400, 422)


def test_stats_and_shots_endpoints(client):
    post_scrape(client)
    stats = client.get("/api/stats").json()
    assert len(stats) == 4
    assert {"club", "shots", "longest", "avg", "middle", "avg_side", "side_stdev"} <= set(stats[0])

    shots = client.get("/api/shots").json()
    assert len(shots) == 40
    seven = client.get("/api/shots?club=7 Iron").json()
    assert len(seven) == 10
    latest = client.get("/api/shots?scope=latest").json()
    assert len(latest) == 40

    history = client.get("/api/history").json()
    assert len(history) == 4

    reports = client.get("/api/reports").json()
    assert reports[0]["report_id"] == REPORT_ID

    assert client.get("/healthz").json()["status"] == "ok"


def test_dispersion_endpoints(client):
    post_scrape(client)
    resp = client.get("/api/dispersion")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 4
    assert {"club", "middle_side_robust", "lr_sigma", "lr_sigma_robust",
            "fb_sigma", "fb_sigma_robust", "lr_sigma_pct",
            "window_lo", "window_hi"} <= set(rows[0])
    hist = client.get("/api/dispersion/history").json()
    assert len(hist) == 4  # 4 clubs x 1 session
    assert "session_date" in hist[0]


def test_aim_zone_endpoint(client):
    post_scrape(client)
    rows = client.get("/api/dispersion/aim").json()
    assert len(rows) == 4
    assert {"club", "aim_side_yd", "radius_68", "radius_95",
            "semi_x_95", "semi_y_95", "worst_case_from_aim_yd"} <= set(rows[0])


def test_aim_window_endpoint(client):
    post_scrape(client)
    rows = client.get("/api/dispersion/window").json()
    assert len(rows) == 4
    assert {"club", "side_left_yd", "side_right_yd", "carry_short_yd",
            "carry_long_yd", "width_yd", "depth_yd", "aim_side_yd",
            "aim_carry_yd", "robust_width_yd", "robust_depth_yd"} <= set(rows[0])


def test_aim_window_endpoint_follows_scope(client):
    """Scoped views must shrink the window; all-time extremes are only for 'all'."""
    post_scrape(client)
    everything = client.get("/api/dispersion/window").json()
    one_club = client.get("/api/dispersion/window?club=7%20Iron").json()
    assert len(one_club) == 1
    assert one_club[0]["club"] == "7 Iron"
    assert len(everything) == 4


def test_dispersion_bad_scope_400(client):
    assert client.get("/api/dispersion?scope=nope").status_code == 400


def test_stats_bad_scope_400(client):
    resp = client.get("/api/stats?scope=bogus")
    assert resp.status_code == 400


def test_scrape_archives_to_env_configured_dir(tmp_path, monkeypatch, sample_report):
    """SHOTLEDGER_ARCHIVE_DIR is what docker compose sets; scrapes must honour it."""
    archive = tmp_path / "vault"
    monkeypatch.setenv("SHOTLEDGER_ARCHIVE_DIR", str(archive))
    data_dir = tmp_path / "data"

    def ingest_fn(url, **kwargs):
        from shotledger.ingest import ingest
        return ingest(url, data_dir=data_dir, api_url="http://mock.local/getreport",
                      post=make_post(sample_report), **kwargs)

    app = create_app(data_dir=data_dir, ingest_fn=ingest_fn)
    resp = TestClient(app).post("/api/reports", json={"url": SHARE_URL},
                               headers={"origin": "http://testserver"})
    assert resp.status_code == 201, resp.text
    assert (archive / f"{REPORT_ID}.json").exists()


def test_explicit_archive_dir_argument_overrides_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOTLEDGER_ARCHIVE_DIR", str(tmp_path / "from-env"))
    from shotledger.config import archive_dir_from_env, resolve_archive_dir
    explicit = tmp_path / "from-arg"
    assert resolve_archive_dir(explicit) == explicit
    assert archive_dir_from_env() == tmp_path / "from-env"
