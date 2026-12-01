import pytest

from shotledger.units import mps_to_mph, m_to_yd
from shotledger.urlutil import parse_share_url, ReportRef
from conftest import SHARE_URL


def test_meters_to_yards():
    # 108.33912719506742 m = 118.48111... yd (1 yd = exactly 0.9144 m)
    assert m_to_yd(108.33912719506742) == pytest.approx(118.48111, abs=1e-4)
    assert m_to_yd(0) == 0.0
    assert m_to_yd(-9.665863866086307) == pytest.approx(-10.5707, abs=1e-3)


def test_mps_to_mph():
    assert mps_to_mph(32.451) == pytest.approx(72.592, abs=1e-2)
    assert mps_to_mph(0) == 0.0


def test_parse_share_url_extracts_id_and_normalization():
    ref = parse_share_url(SHARE_URL)
    assert isinstance(ref, ReportRef)
    assert ref.report_id == "00000000-0000-4000-8000-000000000000"
    assert ref.ball_type == "Premium"
    assert ref.altitude == 0.0
    assert ref.temperature == 25.0


def test_parse_share_url_defaults_when_no_normalization_params():
    ref = parse_share_url("https://web-dynamic-reports.trackmangolf.com/?r=abc-123")
    assert ref.report_id == "abc-123"
    assert ref.ball_type is None
    assert ref.altitude is None
    assert ref.temperature is None


def test_parse_share_url_rejects_url_without_report_id():
    with pytest.raises(ValueError):
        parse_share_url("https://web-dynamic-reports.trackmangolf.com/?x=1")


def test_parse_share_url_rejects_garbage():
    with pytest.raises(ValueError):
        parse_share_url("not a url at all")
