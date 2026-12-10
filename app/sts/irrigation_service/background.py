"""Background work of the Irrigation Service, checked once a minute.

  * Weather retrieval once an hour (FR-01, ADR-02), followed by
    notification generation from the new reading (FR-03).
  * Planning the next 7 days of waterings and sending due ones to the
    controller (FR-02), which also marks unanswered notifications missed
    (UC-02 A2).
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

from sts import clock

log = logging.getLogger(__name__)

RETRIEVE_EVERY = timedelta(hours=1)   # FR-01 "at least once hourly"


class BackgroundJobs:
    def __init__(self, data, weather, planner, skip):
        self.data = data
        self.weather = weather
        self.planner = planner
        self.skip = skip

    def tick(self) -> None:
        try:
            self.planner.plan()
            last = self.data.retrieval_log(limit=1)
            if not last or clock.now() - datetime.fromisoformat(last[0]["attempted_at"]) >= RETRIEVE_EVERY:
                reading = self.weather.retrieve()
                if reading is not None:
                    self.skip.generate_notifications(reading)
            self.planner.run_due()
        except Exception:   # one bad tick must not stop the loop
            log.exception("background tick failed")

    def start(self, interval_seconds: int = 60) -> threading.Thread:
        def loop():
            while True:
                self.tick()
                threading.Event().wait(interval_seconds)
        t = threading.Thread(target=loop, name="sts-background", daemon=True)
        t.start()
        return t
