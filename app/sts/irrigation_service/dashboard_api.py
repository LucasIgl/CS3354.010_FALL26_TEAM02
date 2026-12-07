"""Dashboard API, provided by the Irrigation Service to the Web Dashboard (P2 6.3).

P2 6.6: "Dashboard doesn't access the database directly" (information
hiding). The Web Dashboard calls only this class; this class uses Data
Access, the Controller Interface and the two coordinators.

UC-01 Monitor Zones and Schedules (P2 4.2, with alternate flows) and
FR-07 problem reporting (UC-03, P2 10.2 Web Dashboard row) live here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sts import clock
from sts.irrigation_database.data_access import DataAccess
from sts.irrigation_service.config_coordinator import ConfigCoordinator
from sts.irrigation_service.controller_interface import ControllerInterface, ControllerUnreachable
from sts.irrigation_service.domain import (
    ProblemReport,
    RainSkipNotification,
    ScheduledWatering,
    WateringSchedule,
    WeatherReading,
    Zone,
)
from sts.irrigation_service.skip_coordinator import SkipCoordinator
from sts.irrigation_service.weather_service import WeatherService


class ProblemStatus:
    """ProblemReport.Status values (agreed for P3; P2 5.1 names the attribute only)."""
    OPEN = "Open"
    RESOLVED = "Resolved"


@dataclass
class ZoneRow:
    """One line of the UC-01 step (2) zone list."""
    zone: Zone
    next_watering: Optional[ScheduledWatering]
    notification: Optional[RainSkipNotification]


@dataclass
class ZoneList:
    rows: list[ZoneRow]
    last_reading: Optional[WeatherReading]
    weather_stale: bool                      # UC-01 A2


@dataclass
class ZoneDetail:
    """UC-01 step (6)."""
    zone: Zone
    watering_state: str
    status_received_at: Optional[datetime]
    controller_unreachable: bool             # UC-01 A1
    schedules: list[WateringSchedule]
    waterings: list[ScheduledWatering]       # next week (P2 3.4 UC-01 step 6)
    notifications: list[RainSkipNotification]
    open_problems: list[ProblemReport]


class DashboardAPI:
    def __init__(self, data: DataAccess, weather: WeatherService, controller: ControllerInterface,
                 skip: SkipCoordinator, config: ConfigCoordinator):
        self.data = data
        self.weather = weather
        self.controller = controller
        self.skip = skip
        self.config = config

    # -- UC-01 step (2): one call for the whole list (P2 10.3 R7) --------
    def zone_list(self) -> ZoneList:
        now = clock.now()
        rows = []
        for zone in self.data.list_zones(only_active=True):
            upcoming = [w for w in self.data.waterings_for_zone(zone.id, now, now + timedelta(days=7))
                        if w.state == "planned"]
            active = self.data.active_notifications(zone.id)
            rows.append(ZoneRow(zone, upcoming[0] if upcoming else None, active[0] if active else None))
        reading = self.weather.latest()
        return ZoneList(rows, reading, WeatherService.is_stale(reading))

    # -- UC-01 steps (4) to (6) ------------------------------------------
    def zone_detail(self, zone_id: int) -> Optional[ZoneDetail]:
        zone = self.data.get_zone(zone_id)
        if zone is None:
            return None
        unreachable = False
        try:
            report = self.controller.get_zone_status(zone.id)                 # (4)-(5)
            self.data.update_zone_watering_state(zone.id, report.watering_state, report.reported_at)
            state, received = report.watering_state, report.reported_at
        except ControllerUnreachable:
            # UC-01 A1 with P1 3.4 5a: show last known status with its time,
            # labelled "controller unreachable".
            unreachable = True
            state, received = zone.watering_state, zone.watering_state_at
        now = clock.now()
        return ZoneDetail(
            zone=zone,
            watering_state=state,
            status_received_at=received,
            controller_unreachable=unreachable,
            schedules=self.data.schedules_for_zone(zone.id),
            waterings=self.data.waterings_for_zone(zone.id, now.replace(hour=0, minute=0, second=0),
                                                   now + timedelta(days=7)),
            notifications=self.data.active_notifications(zone.id),
            open_problems=self.data.problem_reports_for_zone(zone.id, ProblemStatus.OPEN),
        )

    def active_notifications(self) -> list[RainSkipNotification]:
        return self.data.active_notifications()

    def notification(self, notification_id: int) -> Optional[RainSkipNotification]:
        return self.data.get_notification(notification_id)

    def zone(self, zone_id: int) -> Optional[Zone]:
        return self.data.get_zone(zone_id)

    def watering(self, watering_id: int) -> Optional[ScheduledWatering]:
        return self.data.get_scheduled_watering(watering_id)

    def retrieval_log(self) -> list[dict]:
        return self.data.retrieval_log()

    # -- FR-07 / UC-03: problem reporting --------------------------------
    def report_problem(self, zone_id: int, description: str, staff_id: int) -> Optional[str]:
        """Returns an error message, or None when the report was filed."""
        description = description.strip()
        if self.data.get_zone(zone_id) is None:
            return "No such zone."
        if not description:
            return "Describe the problem before submitting."
        if len(description) > 1000:
            return "Keep the description under 1000 characters."
        self.data.add_problem_report(ProblemReport(None, description, clock.now(), ProblemStatus.OPEN,
                                                   zone_id, staff_id))
        return None

    def resolve_problem(self, report_id: int) -> None:
        self.data.set_problem_report_status(report_id, ProblemStatus.RESOLVED)

    def configuration_changes(self, zone_id: int):
        return self.data.configuration_changes_for_zone(zone_id)
