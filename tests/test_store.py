import pandas as pd
import pytest

from shotledger.store import Store

# minimal synthetic shot rows
def shot(shot_id, club="7 Iron", date="2026-12-01", carry=150.0, side=0.0,
         report="r1", spin=5000.0, club_speed=90.0):
    return {
        "report_id": report, "shot_id": shot_id, "session_date": date,
        "shot_time": f"{date}T10:00:00+00:00", "club": club, "ball_type": "Premium",
        "carry_yd": carry, "total_yd": carry + 5,
        "carry_side_yd": side, "total_side_yd": side + 1,
        "club_speed_mph": club_speed, "ball_speed_mph": 130.0, "spin_rate_rpm": spin,
        "launch_angle": 15.0, "dynamic_loft": 28.0, "face_angle": 0.0, "club_path": 0.0,
        "face_to_path": 0.0, "attack_angle": -2.0, "smash_factor": 1.48,
        "hang_time_s": 6.0, "impact_height": 0.0, "impact_offset": 0.0,
    }


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "shotledger.db")


def test_append_and_load_roundtrip(store):
    rows = [shot("a"), shot("b"), shot("c", club="PW")]
    store.upsert_report("r1", url="http://x", fetched_at="2026-12-01T12:00:00",
                        session_date="2026-12-01", ball_type="Premium",
                        altitude=0.0, temperature=25.0, shot_count=3)
    store.append_shots(rows)
    df = store.load_shots()
    assert len(df) == 3
    assert set(df["club"]) == {"7 Iron", "PW"}
    assert df["carry_yd"].sum() == 450.0


def test_reappend_same_report_is_idempotent(store):
    rows = [shot("a"), shot("b")]
    store.append_shots(rows)
    store.append_shots(rows)  # e.g. user re-scraped same URL
    assert len(store.load_shots()) == 2


def test_scope_latest_returns_only_newest_session(store):
    store.append_shots([shot("a", date="2026-11-01"), shot("b", date="2026-12-01")])
    df = store.load_shots(scope="latest")
    assert list(df["shot_id"]) == ["b"]


def test_scope_since_filters_by_date(store):
    store.append_shots([shot("a", date="2026-05-01"), shot("b", date="2026-11-01"),
                        shot("c", date="2026-12-01")])
    df = store.load_shots(scope="since", since="2026-11-01")
    assert set(df["shot_id"]) == {"b", "c"}


def test_scope_since_accepts_relative_window(store):
    from datetime import date, timedelta
    today = date.today()
    recent = (today - timedelta(days=3)).isoformat()
    old = (today - timedelta(days=400)).isoformat()
    store.append_shots([shot("a", date=old), shot("b", date=recent)])
    df = store.load_shots(scope="since", since="30d")
    assert set(df["shot_id"]) == {"b"}


def test_invalid_since_raises(store):
    with pytest.raises(ValueError):
        store.load_shots(scope="since", since="last week")


def test_rebuild_from_raw_dir(tmp_path):
    import json
    raw = tmp_path / "raw"
    raw.mkdir()
    # a tiny valid report payload
    payload = {
        "Id": "rep-x",
        "StrokeGroups": [{
            "Date": "2026-12-01", "Club": "7Iron", "Ball": "Premium",
            "Strokes": [{
                "Id": "s1", "Time": "2026-12-01T10:00:00", "Club": "7Iron",
                "Ball": "Premium",
                "Measurement": {"Carry": 140.0, "Total": 150.0, "CarrySide": 2.0,
                                 "TotalSide": 3.0, "ClubSpeed": 34.0, "BallSpeed": 50.0,
                                 "SpinRate": 5200.0},
            }],
        }],
        "Settings": {"HiddenShots": []},
        "Environment": {"Altitude": 0, "Temperature": 25},
        "Groups": [],
    }
    (raw / "rep-x.json").write_text(json.dumps(payload))
    store = Store(tmp_path / "shotledger.db")
    count = store.rebuild_from_raw(raw)
    assert count == 1
    df = store.load_shots()
    assert df.iloc[0]["club"] == "7 Iron"
    assert df.iloc[0]["carry_yd"] == pytest.approx(153.11, abs=0.01)


def test_store_load_shots_returns_dataframe_with_numeric_dtypes(store):
    store.append_shots([shot("a")])
    df = store.load_shots()
    assert isinstance(df, pd.DataFrame)
    assert str(df["carry_yd"].dtype).startswith("float")


def test_old_database_is_migrated_in_place(tmp_path):
    """A pre-extension DB gets new columns added and facility dropped."""
    import sqlite3
    db = tmp_path / "shotledger.db"
    conn = sqlite3.connect(db)
    conn.execute("""CREATE TABLE shots (
        report_id TEXT NOT NULL, shot_id TEXT NOT NULL, session_date TEXT,
        shot_time TEXT, club TEXT, ball_type TEXT, facility TEXT,
        carry_yd REAL, total_yd REAL, carry_side_yd REAL, total_side_yd REAL,
        club_speed_mph REAL, ball_speed_mph REAL, spin_rate_rpm REAL,
        launch_angle REAL, dynamic_loft REAL, face_angle REAL, club_path REAL,
        face_to_path REAL, attack_angle REAL, smash_factor REAL, hang_time_s REAL,
        impact_height REAL, impact_offset REAL,
        PRIMARY KEY (report_id, shot_id))""")
    conn.execute("INSERT INTO shots (report_id, shot_id, club, carry_yd, facility) "
                 "VALUES ('r', 's', '7 Iron', 150.0, 'Old Range')")
    conn.commit()
    conn.close()

    store = Store(db)  # opening triggers migration
    cols = {c: None for c in store.load_shots().columns}
    assert "curve" in cols and "landing_angle" in cols and "tee_position_z" in cols
    assert "facility" not in cols
    row = store.load_shots().iloc[0]
    assert row["carry_yd"] == 150.0  # data preserved through migration
