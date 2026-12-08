"""Golf simulator session log for Agent Caddy.

Range sessions come from the ShotLedger shot database; simulator rounds
(date, course, score) live in a ``rounds`` table in the same SQLite file.
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .stats import club_stats
from .store import Store

FAIRWAY_HALF_WIDTH_YD = 15.0
MIN_SHOTS_TO_GRADE = 5

_ROUNDS_SCHEMA = """
CREATE TABLE IF NOT EXISTS rounds (
    round_id INTEGER PRIMARY KEY AUTOINCREMENT,
    played_on TEXT NOT NULL,
    course TEXT NOT NULL,
    score INTEGER NOT NULL,
    par INTEGER NOT NULL DEFAULT 72,
    fairways_hit INTEGER,
    fairways_total INTEGER,
    notes TEXT,
    source TEXT NOT NULL DEFAULT 'user'
);
CREATE INDEX IF NOT EXISTS idx_rounds_date ON rounds (played_on);
"""

# miss_score cut-offs: below each bound earns that grade, anything higher is an F
_GRADES = [(8.0, "A"), (11.0, "B"), (15.0, "C"), (20.0, "D")]


@dataclass
class SessionSummary:
    session_date: str
    shots: int
    clubs: list
    grades: pd.DataFrame
    best: dict | None
    worst: dict | None


@dataclass
class WeekSummary:
    start: str
    end: str
    sessions: list
    shots: int
    grades: pd.DataFrame
    changes: pd.DataFrame
    rounds: pd.DataFrame = field(default_factory=pd.DataFrame)


class SessionLog:
    """Read-side summaries of range sessions plus a writable round log."""

    def __init__(self, data_dir: Path, today: date | None = None):
        self.data_dir = Path(data_dir)
        self.store = Store(self.data_dir / "shotledger.db")
        self.today = today or date.today()
        with self._conn() as conn:
            conn.executescript(_ROUNDS_SCHEMA)
        self._shots = None

    def _conn(self):
        return sqlite3.connect(self.store.db_path)

    # -- rounds -----------------------------------------------------------

    def log_round(self, played_on: str, course: str, score: int, par: int = 72,
                  fairways_hit: int | None = None, fairways_total: int | None = None,
                  notes: str | None = None, source: str = "user") -> int:
        date.fromisoformat(played_on)
        if fairways_hit is not None and fairways_total is not None \
                and not 0 <= fairways_hit <= fairways_total:
            raise ValueError("fairways hit must be between 0 and fairways total")
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO rounds (played_on, course, score, par, fairways_hit,
                       fairways_total, notes, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (played_on, course, int(score), int(par), fairways_hit,
                 fairways_total, notes, source))
            return cur.lastrowid

    def clear_rounds(self, source: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM rounds WHERE source = ?", (source,))

    def rounds(self, since: str | None = None) -> pd.DataFrame:
        where, params = ("WHERE played_on >= ?", [since]) if since else ("", [])
        with self._conn() as conn:
            df = pd.read_sql_query(
                f"SELECT * FROM rounds {where} ORDER BY played_on, round_id",
                conn, params=params)
        df["to_par"] = df["score"] - df["par"]
        return df

    # -- range sessions ---------------------------------------------------

    def shots(self) -> pd.DataFrame:
        if self._shots is None:
            self._shots = self.store.load_shots()
        return self._shots

    def session_dates(self) -> list:
        shots = self.shots()
        return sorted(shots["session_date"].dropna().unique()) if not shots.empty else []

    def shots_between(self, start: str, end: str) -> pd.DataFrame:
        shots = self.shots()
        if shots.empty:
            return shots
        return shots[(shots["session_date"] >= start) & (shots["session_date"] <= end)]

    def recent_shots(self, days: int = 30) -> pd.DataFrame:
        """Shots from the last ``days`` days, or everything if that window is empty."""
        start = (self.today - timedelta(days=days - 1)).isoformat()
        recent = self.shots_between(start, self.today.isoformat())
        return recent if not recent.empty else self.shots()

    def last_session(self) -> SessionSummary | None:
        dates = self.session_dates()
        if not dates:
            return None
        return self.session_summary(dates[-1])

    def session_summary(self, session_date: str) -> SessionSummary:
        shots = self.shots_between(session_date, session_date)
        grades = grade_clubs(shots)
        return SessionSummary(
            session_date=session_date, shots=len(shots),
            clubs=list(grades["club"]), grades=grades,
            best=_pick(grades, best=True), worst=_pick(grades, best=False))

    def week(self) -> WeekSummary:
        """The last 7 days, compared with the 4 weeks before them."""
        start = (self.today - timedelta(days=6)).isoformat()
        end = self.today.isoformat()
        prior_start = (self.today - timedelta(days=34)).isoformat()
        prior_end = (self.today - timedelta(days=7)).isoformat()
        this_week = self.shots_between(start, end)
        before = self.shots_between(prior_start, prior_end)
        grades = grade_clubs(this_week)
        return WeekSummary(
            start=start, end=end,
            sessions=sorted(this_week["session_date"].unique()) if not this_week.empty else [],
            shots=len(this_week), grades=grades,
            changes=_compare(grades, grade_clubs(before)),
            rounds=self.rounds(since=start))

    def club_detail(self, club: str, days: int = 30) -> dict | None:
        return club_detail(self.recent_shots(days), club)

    def clubs(self) -> list:
        shots = self.shots()
        return sorted(shots["club"].dropna().unique()) if not shots.empty else []


def club_detail(shots: pd.DataFrame, club: str) -> dict | None:
    """Grade plus fairway-style counts for one club within ``shots``."""
    shots = shots[shots["club"] == club] if not shots.empty else shots
    if shots.empty:
        return None
    grades = grade_clubs(shots)
    row = grades.iloc[0].to_dict() if not grades.empty else {}
    side = shots["carry_side_yd"].dropna()
    widest = side.loc[side.abs().idxmax()] if not side.empty else 0.0
    return {
        **row,
        "club": club,
        "shots": len(shots),
        "sessions": int(shots["session_date"].nunique()),
        "in_fairway": int((side.abs() <= FAIRWAY_HALF_WIDTH_YD).sum()),
        "slices": int((side > FAIRWAY_HALF_WIDTH_YD).sum()),
        "hooks": int((side < -FAIRWAY_HALF_WIDTH_YD).sum()),
        "widest_miss": float(abs(widest)),
        "widest_miss_side": "right" if widest > 0 else "left",
        "club_path": _mean(shots, "club_path"),
        "face_to_path": _mean(shots, "face_to_path"),
        "club_speed": _mean(shots, "club_speed_mph"),
    }


def grade_clubs(shots: pd.DataFrame) -> pd.DataFrame:
    """club_stats plus a miss score and letter grade per club.

    The miss score adds side spread, carry spread and directional bias as a
    percentage of carry, plus half the mishit rate, so a 9 yd spread on a
    wedge counts for more than on a driver. Higher is worse.
    """
    stats = club_stats(shots)
    cols = ["carry_sd", "smash", "mishit_pct", "side_pct", "carry_cv",
            "miss_score", "grade", "graded"]
    if stats.empty:
        return stats.reindex(columns=list(stats.columns) + cols)
    grouped = shots.groupby("club")
    extra = pd.DataFrame({
        "carry_sd": grouped["carry_yd"].std(ddof=1).fillna(0.0),
        "smash": grouped["smash_factor"].mean(),
        "mishit_pct": grouped["carry_yd"].apply(
            lambda s: float((s < 0.85 * s.median()).mean() * 100)),
    }).reset_index()
    stats = stats.merge(extra, on="club", how="left")
    stats["side_pct"] = stats["side_stdev"] / stats["avg"] * 100
    stats["carry_cv"] = stats["carry_sd"] / stats["avg"] * 100
    stats["miss_score"] = (stats["side_pct"] + stats["carry_cv"]
                           + 0.5 * stats["avg_side"].abs() / stats["avg"] * 100
                           + 0.5 * stats["mishit_pct"])
    stats["graded"] = stats["shots"] >= MIN_SHOTS_TO_GRADE
    stats["grade"] = [(_letter(s) if g else "-") for s, g in
                      zip(stats["miss_score"], stats["graded"])]
    for col in ("carry_sd", "smash", "mishit_pct", "side_pct", "carry_cv", "miss_score"):
        stats[col] = stats[col].round(2)
    return stats.reset_index(drop=True)


def _letter(score: float) -> str:
    for bound, letter in _GRADES:
        if score < bound:
            return letter
    return "F"


def _pick(grades: pd.DataFrame, best: bool) -> dict | None:
    graded = grades[grades["graded"]] if not grades.empty else grades
    if graded.empty:
        return None
    idx = graded["miss_score"].idxmin() if best else graded["miss_score"].idxmax()
    return graded.loc[idx].to_dict()


def _compare(now: pd.DataFrame, before: pd.DataFrame) -> pd.DataFrame:
    if now.empty or before.empty:
        return pd.DataFrame(columns=["club", "carry_change", "spread_change"])
    merged = now.merge(before, on="club", suffixes=("", "_before"))
    return pd.DataFrame({
        "club": merged["club"],
        "carry_change": (merged["avg"] - merged["avg_before"]).round(1),
        "spread_change": (merged["side_stdev"] - merged["side_stdev_before"]).round(1),
    })


def _mean(shots: pd.DataFrame, column: str):
    values = shots[column].dropna() if column in shots else pd.Series(dtype=float)
    return float(np.round(values.mean(), 1)) if not values.empty else None
