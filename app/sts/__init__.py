"""Sprinkler Tracking System (STS).

Layered architecture from P2 6.2 and ADR-01, one package per P2 6.3 component:

  sts.web_dashboard        Web Dashboard (UI): DashboardView, ConfigView
  sts.authentication       Authentication (access control): Auth API, StaffMember
  sts.irrigation_service   Irrigation Service (business logic): Dashboard API,
                           coordinators, Weather Data API client, Controller Interface
  sts.irrigation_database  Irrigation Database (data): Data Access, schema

External systems (outside STS) are simulated in the separate ``simulator`` package.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from flask import Flask

from sts.authentication import auth_api
from sts.authentication.routes import bp as auth_bp
from sts.irrigation_database.data_access import DataAccess
from sts.irrigation_service.background import BackgroundJobs
from sts.irrigation_service.config_coordinator import ConfigCoordinator
from sts.irrigation_service.controller_interface import ControllerInterface
from sts.irrigation_service.dashboard_api import DashboardAPI
from sts.irrigation_service.skip_coordinator import SkipCoordinator
from sts.irrigation_service.watering_planner import WateringPlanner
from sts.irrigation_service.weather_client import WeatherClient
from sts.irrigation_service.weather_service import WeatherService

DEFAULTS = {
    "DATABASE": "instance/sts.sqlite3",
    # Real Open-Meteo (S-01). Point at the simulator for demos and tests.
    "WEATHER_API_URL": "https://api.open-meteo.com",
    "CONTROLLER_URL": "http://127.0.0.1:5001",
    "SESSION_IDLE_MINUTES": 30,            # QR-04
    "CONTROLLER_STATUS_TIMEOUT": 10,       # P1 UC-01 5a, kept by P2 Q5
    "CONTROLLER_SKIP_TIMEOUT": 60,         # P1 UC-02 5a, kept by P2 Q5
    "CONTROLLER_SKIP_RETRIES": 1,          # P1 UC-02 5a, kept by P2 Q5
    "CONTROLLER_CONFIGURATION_TIMEOUT": 60,  # not in P1/P2; agreed for P3
}


def _env_overrides() -> dict:
    """Any DEFAULTS key can be set as an environment variable prefixed STS_."""
    out = {}
    for key, default in DEFAULTS.items():
        raw = os.environ.get(f"STS_{key}")
        if raw is None:
            continue
        out[key] = raw.lower() in ("1", "true", "yes") if isinstance(default, bool) else type(default)(raw)
    return out


def _secret_key(instance: Path) -> str:
    """The session signing key lives in the instance folder, which is not
    committed (P3 template 3.1: a credential in the repository is a defect)."""
    path = instance / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, template_folder="web_dashboard/templates", static_folder="web_dashboard/static")
    app.config.update(DEFAULTS)
    app.config.update(_env_overrides())
    app.config.update(overrides or {})

    db_path = Path(app.config["DATABASE"])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    app.config["SECRET_KEY"] = app.config.get("SECRET_KEY") or _secret_key(db_path.parent)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

    # Wire the layers together, bottom up.
    data = DataAccess(str(db_path))
    data.create_schema()
    controller = ControllerInterface(app.config["CONTROLLER_URL"], app.config["CONTROLLER_STATUS_TIMEOUT"],
                                     app.config["CONTROLLER_SKIP_TIMEOUT"], app.config["CONTROLLER_SKIP_RETRIES"],
                                     app.config["CONTROLLER_CONFIGURATION_TIMEOUT"])
    weather = WeatherService(data, WeatherClient(app.config["WEATHER_API_URL"]))
    planner = WateringPlanner(data, controller)
    skip = SkipCoordinator(data, weather, controller)
    config = ConfigCoordinator(data, controller, planner)
    app.data_access = data              # used by the Auth API only
    app.dashboard_api = DashboardAPI(data, weather, controller, skip, config)
    app.background = BackgroundJobs(data, weather, planner, skip)

    app.before_request(auth_api.guard)
    app.jinja_env.globals["csrf_token"] = auth_api.csrf_token
    app.register_blueprint(auth_bp)
    from sts.web_dashboard.views import bp as dashboard_bp
    app.register_blueprint(dashboard_bp)
    from sts.cli import register
    register(app)

    return app
