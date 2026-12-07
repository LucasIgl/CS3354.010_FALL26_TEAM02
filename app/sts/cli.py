"""Setup commands:  flask --app sts <command>

  create-staff   add a StaffMember account (password typed, never stored in the repo)
  seed-demo      add one controller and four zones clearly marked as demo data
  retrieve-weather  run one weather retrieval and notification check now
"""

from __future__ import annotations

from datetime import time

import click
from flask import Flask, current_app

from sts.authentication.auth_api import hash_password
from sts.authentication.staff_member import Role, StaffMember
from sts.irrigation_service.domain import IrrigationController, WateringSchedule, WateringState, Zone, ZoneStatus
from sts.irrigation_service.weather_client import CAMPUS_LATITUDE, CAMPUS_LONGITUDE

# Demo zones. P2 names no real zones, so these are labelled as demo data and
# all use the campus coordinates from spike S-01 (agreed for P3).
DEMO_ZONES = [
    ("Demo Zone 1", ["Mon", "Wed", "Fri"], time(6, 0), 30, 10.0, 5.0),
    ("Demo Zone 2", ["Tue", "Thu", "Sat"], time(6, 30), 20, 8.0, 4.0),
    ("Demo Zone 3", ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], time(5, 30), 15, 12.0, 6.0),
    ("Demo Zone 4", ["Sun", "Wed"], time(7, 0), 45, 6.0, 3.0),
]


def register(app: Flask) -> None:
    @app.cli.command("create-staff")
    @click.option("--name", prompt=True)
    @click.option("--username", prompt=True)
    @click.option("--role", type=click.Choice(Role.ALL), prompt=True)
    @click.password_option()
    def create_staff(name, username, role, password):
        data = current_app.data_access
        if data.find_staff_member(username):
            raise click.ClickException(f"{username} already exists.")
        data.add_staff_member(StaffMember(None, name, role, username, hash_password(password)))
        click.echo(f"Created {role} account {username}.")

    @app.cli.command("seed-demo")
    def seed_demo():
        data = current_app.data_access
        if data.list_zones():
            raise click.ClickException("Zones already exist; seed-demo only runs on an empty database.")
        location = f"Demo location (campus {CAMPUS_LATITUDE}, {CAMPUS_LONGITUDE})"
        controller_id = data.add_controller(IrrigationController(None, "Demo primary controller", "unknown"))
        for name, days, start, duration, flow, threshold in DEMO_ZONES:
            zone_id = data.add_zone(Zone(None, name, location, ZoneStatus.ACTIVE, WateringState.IDLE,
                                         flow, threshold, controller_id))
            data.add_schedule(WateringSchedule(None, zone_id, days, start, duration))
        current_app.background.planner.plan()
        click.echo(f"Added {len(DEMO_ZONES)} demo zones and planned their next 7 days of waterings.")

    @app.cli.command("retrieve-weather")
    def retrieve_weather():
        jobs = current_app.background
        reading = jobs.weather.retrieve()
        if reading is None:
            raise click.ClickException("Retrieval failed; see the retrieval log on the dashboard.")
        created = jobs.skip.generate_notifications(reading)
        click.echo(f"Reading {reading.id}: {reading.rainfall_amount} mm over {reading.forecast_period}; "
                   f"{len(created)} new rain-skip notification(s).")
