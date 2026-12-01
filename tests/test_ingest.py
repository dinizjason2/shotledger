import json

import pytest

from shotledger.ingest import ingest, IngestError
from conftest import REPORT_ID


def make_post(payload, status=200, calls=None):
    def post(url, json=None, timeout=None, headers=None):
        if calls is not None:
            calls.append((url, json))

        class Resp:
            status_code = status
            def raise_for_status(self):
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
            def json(self):
                return payload
        return Resp()
    return post


API = "http://mock.local/getreport"


def test_ingest_stores_report_and_shots(tmp_path, sample_report):
    result = ingest(
        f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}&nd_ballType=Premium&nd_altitude=0&nd_temperature=25",
        data_dir=tmp_path, api_url=API, post=make_post(sample_report))
    assert result.report_id == REPORT_ID
    assert result.shot_count == 40
    assert result.session_date == "2026-12-01"
    assert set(result.clubs) == {"Pitching Wedge", "50 Wedge", "7 Iron", "8 Iron"}
    assert (tmp_path / "raw" / f"{REPORT_ID}.json").exists()

    from shotledger.store import Store
    shots = Store(tmp_path / "shotledger.db").load_shots()
    assert len(shots) == 40
    reports = Store(tmp_path / "shotledger.db").list_reports()
    assert reports.iloc[0]["shot_count"] == 40
    assert reports.iloc[0]["ball_type"] == "Premium"


def test_ingest_is_idempotent(tmp_path, sample_report):
    url = f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(sample_report))
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(sample_report))
    from shotledger.store import Store
    assert len(Store(tmp_path / "shotledger.db").load_shots()) == 40


def test_ingest_archives_raw_json_to_archive_dir(tmp_path, sample_report):
    archive = tmp_path / "vault"
    ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
           data_dir=tmp_path, api_url=API, post=make_post(sample_report),
           archive_dir=archive)
    archived = archive / f"{REPORT_ID}.json"
    assert archived.exists()
    assert json.loads(archived.read_text()) == sample_report


def test_ingest_creates_missing_archive_dir(tmp_path, sample_report):
    archive = tmp_path / "nested" / "vault"
    ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
           data_dir=tmp_path, api_url=API, post=make_post(sample_report),
           archive_dir=archive)
    assert (archive / f"{REPORT_ID}.json").exists()


def test_ingest_without_archive_dir_writes_nothing_extra(tmp_path, sample_report):
    ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
           data_dir=tmp_path, api_url=API, post=make_post(sample_report))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["raw", "shotledger.db"]


def test_unwritable_archive_dir_does_not_fail_ingest(tmp_path, sample_report, capsys):
    # A filled-up NAS must not cost us the scrape: data_dir is the source of truth.
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory")
    result = ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
                    data_dir=tmp_path, api_url=API, post=make_post(sample_report),
                    archive_dir=blocker / "vault")
    assert result.shot_count == 40
    assert (tmp_path / "raw" / f"{REPORT_ID}.json").exists()
    assert "could not archive" in capsys.readouterr().err.lower()


def test_archive_dir_written_on_reingest(tmp_path, sample_report):
    url = f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}"
    archive = tmp_path / "vault"
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(sample_report),
           archive_dir=archive)
    (archive / f"{REPORT_ID}.json").unlink()
    ingest(url, data_dir=tmp_path, api_url=API, post=make_post(sample_report),
           archive_dir=archive)
    assert (archive / f"{REPORT_ID}.json").exists()


def test_ingest_bad_url_raises_before_network(tmp_path, sample_report):
    calls = []
    with pytest.raises(IngestError):
        ingest("https://example.com/nope", data_dir=tmp_path, api_url=API,
               post=make_post(sample_report, calls=calls))
    assert calls == []  # no network attempt
    assert not (tmp_path / "raw").exists() or not list((tmp_path / "raw").glob("*.json"))


def test_ingest_fetch_failure_writes_nothing(tmp_path, sample_report):
    with pytest.raises(IngestError):
        ingest(f"https://web-dynamic-reports.trackmangolf.com/?r={REPORT_ID}",
               data_dir=tmp_path, api_url=API, post=make_post({}, status=404))
    assert not (tmp_path / "raw").exists() or not list((tmp_path / "raw").glob("*.json"))
    db = tmp_path / "shotledger.db"
    if db.exists():  # store may create the schema, but no shots
        from shotledger.store import Store
        assert Store(db).load_shots().empty
