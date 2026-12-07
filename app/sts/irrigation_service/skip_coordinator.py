"""SkipCoordinator: control object for UC-02 Act on Rain-Skip Notification.

Source: P2 5.2.1 (scenario table and analysis sequence diagram). Each public
method below is one message from that table; the step number is in its name
in the comment. P2 6.5 places SkipCoordinator in the Irrigation Service.

Also: notification generation (FR-03; P2 10.2 rain-skip row), using
  * forecast rainfall summed from the reading time until the watering time,
    compared with the zone's rain threshold (agreed for P3);
  * P2 section 11 Q6: raised at the first hourly reading that meets the
    threshold, and no later than one hour before the ScheduledWatering;
  * P2 10.3 R9: only from readings less than two hours old.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from sts import clock
from sts.irrigation_database.data_access import DataAccess
from sts.irrigation_service.controller_interface import ControllerInterface, ControllerUnreachable
from sts.irrigation_service.domain import (
    NotificationStatus,
    RainSkipNotification,
    ScheduledWatering,
    ScheduledWateringState,
    SkipDecision,
    WeatherReading,
    Zone,
)
from sts.irrigation_service.weather_service import WeatherService

LATEST_RAISE_BEFORE_WATERING = timedelta(hours=1)   # P2 section 11 Q6


@dataclass
class SkipCheck:
    """What DashboardView shows at UC-02 step (4c)."""
    notification: RainSkipNotification
    zone: Zone
    watering: ScheduledWatering
    observed_rainfall: float
    forecast_rainfall: float
    threshold_met: bool


@dataclass
class SkipOutcome:
    """What DashboardView shows at UC-02 step (8d), or why it could not."""
    confirmed: bool
    message: str
    decision: Optional[SkipDecision] = None


class SkipCoordinator:
    def __init__(self, data: DataAccess, weather: WeatherService, controller: ControllerInterface):
        self.data = data
        self.weather = weather
        self.controller = controller

    # -- FR-03: notification generation ----------------------------------
    def generate_notifications(self, reading: WeatherReading) -> list[RainSkipNotification]:
        now = clock.now()
        if WeatherService.is_stale(reading):
            return []
        created = []
        horizon = self.data.forecast_end(reading.id)
        if horizon is None:
            return []
        for zone in self.data.list_zones(only_active=True):
            for watering in self.data.waterings_for_zone(zone.id, now, horizon):
                if watering.state != ScheduledWateringState.PLANNED:
                    continue
                if now > watering.date_and_time - LATEST_RAISE_BEFORE_WATERING:
                    continue
                if self.data.notification_for_watering(watering.id) is not None:
                    continue   # one notification per watering
                predicted = self.data.forecast_rain_between(reading.id, now.replace(minute=0, second=0),
                                                         watering.date_and_time)
                if predicted >= zone.rain_threshold:
                    n = RainSkipNotification(None, now, round(predicted, 2), zone.id, reading.id, watering.id)
                    n.id = self.data.add_notification(n)
                    created.append(n)
        return created

    # -- UC-02 messages 2a to 4c -----------------------------------------
    def verify_skip(self, notification_id: int) -> SkipCheck:
        """2a: DashboardView asks for the skip to be verified."""
        n = self._active(notification_id)
        zone = self.data.get_zone(n.zone_id)
        watering = self.data.get_scheduled_watering(n.scheduled_watering_id)
        forecast = self.ask_rainfall(zone)                                   # 2b
        threshold = self.ask_threshold(zone)                                 # 4a
        now = clock.now()
        forecast_rain = round(sum(p for h, p in forecast.hourly if now.replace(minute=0, second=0) <= h
                                  < watering.date_and_time), 2)
        met = self.check_threshold(forecast_rain, threshold)                 # 4b
        if not met:
            # UC-02 A1: "Confirmed data no longer meets threshold to skip watering.
            # Rain skip notification cancels, and ends use case."
            self.data.set_notification_status(n.id, NotificationStatus.CANCELLED)
            n.status = NotificationStatus.CANCELLED
        return SkipCheck(n, zone, watering, forecast.current_precipitation, forecast_rain, met)   # 4c

    def ask_rainfall(self, zone: Zone):
        """2b: ask the Weather API for current rainfall at the zone location."""
        return self.weather.confirm_rainfall()

    @staticmethod
    def ask_threshold(zone: Zone) -> float:
        """4a: ask the zone for its rain threshold."""
        return zone.rain_threshold

    @staticmethod
    def check_threshold(rainfall: float, threshold: float) -> bool:
        """4b: check rainfall still meets the threshold."""
        return rainfall >= threshold

    # -- UC-02 messages 6a to 8c -----------------------------------------
    def confirm_skip(self, notification_id: int, approver_id: int) -> SkipOutcome:
        """6a: DashboardView passes the confirmation and the approver."""
        n = self._active(notification_id)
        watering = self.data.get_scheduled_watering(n.scheduled_watering_id)
        if clock.now() >= watering.date_and_time:
            return SkipOutcome(False, "The watering time has already passed, so it can no longer be skipped.")
        try:
            acknowledged = self.tell_controller_skip(n.zone_id, watering)    # 6b
        except ControllerUnreachable:
            acknowledged = False
        if not acknowledged:
            # P2 Q5 keeps P1 UC-02 5a: after one retry, alert and record the watering as not skipped.
            return SkipOutcome(False, "Skip not confirmed by the controller. Disable this watering manually.")
        decision = self.record_decision(n, approver_id)                       # 8a
        self.mark_watering_skipped(watering)                                  # 8b
        self.mark_notification_confirmed(n)                                   # 8c
        return SkipOutcome(True, "Skip confirmed by the controller.", decision)

    def tell_controller_skip(self, zone_id: int, watering: ScheduledWatering) -> bool:
        """6b: tell the Irrigation Controller to skip the watering."""
        return self.controller.skip_watering(zone_id, watering.date_and_time)

    def record_decision(self, n: RainSkipNotification, approver_id: int) -> SkipDecision:
        """8a: record the skip with approver and time."""
        d = SkipDecision(None, clock.now(), approver_id, n.id)
        d.id = self.data.add_skip_decision(d)
        return d

    def mark_watering_skipped(self, watering: ScheduledWatering) -> None:
        """8b: mark the watering skipped."""
        self.data.set_scheduled_watering_state(watering.id, ScheduledWateringState.SKIPPED)

    def mark_notification_confirmed(self, n: RainSkipNotification) -> None:
        """8c: mark the notification confirmed."""
        self.data.set_notification_status(n.id, NotificationStatus.CONFIRMED)

    # -- UC-02 A2 (reject) -------------------------------------------------
    def reject_skip(self, notification_id: int) -> None:
        """UC-02 A2: "Admin does not confirm rain skip before schedule or rejects.
        Scheduled watering is not skipped, rain skip notification marked as missed."""
        n = self._active(notification_id)
        self.data.set_notification_status(n.id, NotificationStatus.MISSED)

    # ---------------------------------------------------------------------
    def _active(self, notification_id: int) -> RainSkipNotification:
        n = self.data.get_notification(notification_id)
        if n is None:
            raise LookupError("No such notification.")
        if n.status != NotificationStatus.ACTIVE:
            raise ValueError(f"This notification is already {n.status}.")
        return n
