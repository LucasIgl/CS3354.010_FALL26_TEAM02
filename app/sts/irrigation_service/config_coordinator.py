"""ConfigCoordinator: control object for UC-04 Configure Zones and Thresholds.

Source: P2 5.2.2 (scenario table and analysis sequence diagram) and the
UC-04 flows in P2 4.2. Each public method is one message from the table.
P2 6.5 places ConfigCoordinator in the Irrigation Service.

Validation rules for UC-04 A1 (agreed for P3; P2 gives none): flow rate
greater than 0 gal/min, rain threshold 0 mm or more, at least one day, a
valid start time, duration 1 to 120 minutes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from typing import Optional

from sts import clock
from sts.irrigation_database.data_access import DataAccess
from sts.irrigation_service.controller_interface import ControllerInterface, ControllerUnreachable
from sts.irrigation_service.domain import ConfigurationChange, WateringSchedule, Zone
from sts.irrigation_service.watering_planner import DAY_NAMES, WateringPlanner

MIN_DURATION, MAX_DURATION = 1, 120


@dataclass
class ZoneSettings:
    """The new settings the administrator enters at UC-04 step (3)."""
    flow_rate: float
    rain_threshold: float
    schedules: list[WateringSchedule]


@dataclass
class SaveResult:
    saved: bool
    message: str
    errors: list[str] = field(default_factory=list)


class ConfigCoordinator:
    def __init__(self, data: DataAccess, controller: ControllerInterface, planner: WateringPlanner):
        self.data = data
        self.controller = controller
        self.planner = planner

    # -- UC-04 messages 2a to 2c -----------------------------------------
    def get_zones_and_settings(self) -> list[tuple[Zone, list[WateringSchedule]]]:
        """2a: ConfigView asks for the current zones and settings."""
        return [(z, self.ask_zone_settings(z)) for z in self.data.list_zones()]

    def ask_zone_settings(self, zone: Zone) -> list[WateringSchedule]:
        """2b: ask each zone for its settings and schedules."""
        return self.data.schedules_for_zone(zone.id)

    # -- UC-04 messages 4a to 6d -----------------------------------------
    def save_settings(self, zone_id: int, new: ZoneSettings, admin_id: int) -> SaveResult:
        """4a: ConfigView passes the new settings."""
        zone = self.data.get_zone(zone_id)
        if zone is None:
            return SaveResult(False, "No such zone.")
        errors = self.check_settings(new, zone_id)                          # 4b
        if errors:
            # UC-04 A1: "No settings are actually changed, and the user is notified". Redo (3).
            return SaveResult(False, "The settings were not saved.", errors)
        try:
            confirmed = self.send_settings(zone, new)                         # 4c
        except ControllerUnreachable:
            confirmed = False
        if not confirmed:
            # UC-04 A2: "Settings are not saved, and the User is notified that the
            # irrigation controller was not able to be configured."
            return SaveResult(False, "The irrigation controller could not be configured, so the settings were not saved.")
        old_value = self._describe(zone.flow_rate, zone.rain_threshold, self.data.schedules_for_zone(zone_id))
        self.update_zone(zone, new)                                           # 6a
        self.update_schedules(new.schedules)                                  # 6b
        self.record_change(zone, old_value, new, admin_id)                    # 6c
        return SaveResult(True, "Settings saved and sent to the irrigation controller.")   # 6d

    def check_settings(self, new: ZoneSettings, zone_id: int) -> list[str]:
        """4b: check the settings are valid (UC-04 A1)."""
        errors = []
        if not new.flow_rate > 0:
            errors.append("Flow rate must be greater than 0 gal/min.")
        if not new.rain_threshold >= 0:
            errors.append("Rain threshold must be 0 mm or more.")
        if not new.schedules:
            errors.append("The zone needs a watering schedule.")
        own = {s.id for s in self.data.schedules_for_zone(zone_id)}
        for s in new.schedules:
            if s.id not in own:
                errors.append("A schedule does not belong to this zone.")
            if not s.days or any(d not in DAY_NAMES for d in s.days):
                errors.append("Choose at least one watering day.")
            if not isinstance(s.start_time, time):
                errors.append("Enter a valid start time.")
            if not (isinstance(s.duration, int) and MIN_DURATION <= s.duration <= MAX_DURATION):
                errors.append(f"Duration must be {MIN_DURATION} to {MAX_DURATION} minutes.")
        return errors

    def send_settings(self, zone: Zone, new: ZoneSettings) -> bool:
        """4c: send the updated settings to the Irrigation Controller."""
        return self.controller.send_configuration(zone.id, {
            "flow_rate": new.flow_rate,
            "rain_threshold": new.rain_threshold,
            "schedules": [{"days": s.days, "start_time": s.start_time.strftime("%H:%M"), "duration": s.duration}
                          for s in new.schedules],
        })

    def update_zone(self, zone: Zone, new: ZoneSettings) -> None:
        """6a: update flow rate and rain threshold."""
        self.data.update_zone_settings(zone.id, new.flow_rate, new.rain_threshold)

    def update_schedules(self, schedules: list[WateringSchedule]) -> None:
        """6b: update the watering schedule, then re-plan its future waterings (FR-02)."""
        now = clock.now()
        for s in schedules:
            self.data.update_schedule(s)
            self.data.delete_planned_waterings_from(s.id, now)
        self.planner.plan(now)

    def record_change(self, zone: Zone, old_value: str, new: ZoneSettings, admin_id: int) -> ConfigurationChange:
        """6c: record the change with admin and time."""
        c = ConfigurationChange(None, clock.now(), old_value,
                                self._describe(new.flow_rate, new.rain_threshold, new.schedules), zone.id, admin_id)
        c.id = self.data.add_configuration_change(c)
        return c

    @staticmethod
    def _describe(flow_rate: float, threshold: float, schedules: list[WateringSchedule]) -> str:
        sched = "; ".join(f"{','.join(s.days)} {s.start_time:%H:%M} for {s.duration} min" for s in schedules)
        return f"flow rate {flow_rate:g} gal/min, rain threshold {threshold:g} mm, schedule {sched}"
