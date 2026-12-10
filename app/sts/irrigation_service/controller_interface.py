"""Controller Interface adapter in the Irrigation Service (P2 6.3, 6.4).

P2 10.3 R8: "confines all controller communication to the Controller
Interface inside the Irrigation Service, so that only that adapter changes
when the real interface is known; UC-01 A1, UC-02 A2 and UC-04 A2 are
implemented as responses of the adapter, not of the Web Dashboard."

The real controller's protocol is unknown (P2 section 11 Q3), so this adapter
talks HTTP/JSON to the simulated controller (simulator/app.py).

Timeouts: P2 section 11 Q5 keeps the P1 values as the working assumption -
10 seconds for a status reply (P1 UC-01 5a) and 60 seconds with one retry
for a skip acknowledgement (P1 UC-02 5a). Both can be overridden in config.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import requests


class ControllerUnreachable(Exception):
    """The controller did not answer in time (UC-01 A1, UC-02 5a, UC-04 A2)."""


@dataclass
class ZoneStatusReport:
    watering_state: str
    reported_at: datetime


class ControllerInterface:
    def __init__(self, base_url: str, status_timeout: float, skip_timeout: float, skip_retries: int,
                 configuration_timeout: float):
        self.base_url = base_url.rstrip("/")
        self.status_timeout = status_timeout
        self.skip_timeout = skip_timeout
        self.skip_retries = skip_retries
        self.configuration_timeout = configuration_timeout

    def _post(self, path: str, body: dict, timeout: float) -> dict:
        try:
            r = requests.post(f"{self.base_url}{path}", json=body, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            raise ControllerUnreachable(str(e)) from e

    def get_zone_status(self, zone_id: int) -> ZoneStatusReport:
        """UC-01 steps (4)-(5): ask the controller for one zone's status."""
        try:
            r = requests.get(f"{self.base_url}/controller/zones/{zone_id}/status", timeout=self.status_timeout)
            r.raise_for_status()
            body = r.json()
        except requests.RequestException as e:
            raise ControllerUnreachable(str(e)) from e
        return ZoneStatusReport(body["watering_state"], datetime.fromisoformat(body["reported_at"]))

    def send_configuration(self, zone_id: int, settings: dict) -> bool:
        """UC-04 message 4c: send the updated settings. True if the controller confirmed."""
        return bool(self._post(f"/controller/zones/{zone_id}/configuration", settings,
                               self.configuration_timeout).get("confirmed"))

    def skip_watering(self, zone_id: int, at: datetime) -> bool:
        """UC-02 message 6b: tell the controller to skip one watering.
        Retries once on no answer (P1 UC-02 5a via P2 Q5). True if acknowledged."""
        last_error = None
        for _ in range(1 + self.skip_retries):
            try:
                return bool(self._post(f"/controller/zones/{zone_id}/skip",
                                       {"date_and_time": at.isoformat(timespec="seconds")},
                                       self.skip_timeout).get("acknowledged"))
            except ControllerUnreachable as e:
                last_error = e
        raise last_error

    def start_watering(self, zone_id: int, at: datetime, duration_minutes: int) -> bool:
        """FR-02: send a planned watering to the controller at its time."""
        return bool(self._post(f"/controller/zones/{zone_id}/water",
                               {"date_and_time": at.isoformat(timespec="seconds"),
                                "duration": duration_minutes},
                               self.status_timeout).get("started"))
