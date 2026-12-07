"""Web Dashboard (UI), P2 6.3. Holds the two boundary objects from P2 5.2:

  DashboardView  - UC-01 zone list and detail, UC-02 rain-skip screens,
                   FR-07 problem reporting
  ConfigView     - UC-04 configuration screens

The Web Dashboard requires only the Dashboard API and the Auth API (P2 6.3);
it never touches the database (P2 6.6 information hiding). Sign-in is
enforced for every route by auth_api.guard before these functions run.
"""

from __future__ import annotations

from datetime import time

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from sts.authentication.auth_api import requires_administrator
from sts.irrigation_service.config_coordinator import ZoneSettings
from sts.irrigation_service.domain import WateringSchedule
from sts.irrigation_service.watering_planner import DAY_NAMES
from sts.irrigation_service.weather_client import WeatherUnavailable

bp = Blueprint("dashboard", __name__)


def api():
    return current_app.dashboard_api


# =========================== DashboardView ===================================

@bp.get("/")
def zone_list():
    """UC-01 step (2), with A2 (stale weather) and 3.4 2a (no active zones)."""
    zl = api().zone_list()
    notifications = api().active_notifications()
    return render_template("zone_list.html", zl=zl, notifications=notifications,
                           zones={r.zone.id: r.zone for r in zl.rows},
                           waterings={n.id: api().watering(n.scheduled_watering_id) for n in notifications})


@bp.post("/weather/refresh")
def refresh_weather():
    """UC-01 A2: "encourage the user to request a refresh of the weather data"."""
    jobs = current_app.background
    reading = jobs.weather.retrieve()
    if reading is None:
        flash("Weather refresh failed. The last reading is still shown; see the retrieval log.", "alert")
    else:
        created = jobs.skip.generate_notifications(reading)
        flash(f"Weather refreshed. {len(created)} new rain-skip notification(s).", "ok")
    return redirect(url_for("dashboard.zone_list"))


@bp.get("/weather/log")
def weather_log():
    """FR-01 acceptance criterion: "checking the retrieval log"."""
    return render_template("weather_log.html", log=api().retrieval_log())


@bp.get("/zones/<int:zone_id>")
def zone_detail(zone_id: int):
    """UC-01 steps (3) to (6), with A1 (controller unreachable)."""
    detail = api().zone_detail(zone_id)
    if detail is None:
        abort(404)
    return render_template("zone_detail.html", d=detail, changes=api().configuration_changes(zone_id)[:5])


@bp.post("/zones/<int:zone_id>/problems")
def report_problem(zone_id: int):
    """FR-07 / UC-03: maintenance staff (and administrators) report a zone problem."""
    error = api().report_problem(zone_id, request.form.get("description", ""), g.staff.id)
    flash(error or "Problem reported. It now shows on this zone.", "alert" if error else "ok")
    return redirect(url_for("dashboard.zone_detail", zone_id=zone_id))


@bp.post("/problems/<int:report_id>/resolve")
@requires_administrator
def resolve_problem(report_id: int):
    api().resolve_problem(report_id)
    flash("Problem marked resolved.", "ok")
    return redirect(request.form.get("back") or url_for("dashboard.zone_list"))


@bp.get("/notifications/<int:notification_id>")
@requires_administrator
def open_notification(notification_id: int):
    """UC-02 step (1) -> messages 2a to 4c: verify, then show rainfall and the watering."""
    try:
        check = api().skip.verify_skip(notification_id)
    except LookupError:
        abort(404)
    except ValueError as e:
        flash(str(e), "alert")
        return redirect(url_for("dashboard.zone_list"))
    except WeatherUnavailable:
        flash("The weather service did not answer, so the skip cannot be verified now. Try again shortly.", "alert")
        return redirect(url_for("dashboard.zone_list"))
    return render_template("notification.html", c=check)


@bp.post("/notifications/<int:notification_id>/confirm")
@requires_administrator
def confirm_skip(notification_id: int):
    """UC-02 step (5) -> messages 6a to 8d."""
    try:
        outcome = api().skip.confirm_skip(notification_id, g.staff.id)
    except (LookupError, ValueError) as e:
        flash(str(e), "alert")
        return redirect(url_for("dashboard.zone_list"))
    n = api().notification(notification_id)
    if not outcome.confirmed:
        flash(outcome.message, "alert")
        return redirect(url_for("dashboard.zone_detail", zone_id=n.zone_id))
    return render_template("skip_confirmed.html", outcome=outcome, zone=api().zone(n.zone_id),
                           watering=api().watering(n.scheduled_watering_id), approver=g.staff)


@bp.post("/notifications/<int:notification_id>/reject")
@requires_administrator
def reject_skip(notification_id: int):
    """UC-02 A2: the administrator rejects; the watering stays, the notification is marked missed."""
    try:
        api().skip.reject_skip(notification_id)
        flash("Skip rejected. The watering will run as scheduled.", "ok")
    except (LookupError, ValueError) as e:
        flash(str(e), "alert")
    return redirect(url_for("dashboard.zone_list"))


# Data endpoints (QR-04 "100% of data endpoints shall reject unauthenticated requests").
@bp.get("/api/zones")
def api_zones():
    zl = api().zone_list()
    return jsonify(
        weather_stale=zl.weather_stale,
        last_weather_retrieval=zl.last_reading.retrieved_at.isoformat() if zl.last_reading else None,
        zones=[{
            "id": r.zone.id, "name": r.zone.name, "location": r.zone.location,
            "next_watering": r.next_watering.date_and_time.isoformat() if r.next_watering else None,
            "rain_skip_notification": r.notification.id if r.notification else None,
        } for r in zl.rows])


@bp.get("/api/zones/<int:zone_id>")
def api_zone(zone_id: int):
    d = api().zone_detail(zone_id)
    if d is None:
        abort(404)
    return jsonify(id=d.zone.id, name=d.zone.name, watering_state=d.watering_state,
                   status_received_at=d.status_received_at.isoformat() if d.status_received_at else None,
                   controller_unreachable=d.controller_unreachable,
                   open_problem_reports=[p.description for p in d.open_problems])


# ============================= ConfigView ====================================

@bp.get("/configuration")
@requires_administrator
def configuration():
    """UC-04 step (1) -> messages 2a to 2c: show zones and settings."""
    return render_template("configuration.html", zones=api().config.get_zones_and_settings())


@bp.route("/configuration/zones/<int:zone_id>", methods=["GET", "POST"])
@requires_administrator
def configure_zone(zone_id: int):
    """UC-04 step (3) -> messages 4a to 6d, with A1 (invalid) and A2 (controller does not confirm)."""
    zone = api().zone(zone_id)
    if zone is None:
        abort(404)
    schedules = api().config.ask_zone_settings(zone)
    errors, form = [], request.form
    if request.method == "POST":
        new, parse_errors = _read_settings(form, schedules)
        if parse_errors:
            errors = parse_errors
        else:
            result = api().config.save_settings(zone_id, new, g.staff.id)
            if result.saved:
                flash(result.message, "ok")
                return redirect(url_for("dashboard.configuration"))
            errors = result.errors or [result.message]
    return render_template("configure_zone.html", zone=zone, schedules=schedules, errors=errors,
                           form=form, days=DAY_NAMES)


def _read_settings(form, schedules) -> tuple[ZoneSettings | None, list[str]]:
    errors = []

    def number(name, label):
        try:
            return float(form.get(name, ""))
        except ValueError:
            errors.append(f"{label} must be a number.")
            return None

    flow = number("flow_rate", "Flow rate")
    threshold = number("rain_threshold", "Rain threshold")
    new_schedules = []
    for s in schedules:
        days = form.getlist(f"days_{s.id}")
        try:
            start = time.fromisoformat(form.get(f"start_{s.id}", ""))
        except ValueError:
            errors.append("Enter a valid start time (HH:MM).")
            start = None
        try:
            duration = int(form.get(f"duration_{s.id}", ""))
        except ValueError:
            errors.append("Duration must be a whole number of minutes.")
            duration = None
        new_schedules.append(WateringSchedule(s.id, s.zone_id, days, start, duration))
    if errors:
        return None, errors
    return ZoneSettings(flow, threshold, new_schedules), []
