"""Convert raw TrackMan report JSON into flat shot rows (yards/mph)."""

import re

from .units import distance_to_yd, mps_to_mph

SHOT_COLUMNS = [
    "report_id", "shot_id", "session_date", "shot_time", "club", "ball_type",
    "facility", "carry_yd", "total_yd", "carry_side_yd", "total_side_yd",
    "club_speed_mph", "ball_speed_mph", "spin_rate_rpm", "launch_angle",
    "dynamic_loft", "face_angle", "club_path", "face_to_path", "attack_angle",
    "smash_factor", "hang_time_s", "impact_height", "impact_offset",
]


def pretty_club(name: str) -> str:
    """"PitchingWedge" -> "Pitching Wedge", "7Iron" -> "7 Iron"."""
    if not name:
        return "Unknown"
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=\d)(?=[A-Za-z])", " ", name)


def parse_report(payload: dict, ball_type=None, altitude=None, temperature=None) -> list[dict]:
    """Flatten a report payload into one dict per shot.

    Malformed shots are skipped rather than raising.
    """
    report_id = payload.get("Id") or ""
    hidden = set((payload.get("Settings") or {}).get("HiddenShots") or [])
    facility = _facility_name(payload.get("Groups") or [])
    shots = []
    for group in payload.get("StrokeGroups") or []:
        session_date = _date_str(group.get("Date"))
        group_club = pretty_club(group.get("Club") or "")
        for stroke in group.get("Strokes") or []:
            row = _parse_stroke(stroke, report_id, session_date, group_club,
                                ball_type, facility, hidden)
            if row is not None:
                shots.append(row)
    return shots


def _parse_stroke(stroke, report_id, session_date, group_club, ball_type, facility, hidden):
    shot_id = stroke.get("Id")
    if not shot_id or shot_id in hidden:
        return None
    m = stroke.get("Measurement")
    if not isinstance(m, dict) or m.get("Carry") is None:
        return None
    try:
        return {
            "report_id": report_id,
            "shot_id": shot_id,
            "session_date": session_date,
            "shot_time": stroke.get("Time") or "",
            "club": pretty_club(stroke.get("Club") or group_club),
            "ball_type": ball_type or stroke.get("Ball") or "",
            "facility": facility,
            "carry_yd": distance_to_yd(m["Carry"]),
            "total_yd": distance_to_yd(m.get("Total")),
            "carry_side_yd": distance_to_yd(m.get("CarrySide")),
            "total_side_yd": distance_to_yd(m.get("TotalSide")),
            "club_speed_mph": _round(mps_to_mph(m["ClubSpeed"]), 2) if m.get("ClubSpeed") is not None else None,
            "ball_speed_mph": _round(mps_to_mph(m["BallSpeed"]), 2) if m.get("BallSpeed") is not None else None,
            "spin_rate_rpm": _round(m.get("SpinRate"), 1),
            "launch_angle": _round(m.get("LaunchAngle"), 2),
            "dynamic_loft": _round(m.get("DynamicLoft"), 2),
            "face_angle": _round(m.get("FaceAngle"), 2),
            "club_path": _round(m.get("ClubPath"), 2),
            "face_to_path": _round(m.get("FaceToPath"), 2),
            "attack_angle": _round(m.get("AttackAngle"), 2),
            "smash_factor": _round(m.get("SmashFactor"), 3),
            "hang_time_s": _round(m.get("HangTime"), 2),
            "impact_height": m.get("ImpactHeight"),
            "impact_offset": m.get("ImpactOffset"),
        }
    except (KeyError, TypeError, ValueError):
        return None


def _round(value, digits):
    return round(value, digits) if value is not None else None


def _date_str(value):
    return str(value)[:10] if value else ""


def _facility_name(groups):
    for g in groups:
        if g.get("Kind") == "Facility:2" or g.get("Kind") == "Location":
            return g.get("Name") or ""
    return ""
