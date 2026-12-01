"""Unit conversions for TrackMan report data (API returns metric units)."""

M_TO_YD = 1.0 / 0.9144
MPS_TO_MPH = 2.2369362920544

# The API sometimes reports distance-like values in millimetres.
MM_TO_YD = M_TO_YD / 1000.0


def m_to_yd(meters: float) -> float:
    return meters * M_TO_YD


def mps_to_mph(meters_per_second: float) -> float:
    return meters_per_second * MPS_TO_MPH


def distance_to_yd(value):
    """Convert a TrackMan distance field (Carry/Total/CarrySide/TotalSide).

    Newer TrackMan releases report these in millimetres; older ones in metres.
    A club shot is never under ~30 m or over ~500 m, so a magnitude check on
    the value reliably distinguishes the two units. None passes through.
    """
    if value is None:
        return None
    return value * MM_TO_YD if abs(value) > 2000 else value * M_TO_YD
