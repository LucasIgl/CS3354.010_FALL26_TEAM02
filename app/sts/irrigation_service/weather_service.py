"""Hourly weather retrieval and the stored latest reading (P2 ADR-02).

FR-01  retrieve weather for the campus at least once hourly; every attempt
       is written to the retrieval log (FR-01 acceptance criterion).
UC-01 A2 (P2 4.2) a last retrieval older than 2 hours is shown as stale.
R9     notifications are raised only from readings less than 2 hours old.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from sts import clock
from sts.irrigation_database.data_access import DataAccess
from sts.irrigation_service.domain import WeatherReading
from sts.irrigation_service.weather_client import Forecast, WeatherClient, WeatherUnavailable

STALE_AFTER = timedelta(hours=2)   # P2 4.2 UC-01 A2, 10.2, R9


class WeatherService:
    def __init__(self, data: DataAccess, client: WeatherClient):
        self.data = data
        self.client = client

    def retrieve(self) -> Optional[WeatherReading]:
        """One scheduled retrieval. Stores the reading and its hourly forecast."""
        attempted = clock.now()
        try:
            forecast = self.client.fetch()
        except WeatherUnavailable as e:
            self.data.log_retrieval(attempted, False, f"weather API unavailable: {e}")
            return None
        hours = [(h, p) for h, p in forecast.hourly if h >= attempted.replace(minute=0, second=0)]
        if not hours:
            self.data.log_retrieval(attempted, False, "weather API returned no forecast hours")
            return None
        period = f"{hours[0][0]:%Y-%m-%d %H:%M} to {hours[-1][0] + timedelta(hours=1):%Y-%m-%d %H:%M}"
        reading = WeatherReading(None, attempted, round(sum(p for _, p in hours), 2), period)
        reading.id = self.data.add_weather_reading(reading)
        self.data.add_forecast_hours(reading.id, hours)
        self.data.log_retrieval(attempted, True, f"{reading.rainfall_amount} mm forecast for {period}", reading.id)
        return reading

    def latest(self) -> Optional[WeatherReading]:
        return self.data.latest_weather_reading()

    @staticmethod
    def is_stale(reading: Optional[WeatherReading]) -> bool:
        return reading is None or clock.now() - reading.retrieved_at > STALE_AFTER

    def confirm_rainfall(self) -> Forecast:
        """UC-02 message 2b: live lookup of rainfall when the administrator
        opens a notification (ADR-02 option 2). Raises WeatherUnavailable."""
        return self.client.fetch()
