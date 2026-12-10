"""Weather Data API client in the Irrigation Service (P2 6.3).

FR-01  retrieve weather data for the UT Dallas campus at least once hourly.
CON-01 all weather and rainfall data comes from an external weather API.
ADR-02 poll hourly and store the latest reading, plus a live lookup when an
       administrator opens a rain-skip notification (UC-02 message 2b).

The API is Open-Meteo, the one spike S-01 called (P2 section 8,
spikes/S-01/weather_api_test.py), at the same campus coordinates. It needs no
API key, which meets the P2 10.2 rule "no API key in the repository". In
demos and tests the base URL points at the simulator instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import requests

# Campus coordinates and time zone from spike S-01.
CAMPUS_LATITUDE = 32.985
CAMPUS_LONGITUDE = -96.750
TIMEZONE = "America/Chicago"


class WeatherUnavailable(Exception):
    pass


@dataclass
class Forecast:
    """What one call to the weather API returned."""
    current_precipitation: float
    hourly: list[tuple[datetime, float]]   # (hour, precipitation) pairs


class WeatherClient:
    def __init__(self, base_url: str, timeout: float = 15):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout   # S-01 used a 15 second timeout

    def fetch(self, latitude: float = CAMPUS_LATITUDE, longitude: float = CAMPUS_LONGITUDE) -> Forecast:
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": "precipitation",
            "hourly": "precipitation",
            "forecast_days": 2,
            "timezone": TIMEZONE,
        }
        try:
            r = requests.get(f"{self.base_url}/v1/forecast", params=params, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
            hourly = list(zip(
                (datetime.fromisoformat(t) for t in data["hourly"]["time"]),
                (float(p or 0.0) for p in data["hourly"]["precipitation"]),
            ))
            return Forecast(float(data["current"]["precipitation"] or 0.0), hourly)
        except (requests.RequestException, KeyError, TypeError, ValueError) as e:
            raise WeatherUnavailable(str(e)) from e
