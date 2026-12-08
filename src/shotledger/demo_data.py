"""Sample data for Agent Caddy: a Denver golfer's winter on the simulator.

Writes TrackMan-shaped report JSON into ``data/raw`` (so ``rebuild`` and the
dashboard see the same shots the caddy talks about) and logs a handful of
simulator rounds. Every club is tidy except the driver, which is a mess.

Dates are relative to ``today`` so "this week" always has sessions in it.
Report and shot ids are fixed, so re-running replaces the demo data instead
of duplicating it.
"""

import json
import random
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .parser import parse_report
from .sessions import SessionLog
from .store import Store
from .units import MPS_TO_MPH

DEMO_SOURCE = "demo"
DENVER_ALTITUDE_M = 1609.0
SIM_ROOM_TEMP_C = 20.0
_NAMESPACE = uuid.UUID("5ca1ab1e-0000-4000-8000-00000000d1e5")
_YD_TO_M = 0.9144
_DENVER_TZ = timezone(timedelta(hours=-7))


@dataclass(frozen=True)
class ClubProfile:
    category: str
    carry: float
    carry_sd: float
    side_bias: float
    side_sd: float
    club_mph: float
    smash: float
    launch: float
    spin: float
    height_yd: float
    roll_yd: float


# Carries are Mile High numbers: thin air adds roughly 10% over sea level.
BAG = {
    "Driver": ClubProfile("Driver", 232, 7, 0, 0, 99, 1.44, 13.5, 3100, 32, 22),
    "3Wood": ClubProfile("Wood", 214, 4.0, 0.6, 4.6, 94, 1.47, 11.8, 3600, 30, 14),
    "4Hybrid": ClubProfile("Hybrid", 199, 3.8, -0.4, 4.2, 89, 1.45, 13.2, 4200, 29, 9),
    "5Iron": ClubProfile("Iron", 188, 3.6, 0.7, 4.0, 86, 1.40, 13.8, 4900, 30, 7),
    "6Iron": ClubProfile("Iron", 178, 3.3, 0.3, 3.7, 84, 1.38, 15.3, 5600, 31, 6),
    "7Iron": ClubProfile("Iron", 167, 3.0, -0.3, 3.4, 82, 1.35, 17.0, 6500, 31, 5),
    "8Iron": ClubProfile("Iron", 156, 2.9, 0.2, 3.2, 80, 1.32, 19.5, 7400, 31, 4),
    "9Iron": ClubProfile("Iron", 144, 2.7, -0.4, 3.0, 78, 1.29, 22.0, 8200, 30, 3),
    "PitchingWedge": ClubProfile("Wedge", 132, 2.5, 0.1, 2.8, 76, 1.25, 25.0, 8900, 29, 2),
    "50Wedge": ClubProfile("Wedge", 116, 2.3, -0.2, 2.6, 73, 1.21, 28.0, 9500, 27, 1),
    "56Wedge": ClubProfile("Wedge", 99, 2.1, 0.2, 2.4, 70, 1.17, 31.0, 10200, 25, 1),
}

# (days before today, {club: shots}): six evenings on the sim over four weeks
SESSIONS = [
    (26, {"Driver": 15, "7Iron": 12, "9Iron": 10, "PitchingWedge": 10, "56Wedge": 10}),
    (21, {"Driver": 15, "3Wood": 10, "5Iron": 10, "8Iron": 10, "50Wedge": 10}),
    (16, {"Driver": 15, "4Hybrid": 10, "6Iron": 10, "7Iron": 10, "PitchingWedge": 10}),
    (11, {"Driver": 15, "3Wood": 10, "8Iron": 10, "9Iron": 10, "56Wedge": 10}),
    (5, {"Driver": 15, "5Iron": 10, "7Iron": 12, "PitchingWedge": 10, "50Wedge": 10}),
    (1, {"Driver": 18, "4Hybrid": 10, "6Iron": 10, "8Iron": 10, "56Wedge": 10}),
]

# (days before today, course, score, par, fairways hit, fairways total, notes)
ROUNDS = [
    (24, "Pebble Beach (sim)", 86, 72, 4, 14, "Irons dialed. Two drives into the Pacific."),
    (18, "TPC Sawgrass (sim)", 84, 72, 5, 14, "Hit the island green. Missed every fairway on the front."),
    (13, "St Andrews Old Course (sim)", 83, 72, 3, 14, "Widest fairways in golf. Still missed 11."),
    (8, "Bandon Dunes (sim)", 85, 72, 4, 14, "Three balls lost right off the tee."),
    (3, "Torrey Pines South (sim)", 82, 72, 3, 14, "Seven greens in regulation from the rough."),
]


@dataclass
class SeedResult:
    sessions: int
    shots: int
    rounds: int
    first_date: str
    last_date: str
    other_reports: int


def seed_demo(data_dir: Path, today: date | None = None, seed: int = 5280) -> SeedResult:
    today = today or date.today()
    data_dir = Path(data_dir)
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / "shotledger.db")
    rng = random.Random(seed)
    demo_ids = set()
    total = 0
    dates = []
    for index, (days_ago, plan) in enumerate(SESSIONS):
        day = today - timedelta(days=days_ago)
        payload = build_report(index, day, plan, rng, progress=index / (len(SESSIONS) - 1))
        report_id = payload["Id"]
        demo_ids.add(report_id)
        (raw_dir / f"{report_id}.json").write_text(json.dumps(payload))
        rows = parse_report(payload, ball_type="Premium")
        store.upsert_report(
            report_id, url=None,
            fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            session_date=day.isoformat(), ball_type="Premium",
            altitude=DENVER_ALTITUDE_M, temperature=SIM_ROOM_TEMP_C,
            shot_count=len(rows))
        store.append_shots(rows)
        total += len(rows)
        dates.append(day.isoformat())

    log = SessionLog(data_dir, today=today)
    log.clear_rounds(DEMO_SOURCE)
    for days_ago, course, score, par, hit, fairways, notes in ROUNDS:
        log.log_round((today - timedelta(days=days_ago)).isoformat(), course, score,
                      par=par, fairways_hit=hit, fairways_total=fairways,
                      notes=notes, source=DEMO_SOURCE)

    others = store.list_reports()
    other_count = int((~others["report_id"].isin(demo_ids)).sum()) if not others.empty else 0
    return SeedResult(sessions=len(SESSIONS), shots=total, rounds=len(ROUNDS),
                      first_date=dates[0], last_date=dates[-1], other_reports=other_count)


def build_report(index: int, day: date, plan: dict, rng: random.Random,
                 progress: float = 0.0) -> dict:
    report_id = str(uuid.uuid5(_NAMESPACE, f"session-{index}"))
    start = datetime.combine(day, time(18, 30), tzinfo=_DENVER_TZ)
    groups, shot_no = [], 0
    for club, count in plan.items():
        strokes = []
        for k in range(count):
            when = start + timedelta(seconds=40 * shot_no)
            shot_no += 1
            strokes.append({
                "Id": str(uuid.uuid5(_NAMESPACE, f"{report_id}-{club}-{k}")),
                "Time": when.isoformat(),
                "Club": club,
                "Ball": "Premium",
                "Measurement": _measure(club, rng, progress),
            })
        groups.append({"Date": day.isoformat(), "Club": club, "Ball": "Premium",
                       "Strokes": strokes})
    return {
        "Kind": "ShotLedgerDemo",
        "Id": report_id,
        "Time": start.isoformat(),
        "Settings": {"HiddenShots": []},
        "Environment": {"Altitude": DENVER_ALTITUDE_M, "Temperature": SIM_ROOM_TEMP_C,
                        "Location": "Denver, Colorado (home simulator)"},
        "StrokeGroups": groups,
    }


def _measure(club: str, rng: random.Random, progress: float) -> dict:
    p = BAG[club]
    if club == "Driver":
        return _driver(p, rng)
    # irons and woods tighten up a little over the four weeks
    tighten = 1.1 - 0.2 * progress
    carry = rng.gauss(p.carry, p.carry_sd * tighten)
    side = rng.gauss(p.side_bias, p.side_sd * tighten)
    face_to_path = side / max(carry, 1) * 40 + rng.gauss(0, 0.4)
    return _measurement(p, carry, side, smash=p.smash + rng.gauss(0, 0.012),
                        club_path=rng.gauss(0.5, 1.0), face_to_path=face_to_path,
                        rng=rng)


def _driver(p: ClubProfile, rng: random.Random) -> dict:
    roll = rng.random()
    if roll < 0.15:  # heel/top: short and right
        carry = rng.uniform(150, 190)
        side = rng.gauss(24, 12)
        smash = rng.uniform(1.18, 1.30)
    elif roll < 0.27:  # the panic over-correction: a pull-hook
        carry = rng.gauss(p.carry - 8, 7)
        side = rng.gauss(-30, 8)
        smash = rng.gauss(1.42, 0.02)
    elif roll < 0.45:  # the big banana ball
        carry = rng.gauss(p.carry - 18, 8)
        side = rng.uniform(42, 62)
        smash = rng.gauss(1.40, 0.02)
    else:  # the everyday fade that won't stay a fade
        carry = rng.gauss(p.carry, p.carry_sd)
        side = rng.gauss(20, 10)
        smash = rng.gauss(1.44, 0.02)
    hooked = side < 0
    club_path = rng.gauss(-2.5, 1.0) if hooked else rng.gauss(-5.0, 1.2)
    face_to_path = rng.gauss(-3.5, 1.0) if hooked else max(0.5, side / 6 + rng.gauss(0, 0.8))
    return _measurement(p, carry, side, smash=smash, club_path=club_path,
                        face_to_path=face_to_path, rng=rng)


def _measurement(p: ClubProfile, carry_yd: float, side_yd: float, smash: float,
                 club_path: float, face_to_path: float, rng: random.Random) -> dict:
    club_mps = rng.gauss(p.club_mph, 1.2) / MPS_TO_MPH
    roll = max(0.0, rng.gauss(p.roll_yd, p.roll_yd * 0.25))
    face_angle = club_path + face_to_path
    return {
        "Carry": carry_yd * _YD_TO_M,
        "Total": (carry_yd + roll) * _YD_TO_M,
        "CarrySide": side_yd * _YD_TO_M,
        "TotalSide": side_yd * 1.08 * _YD_TO_M,
        "ClubSpeed": round(club_mps, 3),
        "BallSpeed": round(club_mps * smash, 3),
        "SmashFactor": round(smash, 3),
        "SpinRate": round(rng.gauss(p.spin, p.spin * 0.06), 1),
        "LaunchAngle": round(rng.gauss(p.launch, 0.8), 2),
        "LaunchDirection": round(face_angle * 0.8, 2),
        "ClubPath": round(club_path, 2),
        "FaceAngle": round(face_angle, 2),
        "FaceToPath": round(face_to_path, 2),
        "AttackAngle": round(rng.gauss(-1.0 if p.category == "Driver" else -4.0, 0.8), 2),
        "SpinAxis": round(face_to_path * 2.2, 2),
        "MaxHeight": rng.gauss(p.height_yd, 1.5) * _YD_TO_M,
        "LandingAngle": round(rng.gauss(38 if p.category == "Driver" else 47, 2), 2),
        "HangTime": round(rng.gauss(6.4 if p.category == "Driver" else 5.6, 0.3), 2),
        "DetectedClubCategory": p.category,
        "PlayerDexterity": "Right",
    }
