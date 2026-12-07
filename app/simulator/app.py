"""Simulated external systems: the Irrigation Controller and the Weather API.

Neither is part of STS (P2 2.1 and 6.3: both are outside the system). They
are simulated because:
  * Irrigation Controller: P2 10.3 R1 - no controller documentation was
    received, and "the simulated controller ... is the working assumption
    for P3". P2 10.2 asks for a simulator that "returns zone status and
    connection state on demand and can confirm, decline or not answer a skip
    or a configuration".
  * Weather API: P2 10.2 asks for a test "with a simulated rainfall above a
    zone threshold". The simulator answers in the same shape as Open-Meteo
    (the API used in spike S-01), so STS uses the same client code for both.

Run it in its own terminal:  python -m simulator  (port 5001 by default).
A control page at http://127.0.0.1:5001/ sets how each command is answered.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta

from flask import Flask, jsonify, redirect, render_template, request, url_for

from sts import clock

app = Flask(__name__)

# How long a "no answer" holds the request open. Longer than any STS timeout.
NO_ANSWER_SECONDS = 150

_lock = threading.Lock()
state = {
    # How each kind of controller command is answered.
    "status_mode": "answer",        # answer | no_answer
    "configuration_mode": "confirm",  # confirm | decline | no_answer
    "skip_mode": "confirm",         # confirm | decline | no_answer
    "offline_zones": set(),         # zone ids reported as offline
    "watering_until": {},           # zone id -> datetime the current watering ends
    "skipped": set(),               # (zone id, ISO time) the controller agreed to skip
    "configurations": {},           # zone id -> last configuration received
    # Weather: rainfall (mm) per forecast hour for the next 48 hours.
    "rain_per_hour": 0.0,
    "rain_hours": 0,                # how many of the coming hours have that rain
    "weather_mode": "answer",       # answer | error
    "log": [],
}


def _log(text: str) -> None:
    with _lock:
        state["log"].insert(0, f"{clock.now():%Y-%m-%d %H:%M:%S}  {text}")
        del state["log"][200:]


def _hold_if_no_answer(mode_key: str) -> bool:
    if state[mode_key] == "no_answer":
        time.sleep(NO_ANSWER_SECONDS)
        return True
    return False


# --- Irrigation Controller ---------------------------------------------------

@app.get("/controller/zones/<int:zone_id>/status")
def zone_status(zone_id: int):
    _log(f"status request for zone {zone_id}")
    if _hold_if_no_answer("status_mode"):
        return jsonify(error="no answer"), 504
    now = clock.now()
    if zone_id in state["offline_zones"]:
        watering_state = "offline"
    elif state["watering_until"].get(zone_id, now) > now:
        watering_state = "watering"
    else:
        watering_state = "idle"
    return jsonify(zone_id=zone_id, watering_state=watering_state, connection_state="connected",
                   reported_at=now.isoformat())


@app.post("/controller/zones/<int:zone_id>/configuration")
def configure(zone_id: int):
    body = request.get_json(force=True)
    _log(f"configuration for zone {zone_id}: {body} -> {state['configuration_mode']}")
    if _hold_if_no_answer("configuration_mode"):
        return jsonify(error="no answer"), 504
    if state["configuration_mode"] == "decline":
        return jsonify(confirmed=False)
    state["configurations"][zone_id] = body
    return jsonify(confirmed=True)


@app.post("/controller/zones/<int:zone_id>/skip")
def skip(zone_id: int):
    body = request.get_json(force=True)
    _log(f"skip zone {zone_id} at {body.get('date_and_time')} -> {state['skip_mode']}")
    if _hold_if_no_answer("skip_mode"):
        return jsonify(error="no answer"), 504
    if state["skip_mode"] == "decline":
        return jsonify(acknowledged=False)
    state["skipped"].add((zone_id, body.get("date_and_time")))
    return jsonify(acknowledged=True)


@app.post("/controller/zones/<int:zone_id>/water")
def water(zone_id: int):
    """FR-02: STS sends each planned watering at its time; the controller runs it."""
    body = request.get_json(force=True)
    when, minutes = body.get("date_and_time"), int(body.get("duration", 0))
    if (zone_id, when) in state["skipped"]:
        _log(f"watering zone {zone_id} at {when}: not run, it was skipped")
        return jsonify(started=False, reason="skipped")
    state["watering_until"][zone_id] = clock.now() + timedelta(minutes=minutes)
    _log(f"watering zone {zone_id} at {when} for {minutes} min: started")
    return jsonify(started=True)


# --- Weather API (Open-Meteo response shape) ---------------------------------

@app.get("/v1/forecast")
def forecast():
    if state["weather_mode"] == "error":
        _log("weather request -> error")
        return jsonify(error=True, reason="simulated outage"), 503
    now = clock.now().replace(minute=0, second=0)
    times, rain = [], []
    for h in range(48):
        times.append((now + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M"))
        rain.append(state["rain_per_hour"] if h < state["rain_hours"] else 0.0)
    current = state["rain_per_hour"] if state["rain_hours"] > 0 else 0.0
    _log(f"weather request -> {state['rain_per_hour']} mm/h for {state['rain_hours']} h")
    return jsonify(
        latitude=float(request.args.get("latitude", 0)), longitude=float(request.args.get("longitude", 0)),
        timezone="America/Chicago",
        current={"time": now.strftime("%Y-%m-%dT%H:%M"), "precipitation": current},
        hourly={"time": times, "precipitation": rain},
        hourly_units={"precipitation": "mm"},
    )


# --- Control page --------------------------------------------------------------

@app.get("/")
def control_page():
    return render_template("control.html", state=state)


@app.post("/control")
def control():
    f = request.form
    with _lock:
        for key in ("status_mode", "configuration_mode", "skip_mode", "weather_mode"):
            if key in f:
                state[key] = f[key]
        if "rain_per_hour" in f:
            state["rain_per_hour"] = max(0.0, float(f["rain_per_hour"] or 0))
            state["rain_hours"] = max(0, min(48, int(f.get("rain_hours") or 0)))
        if "offline_zones" in f:
            state["offline_zones"] = {int(z) for z in f["offline_zones"].replace(" ", "").split(",") if z}
    _log(f"control changed: {dict(f)}")
    return redirect(url_for("control_page"))


def main() -> None:
    import os
    app.run(host="127.0.0.1", port=int(os.environ.get("STS_SIMULATOR_PORT", "5001")), threaded=True)


if __name__ == "__main__":
    main()
