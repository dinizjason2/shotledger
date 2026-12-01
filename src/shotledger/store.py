"""SQLite storage: a growing database of shots, appendable per report."""

import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from .parser import parse_report, SHOT_COLUMNS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    url TEXT,
    fetched_at TEXT,
    session_date TEXT,
    ball_type TEXT,
    altitude REAL,
    temperature REAL,
    shot_count INTEGER
);
CREATE TABLE IF NOT EXISTS shots (
    report_id TEXT NOT NULL,
    shot_id TEXT NOT NULL,
    session_date TEXT,
    shot_time TEXT,
    club TEXT,
    ball_type TEXT,
    carry_yd REAL, total_yd REAL, carry_side_yd REAL, total_side_yd REAL,
    club_speed_mph REAL, ball_speed_mph REAL, spin_rate_rpm REAL,
    launch_angle REAL, dynamic_loft REAL, face_angle REAL, club_path REAL,
    face_to_path REAL, attack_angle REAL, smash_factor REAL, hang_time_s REAL,
    impact_height REAL, impact_offset REAL,
    launch_direction REAL, curve REAL, spin_axis REAL, spin_loft REAL,
    max_height_yd REAL, landing_angle REAL, low_point_yd REAL,
    spin_index REAL, smash_index REAL, ball_speed_diff_mph REAL,
    spin_rate_diff REAL, club_category TEXT, handedness TEXT,
    tee_position_x REAL, tee_position_y REAL, tee_position_z REAL,
    PRIMARY KEY (report_id, shot_id)
);
CREATE INDEX IF NOT EXISTS idx_shots_date ON shots (session_date);
CREATE INDEX IF NOT EXISTS idx_shots_club ON shots (club);
"""

# Columns dropped from the shots table (kept here so old databases migrate away
# from them; raw JSON archives still contain everything).
_DROPPED_COLUMNS = {"facility"}


class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_SCHEMA)
            self._migrate(conn)

    @staticmethod
    def _migrate(conn):
        """Add columns introduced after a DB was created; drop retired ones.

        The raw JSON archives are the source of truth, so a migrated or
        rebuilt database always matches the current shot schema.
        """
        existing = {row[1] for row in conn.execute("PRAGMA table_info(shots)")}
        desired = [c for c in SHOT_COLUMNS if c not in _DROPPED_COLUMNS]
        sql_types = {"club_category": "TEXT", "handedness": "TEXT"}
        for column in desired:
            if column not in existing:
                conn.execute(f"ALTER TABLE shots ADD COLUMN {column} "
                             f"{sql_types.get(column, 'REAL')}")
        for column in _DROPPED_COLUMNS:
            if column in existing:
                conn.execute(f"ALTER TABLE shots DROP COLUMN {column}")

    def _conn(self):
        return sqlite3.connect(self.db_path)

    # -- writes ---------------------------------------------------------

    def upsert_report(self, report_id, url=None, fetched_at=None, session_date=None,
                      ball_type=None, altitude=None, temperature=None, shot_count=0):
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO reports (report_id, url, fetched_at, session_date,
                       ball_type, altitude, temperature, shot_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(report_id) DO UPDATE SET
                       url=excluded.url, fetched_at=excluded.fetched_at,
                       session_date=excluded.session_date, ball_type=excluded.ball_type,
                       altitude=excluded.altitude, temperature=excluded.temperature,
                       shot_count=excluded.shot_count""",
                (report_id, url, fetched_at, session_date, ball_type,
                 altitude, temperature, shot_count),
            )

    def append_shots(self, rows):
        """Idempotent append: re-adding rows with the same ids updates in place."""
        if not rows:
            return
        placeholders = ", ".join("?" * len(SHOT_COLUMNS))
        cols = ", ".join(SHOT_COLUMNS)
        update_clause = ", ".join(f"{c}=excluded.{c}" for c in SHOT_COLUMNS
                                  if c not in ("report_id", "shot_id"))
        values = [tuple(row.get(c) for c in SHOT_COLUMNS) for row in rows]
        with self._conn() as conn:
            conn.executemany(
                f"""INSERT INTO shots ({cols}) VALUES ({placeholders})
                    ON CONFLICT(report_id, shot_id) DO UPDATE SET {update_clause}""",
                values,
            )

    def rebuild_from_raw(self, raw_dir: Path) -> int:
        """Re-derive all shots from archived raw report JSON files."""
        total = 0
        for path in sorted(Path(raw_dir).glob("*.json")):
            import json
            payload = json.loads(path.read_text())
            rows = parse_report(payload, ball_type=None, altitude=None, temperature=None)
            report_id = payload.get("Id") or path.stem
            session_dates = sorted({r["session_date"] for r in rows if r["session_date"]})
            self.upsert_report(
                report_id, session_date=session_dates[-1] if session_dates else None,
                shot_count=len(rows),
            )
            self.append_shots(rows)
            total += len(rows)
        return total

    # -- reads ----------------------------------------------------------

    def list_reports(self) -> pd.DataFrame:
        with self._conn() as conn:
            return pd.read_sql_query(
                "SELECT * FROM reports ORDER BY session_date, report_id", conn)

    def load_shots(self, scope: str = "all", since: str | None = None,
                   club: str | None = None) -> pd.DataFrame:
        """Load shots filtered by scope: all | latest | since."""
        clauses, params = [], []
        if scope == "latest":
            clauses.append("session_date = (SELECT MAX(session_date) FROM shots)")
        elif scope == "since":
            clauses.append("session_date >= ?")
            params.append(_parse_since(since))
        elif scope not in ("all", "all-time", None):
            raise ValueError(f"Unknown scope {scope!r} (use all|latest|since)")
        if club:
            clauses.append("club = ?")
            params.append(club)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn() as conn:
            df = pd.read_sql_query(
                f"SELECT * FROM shots {where} ORDER BY session_date, shot_time",
                conn, params=params)
        return df


_SINCE_RE = re.compile(r"^(\d+)\s*(d|w|m|y)$", re.I)


def _parse_since(since: str | None) -> str:
    """Accept 'YYYY-MM-DD' or a relative window like '90d', '6m', '2y'."""
    if not since:
        raise ValueError("--since requires a date (YYYY-MM-DD) or window like 90d/6m/2y")
    since = since.strip()
    match = _SINCE_RE.match(since)
    if match:
        n, unit = int(match.group(1)), match.group(2).lower()
        days = {"d": 1, "w": 7, "m": 30, "y": 365}[unit] * n
        return (date.today() - timedelta(days=days)).isoformat()
    try:
        return date.fromisoformat(since).isoformat()
    except ValueError:
        raise ValueError(f"Invalid --since {since!r}: use YYYY-MM-DD or e.g. 90d")


def apply_filters(df: pd.DataFrame, scope: str = "all", since: str | None = None,
                  club: str | None = None) -> pd.DataFrame:
    """Filter a shots DataFrame by scope/latest/since/club (same rules as load)."""
    if scope == "latest" and not df.empty:
        df = df[df["session_date"] == df["session_date"].max()]
    elif scope == "since" or since:
        df = df[df["session_date"] >= _parse_since(since)]
    elif scope not in ("all", "all-time", None):
        raise ValueError(f"Unknown scope {scope!r} (use all|latest|since)")
    if club:
        df = df[df["club"] == club]
    return df
