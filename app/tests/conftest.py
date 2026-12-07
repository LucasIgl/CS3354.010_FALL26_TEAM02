import pytest

from sts import create_app
from sts.authentication.auth_api import hash_password
from sts.authentication.staff_member import Role, StaffMember


@pytest.fixture
def app(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "test.sqlite3"), "SECRET_KEY": "test-only",
                      "CONTROLLER_URL": "http://127.0.0.1:9", "WEATHER_API_URL": "http://127.0.0.1:9",
                      "CONTROLLER_STATUS_TIMEOUT": 0.2})
    app.data_access.add_staff_member(StaffMember(None, "Test Admin", Role.ADMINISTRATOR, "admin",
                                                 hash_password("pw-admin")))
    app.data_access.add_staff_member(StaffMember(None, "Test Maint", Role.MAINTENANCE, "maint",
                                                 hash_password("pw-maint")))
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def fake_clock(monkeypatch):
    """Replace the campus clock so a test can move time forward."""
    from datetime import datetime
    from sts import clock

    class Clock:
        current = datetime(2026, 12, 7, 9, 0, 0)

        def advance(self, **delta):
            from datetime import timedelta
            self.current += timedelta(**delta)

    c = Clock()
    monkeypatch.setattr(clock, "now", lambda: c.current)
    return c


# --- Fakes for the two external systems (Package 2 tests) -------------------

class FakeController:
    """Stands in for the Controller Interface. Set ``mode`` per command:
    "confirm", "decline" or "no_answer" (raises ControllerUnreachable)."""

    def __init__(self):
        self.status_mode = "answer"          # answer | no_answer
        self.watering_state = "idle"
        self.configuration_mode = "confirm"
        self.skip_mode = "confirm"
        self.calls = []                      # (command, zone_id, details) in order

    def _answer(self, mode):
        from sts.irrigation_service.controller_interface import ControllerUnreachable
        if mode == "no_answer":
            raise ControllerUnreachable("fake: no answer")
        return mode == "confirm"

    def get_zone_status(self, zone_id):
        from sts import clock
        from sts.irrigation_service.controller_interface import ControllerUnreachable, ZoneStatusReport
        self.calls.append(("status", zone_id, None))
        if self.status_mode == "no_answer":
            raise ControllerUnreachable("fake: no answer")
        return ZoneStatusReport(self.watering_state, clock.now())

    def send_configuration(self, zone_id, settings):
        self.calls.append(("configuration", zone_id, settings))
        return self._answer(self.configuration_mode)

    def skip_watering(self, zone_id, at):
        self.calls.append(("skip", zone_id, at))
        return self._answer(self.skip_mode)

    def start_watering(self, zone_id, at, duration_minutes):
        self.calls.append(("water", zone_id, at))
        return True


class FakeWeatherClient:
    """Stands in for the Weather Data API client. ``rain_by_hour`` maps an
    hour (datetime) to mm; hours not listed have 0 mm. ``fail`` = API down."""

    def __init__(self):
        self.rain_by_hour = {}
        self.current = 0.0
        self.fail = False

    def fetch(self, latitude=None, longitude=None):
        from datetime import timedelta
        from sts import clock
        from sts.irrigation_service.weather_client import Forecast, WeatherUnavailable
        if self.fail:
            raise WeatherUnavailable("fake: down")
        start = clock.now().replace(minute=0, second=0)
        hours = [start + timedelta(hours=h) for h in range(48)]
        return Forecast(self.current, [(h, self.rain_by_hour.get(h, 0.0)) for h in hours])


@pytest.fixture
def fakes(app):
    """Swap the external systems for fakes everywhere the app uses them."""
    controller, weather = FakeController(), FakeWeatherClient()
    api = app.dashboard_api
    for holder in (api, api.skip, api.config, api.config.planner, app.background.planner):
        holder.controller = controller
    app.background.weather.client = weather
    return controller, weather
