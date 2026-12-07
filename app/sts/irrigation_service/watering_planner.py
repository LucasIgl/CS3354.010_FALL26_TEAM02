"""Turns WateringSchedules into ScheduledWaterings and runs them on time.

FR-02  "The system shall activate the sprinklers based on the set watering
       schedule". P2 10.2 done-when: "a ScheduledWatering is sent to the
       simulator at its planned time".
UC-02 A2 (P2 4.2) "Admin does not confirm rain skip before schedule ...
       Scheduled watering is not skipped, rain skip notification marked as
       missed."
P2 3.4 UC-01 step 6 shows "next week's watering schedule", so waterings are
planned 7 days ahead.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sts import clock
from sts.irrigation_database.data_access import DataAccess
from sts.irrigation_service.controller_interface import ControllerInterface, ControllerUnreachable
from sts.irrigation_service.domain import NotificationStatus, ScheduledWatering, ScheduledWateringState

log = logging.getLogger(__name__)

PLAN_AHEAD = timedelta(days=7)
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class WateringPlanner:
    def __init__(self, data: DataAccess, controller: ControllerInterface):
        self.data = data
        self.controller = controller

    def plan(self, start: datetime | None = None) -> None:
        """Create planned ScheduledWaterings for every active zone for the next 7 days."""
        start = start or clock.now()
        for zone in self.data.list_zones(only_active=True):
            for schedule in self.data.schedules_for_zone(zone.id):
                day = start.replace(hour=0, minute=0, second=0)
                while day < start + PLAN_AHEAD:
                    if DAY_NAMES[day.weekday()] in schedule.days:
                        at = datetime.combine(day.date(), schedule.start_time)
                        if start <= at < start + PLAN_AHEAD:
                            self.data.ensure_scheduled_watering(schedule.id, at)
                    day += timedelta(days=1)

    def run_due(self) -> list[ScheduledWatering]:
        """Send every planned watering whose time has come to the controller (FR-02)."""
        now = clock.now()
        sent = []
        for watering in self.data.planned_waterings_due(now):
            schedule = self.data.get_schedule(watering.schedule_id)
            if schedule is None:
                continue
            # UC-02 A2: an Active notification for this watering was not acted on in time.
            notification = self.data.notification_for_watering(watering.id)
            if notification and notification.status == NotificationStatus.ACTIVE:
                self.data.set_notification_status(notification.id, NotificationStatus.MISSED)
            # A watering whose whole run time has already passed (for example while
            # the system was stopped) is not started late; it stays "planned".
            if now >= watering.date_and_time + timedelta(minutes=schedule.duration):
                continue
            try:
                if self.controller.start_watering(schedule.zone_id, watering.date_and_time, schedule.duration):
                    self.data.set_scheduled_watering_state(watering.id, ScheduledWateringState.DONE)
                    sent.append(watering)
            except ControllerUnreachable as e:
                log.warning("watering %s not sent, controller unreachable: %s", watering.id, e)
        return sent
