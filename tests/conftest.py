import json
import pathlib

import pytest

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "sample_report.json"
REPORT_ID = "00000000-0000-4000-8000-000000000000"
SHARE_URL = (
    "https://web-dynamic-reports.trackmangolf.com/?r=" + REPORT_ID +
    "&dm=c&nd=true&nd_ballType=Premium&nd_altitude=0&nd_temperature=25"
    "&nd_altitudeUnit=Meters&nd_temperatureUnit=Celsius&u=Us&v=dispersion"
)


@pytest.fixture(scope="session")
def sample_report():
    return json.loads(FIXTURE.read_text())
