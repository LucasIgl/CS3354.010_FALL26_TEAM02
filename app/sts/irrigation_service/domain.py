"""Domain classes owned by the Irrigation Service.

Source: P2 section 5.1 (domain model) for the classes, attributes, state
values and associations; P2 section 6.5 for which component owns each class
(Zone, WateringSchedule, ScheduledWatering, WeatherReading,
RainSkipNotification, SkipDecision, ProblemReport and ConfigurationChange
belong to the Irrigation Service; StaffMember belongs to Authentication;
IrrigationController is an external system).

Every class carries an ``id`` so the Irrigation Database can store it. The
``*_id`` fields are the associations from 5.1, stored as references.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Optional


# --- State values (P2 5.1) -------------------------------------------------

class ScheduledWateringState:
    """ScheduledWatering.State, P2 5.1: planned / skipped / done."""
    PLANNED = "planned"
    SKIPPED = "skipped"
    DONE = "done"
    ALL = (PLANNED, SKIPPED, DONE)


class NotificationStatus:
    """RainSkipNotification.Status, P2 5.1: Active / Confirmed / Cancelled / Missed."""
    ACTIVE = "Active"
    CONFIRMED = "Confirmed"
    CANCELLED = "Cancelled"
    MISSED = "Missed"
    ALL = (ACTIVE, CONFIRMED, CANCELLED, MISSED)


class ZoneStatus:
    """Zone.Status. P2 3.4 UC-01 and FR-04 speak of "active" zones and of
    "deactivating" zones, so Status records whether the zone is in use."""
    ACTIVE = "active"
    INACTIVE = "inactive"
    ALL = (ACTIVE, INACTIVE)


class WateringState:
    """Zone.Watering State as reported by the Irrigation Controller.
    Values from P2 3.4 UC-01 step 6: idle, watering, or offline."""
    IDLE = "idle"
    WATERING = "watering"
    OFFLINE = "offline"
    ALL = (IDLE, WATERING, OFFLINE)


# --- Domain classes (P2 5.1) -----------------------------------------------

@dataclass
class IrrigationController:
    """External system (P2 6.5). Kept here only as the 5.1 record of the
    controller that a Zone is "Controlled by"."""
    id: Optional[int]
    location: str
    connection_state: str


@dataclass
class Zone:
    """An area that is watered as a unit."""
    id: Optional[int]
    name: str
    location: str
    status: str                      # ZoneStatus
    watering_state: str              # WateringState, last value from the controller
    flow_rate: float
    rain_threshold: float
    controller_id: int               # Controlled by 1 IrrigationController
    # Time the watering state was last received from the controller
    # (P2 3.4 UC-01 5a: "last known status with timestamp").
    watering_state_at: Optional[datetime] = None


@dataclass
class WateringSchedule:
    """The recurring plan for when a zone is watered."""
    id: Optional[int]
    zone_id: int                     # Belongs to 1 Zone
    days: list[str]                  # e.g. ["Mon", "Wed", "Fri"]
    start_time: time
    duration: int                    # minutes


@dataclass
class ScheduledWatering:
    """One planned watering on a specific date."""
    id: Optional[int]
    schedule_id: int                 # From 1 WateringSchedule
    date_and_time: datetime
    state: str = ScheduledWateringState.PLANNED


@dataclass
class WeatherReading:
    """Rainfall data retrieved from the weather service."""
    id: Optional[int]
    retrieved_at: datetime
    rainfall_amount: float
    forecast_period: str


@dataclass
class RainSkipNotification:
    """A recommendation to skip a watering because of rain."""
    id: Optional[int]
    created_at: datetime
    predicted_rainfall: float
    zone_id: int                     # For 1 Zone
    weather_reading_id: int          # From 1 WeatherReading
    scheduled_watering_id: int       # Proposes skipping 1 ScheduledWatering
    status: str = NotificationStatus.ACTIVE


@dataclass
class SkipDecision:
    """The record that a staff member approved a skip."""
    id: Optional[int]
    approved_at: datetime
    approver_id: int                 # Made by 1 StaffMember
    notification_id: int            # Resolves 1 RainSkipNotification


@dataclass
class ProblemReport:
    """A fault reported for a zone."""
    id: Optional[int]
    description: str
    reported_at: datetime
    status: str
    zone_id: int                     # About 1 Zone
    filed_by_id: int                 # Filed by 1 StaffMember


@dataclass
class ConfigurationChange:
    """A record of one change to a zone's settings."""
    id: Optional[int]
    changed_at: datetime
    old_value: str
    new_value: str
    zone_id: int                     # To 1 Zone
    made_by_id: int                  # Made by 1 StaffMember
