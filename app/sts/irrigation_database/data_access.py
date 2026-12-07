"""Data Access interface, provided by the Irrigation Database (P2 6.3).

P2 10.2: "the Irrigation Service reads and writes zones and schedules only
through Data Access". Nothing outside this module runs SQL.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, time
from pathlib import Path
from typing import Optional

from sts.authentication.staff_member import StaffMember
from sts.irrigation_service.domain import (
    ConfigurationChange,
    IrrigationController,
    ProblemReport,
    RainSkipNotification,
    ScheduledWatering,
    SkipDecision,
    WateringSchedule,
    WeatherReading,
    Zone,
)

SCHEMA = Path(__file__).with_name("schema.sql")


def _ts(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat(timespec="seconds") if value else None


def _dt(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


class DataAccess:
    def __init__(self, db_path: str):
        self.db_path = db_path

    # -- connection -----------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def create_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA.read_text(encoding="utf-8"))

    # -- row mappers ----------------------------------------------------
    @staticmethod
    def _zone(r) -> Zone:
        return Zone(r["id"], r["name"], r["location"], r["status"], r["watering_state"],
                    r["flow_rate"], r["rain_threshold"], r["controller_id"], _dt(r["watering_state_at"]))

    @staticmethod
    def _schedule(r) -> WateringSchedule:
        return WateringSchedule(r["id"], r["zone_id"], r["days"].split(",") if r["days"] else [],
                                time.fromisoformat(r["start_time"]), r["duration"])

    @staticmethod
    def _watering(r) -> ScheduledWatering:
        return ScheduledWatering(r["id"], r["schedule_id"], _dt(r["date_and_time"]), r["state"])

    @staticmethod
    def _reading(r) -> WeatherReading:
        return WeatherReading(r["id"], _dt(r["retrieved_at"]), r["rainfall_amount"], r["forecast_period"])

    @staticmethod
    def _notification(r) -> RainSkipNotification:
        return RainSkipNotification(r["id"], _dt(r["created_at"]), r["predicted_rainfall"], r["zone_id"],
                                    r["weather_reading_id"], r["scheduled_watering_id"], r["status"])

    @staticmethod
    def _staff(r) -> StaffMember:
        return StaffMember(r["id"], r["name"], r["role"], r["username"], r["password_hash"])

    @staticmethod
    def _problem(r) -> ProblemReport:
        return ProblemReport(r["id"], r["description"], _dt(r["reported_at"]), r["status"],
                             r["zone_id"], r["filed_by_id"])

    @staticmethod
    def _change(r) -> ConfigurationChange:
        return ConfigurationChange(r["id"], _dt(r["changed_at"]), r["old_value"], r["new_value"],
                                   r["zone_id"], r["made_by_id"])

    # -- IrrigationController -------------------------------------------
    def add_controller(self, c: IrrigationController) -> int:
        with self._connect() as conn:
            return conn.execute("INSERT INTO irrigation_controller (location, connection_state) VALUES (?, ?)",
                                (c.location, c.connection_state)).lastrowid

    def set_controller_connection_state(self, controller_id: int, state: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE irrigation_controller SET connection_state = ? WHERE id = ?", (state, controller_id))

    # -- StaffMember ----------------------------------------------------
    def add_staff_member(self, s: StaffMember) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO staff_member (name, role, username, password_hash) VALUES (?, ?, ?, ?)",
                (s.name, s.role, s.username, s.password_hash)).lastrowid

    def get_staff_member(self, staff_id: int) -> Optional[StaffMember]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM staff_member WHERE id = ?", (staff_id,)).fetchone()
        return self._staff(r) if r else None

    def find_staff_member(self, username: str) -> Optional[StaffMember]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM staff_member WHERE username = ?", (username,)).fetchone()
        return self._staff(r) if r else None

    # -- Zone -----------------------------------------------------------
    def add_zone(self, z: Zone) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO zone (name, location, status, watering_state, flow_rate, rain_threshold, controller_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (z.name, z.location, z.status, z.watering_state, z.flow_rate, z.rain_threshold,
                 z.controller_id)).lastrowid

    def list_zones(self, only_active: bool = False) -> list[Zone]:
        sql = "SELECT * FROM zone" + (" WHERE status = 'active'" if only_active else "") + " ORDER BY name"
        with self._connect() as conn:
            return [self._zone(r) for r in conn.execute(sql)]

    def get_zone(self, zone_id: int) -> Optional[Zone]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM zone WHERE id = ?", (zone_id,)).fetchone()
        return self._zone(r) if r else None

    def update_zone_settings(self, zone_id: int, flow_rate: float, rain_threshold: float) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE zone SET flow_rate = ?, rain_threshold = ? WHERE id = ?",
                         (flow_rate, rain_threshold, zone_id))

    def update_zone_watering_state(self, zone_id: int, state: str, at: datetime) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE zone SET watering_state = ?, watering_state_at = ? WHERE id = ?",
                         (state, _ts(at), zone_id))

    # -- WateringSchedule -------------------------------------------------
    def add_schedule(self, s: WateringSchedule) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO watering_schedule (zone_id, days, start_time, duration) VALUES (?, ?, ?, ?)",
                (s.zone_id, ",".join(s.days), s.start_time.strftime("%H:%M"), s.duration)).lastrowid

    def schedules_for_zone(self, zone_id: int) -> list[WateringSchedule]:
        with self._connect() as conn:
            return [self._schedule(r) for r in
                    conn.execute("SELECT * FROM watering_schedule WHERE zone_id = ? ORDER BY id", (zone_id,))]

    def get_schedule(self, schedule_id: int) -> Optional[WateringSchedule]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM watering_schedule WHERE id = ?", (schedule_id,)).fetchone()
        return self._schedule(r) if r else None

    def update_schedule(self, s: WateringSchedule) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE watering_schedule SET days = ?, start_time = ?, duration = ? WHERE id = ?",
                         (",".join(s.days), s.start_time.strftime("%H:%M"), s.duration, s.id))

    # -- ScheduledWatering ------------------------------------------------
    def ensure_scheduled_watering(self, schedule_id: int, at: datetime) -> ScheduledWatering:
        """Return the ScheduledWatering for this schedule and time, creating it as planned."""
        with self._connect() as conn:
            conn.execute("INSERT OR IGNORE INTO scheduled_watering (schedule_id, date_and_time, state)"
                         " VALUES (?, ?, 'planned')", (schedule_id, _ts(at)))
            r = conn.execute("SELECT * FROM scheduled_watering WHERE schedule_id = ? AND date_and_time = ?",
                             (schedule_id, _ts(at))).fetchone()
        return self._watering(r)

    def get_scheduled_watering(self, watering_id: int) -> Optional[ScheduledWatering]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM scheduled_watering WHERE id = ?", (watering_id,)).fetchone()
        return self._watering(r) if r else None

    def waterings_for_zone(self, zone_id: int, start: datetime, end: datetime) -> list[ScheduledWatering]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT w.* FROM scheduled_watering w JOIN watering_schedule s ON s.id = w.schedule_id"
                " WHERE s.zone_id = ? AND w.date_and_time >= ? AND w.date_and_time < ?"
                " ORDER BY w.date_and_time", (zone_id, _ts(start), _ts(end)))
            return [self._watering(r) for r in rows]

    def planned_waterings_due(self, up_to: datetime) -> list[ScheduledWatering]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM scheduled_watering WHERE state = 'planned' AND date_and_time <= ?"
                                " ORDER BY date_and_time", (_ts(up_to),))
            return [self._watering(r) for r in rows]

    def delete_planned_waterings_from(self, schedule_id: int, start: datetime) -> None:
        """Drop future planned waterings of a schedule so they are regenerated after a schedule change.
        Waterings that already have a notification are kept."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM scheduled_watering WHERE schedule_id = ? AND state = 'planned' AND date_and_time >= ?"
                " AND id NOT IN (SELECT scheduled_watering_id FROM rain_skip_notification)",
                (schedule_id, _ts(start)))

    def set_scheduled_watering_state(self, watering_id: int, state: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE scheduled_watering SET state = ? WHERE id = ?", (state, watering_id))

    # -- WeatherReading and retrieval log -------------------------------
    def add_weather_reading(self, w: WeatherReading) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO weather_reading (retrieved_at, rainfall_amount, forecast_period) VALUES (?, ?, ?)",
                (_ts(w.retrieved_at), w.rainfall_amount, w.forecast_period)).lastrowid

    def add_forecast_hours(self, reading_id: int, hours: list[tuple[datetime, float]]) -> None:
        with self._connect() as conn:
            conn.executemany("INSERT INTO weather_forecast_hour (weather_reading_id, hour, precipitation)"
                             " VALUES (?, ?, ?)", [(reading_id, _ts(h), p) for h, p in hours])

    def forecast_rain_between(self, reading_id: int, start: datetime, end: datetime) -> float:
        """Sum of forecast precipitation for the hours in [start, end)."""
        with self._connect() as conn:
            r = conn.execute("SELECT COALESCE(SUM(precipitation), 0) FROM weather_forecast_hour"
                             " WHERE weather_reading_id = ? AND hour >= ? AND hour < ?",
                             (reading_id, _ts(start), _ts(end))).fetchone()
        return float(r[0])

    def forecast_end(self, reading_id: int) -> Optional[datetime]:
        with self._connect() as conn:
            r = conn.execute("SELECT MAX(hour) FROM weather_forecast_hour WHERE weather_reading_id = ?",
                             (reading_id,)).fetchone()
        return _dt(r[0]) if r and r[0] else None

    def latest_weather_reading(self) -> Optional[WeatherReading]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM weather_reading ORDER BY retrieved_at DESC, id DESC LIMIT 1").fetchone()
        return self._reading(r) if r else None

    def get_weather_reading(self, reading_id: int) -> Optional[WeatherReading]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM weather_reading WHERE id = ?", (reading_id,)).fetchone()
        return self._reading(r) if r else None

    def log_retrieval(self, attempted_at: datetime, succeeded: bool, message: str,
                      reading_id: Optional[int] = None) -> None:
        with self._connect() as conn:
            conn.execute("INSERT INTO weather_retrieval_log (attempted_at, succeeded, message, weather_reading_id)"
                         " VALUES (?, ?, ?, ?)", (_ts(attempted_at), int(succeeded), message, reading_id))

    def retrieval_log(self, limit: int = 48) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM weather_retrieval_log ORDER BY attempted_at DESC, id DESC LIMIT ?",
                                (limit,))
            return [dict(r) for r in rows]

    # -- RainSkipNotification -------------------------------------------
    def add_notification(self, n: RainSkipNotification) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO rain_skip_notification (created_at, predicted_rainfall, status, zone_id,"
                " weather_reading_id, scheduled_watering_id) VALUES (?, ?, ?, ?, ?, ?)",
                (_ts(n.created_at), n.predicted_rainfall, n.status, n.zone_id, n.weather_reading_id,
                 n.scheduled_watering_id)).lastrowid

    def get_notification(self, notification_id: int) -> Optional[RainSkipNotification]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM rain_skip_notification WHERE id = ?", (notification_id,)).fetchone()
        return self._notification(r) if r else None

    def notification_for_watering(self, watering_id: int) -> Optional[RainSkipNotification]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM rain_skip_notification WHERE scheduled_watering_id = ?"
                             " ORDER BY id DESC LIMIT 1", (watering_id,)).fetchone()
        return self._notification(r) if r else None

    def active_notifications(self, zone_id: Optional[int] = None) -> list[RainSkipNotification]:
        sql = "SELECT * FROM rain_skip_notification WHERE status = 'Active'"
        args: tuple = ()
        if zone_id is not None:
            sql += " AND zone_id = ?"
            args = (zone_id,)
        with self._connect() as conn:
            return [self._notification(r) for r in conn.execute(sql + " ORDER BY created_at", args)]

    def set_notification_status(self, notification_id: int, status: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE rain_skip_notification SET status = ? WHERE id = ?", (status, notification_id))

    # -- SkipDecision ---------------------------------------------------
    def add_skip_decision(self, d: SkipDecision) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO skip_decision (approved_at, approver_id, notification_id) VALUES (?, ?, ?)",
                (_ts(d.approved_at), d.approver_id, d.notification_id)).lastrowid

    def skip_decision_for(self, notification_id: int) -> Optional[SkipDecision]:
        with self._connect() as conn:
            r = conn.execute("SELECT * FROM skip_decision WHERE notification_id = ?", (notification_id,)).fetchone()
        return SkipDecision(r["id"], _dt(r["approved_at"]), r["approver_id"], r["notification_id"]) if r else None

    # -- ProblemReport --------------------------------------------------
    def add_problem_report(self, p: ProblemReport) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO problem_report (description, reported_at, status, zone_id, filed_by_id)"
                " VALUES (?, ?, ?, ?, ?)",
                (p.description, _ts(p.reported_at), p.status, p.zone_id, p.filed_by_id)).lastrowid

    def problem_reports_for_zone(self, zone_id: int, status: Optional[str] = None) -> list[ProblemReport]:
        sql, args = "SELECT * FROM problem_report WHERE zone_id = ?", [zone_id]
        if status is not None:
            sql += " AND status = ?"
            args.append(status)
        with self._connect() as conn:
            return [self._problem(r) for r in conn.execute(sql + " ORDER BY reported_at DESC", args)]

    def set_problem_report_status(self, report_id: int, status: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE problem_report SET status = ? WHERE id = ?", (status, report_id))

    # -- ConfigurationChange --------------------------------------------
    def add_configuration_change(self, c: ConfigurationChange) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO configuration_change (changed_at, old_value, new_value, zone_id, made_by_id)"
                " VALUES (?, ?, ?, ?, ?)",
                (_ts(c.changed_at), c.old_value, c.new_value, c.zone_id, c.made_by_id)).lastrowid

    def configuration_changes_for_zone(self, zone_id: int) -> list[ConfigurationChange]:
        with self._connect() as conn:
            return [self._change(r) for r in conn.execute(
                "SELECT * FROM configuration_change WHERE zone_id = ? ORDER BY changed_at DESC, id DESC", (zone_id,))]
