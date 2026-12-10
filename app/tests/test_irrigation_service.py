"""Irrigation Service: FR-01, FR-03, UC-02, and UC-04 (P3 section 4.3, tests T10-T33).

Every expected result names its source in the test docstring: a requirement 
(P2 3.x), a use-case step or alternate flow (P2 4.2 /5.2), a risk or open 
question resolved in P2 (R9, Q5, Q6), or a team decision recorded in 
app/CLAUDE.md and P3 section 3.3. No expected value was taken from running 
the code.

Time is fixed by the ''fake_clock'' fixture: Monday 7 Dec 2026, 09:00 campus 
time. The test zone waters on Tuesdays at 06:00, so the next watering is 
Tuesday 8 Dec 2026 06:00, 21 hours ahead."""

import pytest
import requests

from datetime import datetime, time

from sts.irrigation_service import controller_interface as ci_module
from sts.irrigation_service.config_coordinator import ZoneSettings
from sts.irrigation_service.controller_interface import ControllerInterface, ControllerUnreachable
from sts.irrigation_service.domain import (
    IrrigationController,
    NotificationStatus,
    ScheduledWateringState,
    WateringSchedule,
    WateringState,
    Zone,
    ZoneStatus
)



# GLOBAL VARIABLES

THRESHOLD = 5.0                                 # mm (units: Team Decision, CLAUDE.md)
WATERING = datetime(2026, 12, 8, 6, 0)          # Tuesday 06:00
RAIN_HOUR = datetime(2026, 12, 7, 15, 0)        # an hour between now and the watering
ADMIN_ID = 1                                    # first account made by conftest



# HELPERS

@pytest.fixture
def zone(app, fake_clock, fakes):
    """One active test zone with a Tuesday 06:00, 30-minute schedule, planned 7 days ahead."""
    data = app.data_access
    controller_id = data.add_controller(IrrigationController(None, "Test Controller", "unknown"))
    zone_id = data.add_zone(Zone(None, "Test Zone", "Test Location", ZoneStatus.ACTIVE, WateringState.IDLE, 
                                 10.0, THRESHOLD, controller_id))
    schedule_id = data.add_schedule(WateringSchedule(None, zone_id, ["Tue"], time(6, 0), 30))
    app.background.planner.plan()
    return zone_id, schedule_id


def retrieve_and_generate(app):
    """One hourly retrieval followed by notification generation, as BackgroundJobs.tick does."""
    reading = app.background.weather.retrieve()
    assert reading is not None
    return reading, app.dashboard_api.skip.generate_notifications(reading)


def the_watering(app, zone_id):
    [w] = app.data_access.waterings_for_zone(zone_id, WATERING, WATERING.replace(hour=7))
    return w


def raise_notification(app, fakes, zone_id):
    _, weather = fakes
    weather.rain_by_hour = {RAIN_HOUR: 10.0}
    _, created = retrieve_and_generate(app)
    assert len(created) == 1
    return created[0]



# FR-03: When a rain-skip notification is raised

def test_t10_rain_exactly_at_threshold_raises_notification(app, fakes, zone):
    """T10. FR-03 Rule (Team Decision): forecast rain >= threshold means met, so 5.0 mm on a 5.0 mm zone raises one."""
    _, weather = fakes
    weather.rain_by_hour = {RAIN_HOUR: THRESHOLD}
    _, created = retrieve_and_generate(app)
    assert len(created) == 1
    assert created[0].zone_id == zone[0]
    assert created[0].status == NotificationStatus.ACTIVE           # P2 5.1 initial state


def test_t11_rain_just_below_threshold_raises_nothing(app, fakes, zone):
    """T11. FR-03: 4.9 mm on a 5.0 mm threshold is not adequate precipitation."""
    _, weather = fakes
    weather.rain_by_hour = {RAIN_HOUR: 4.9}
    _, created = retrieve_and_generate(app)
    assert created == []


def test_t12_rain_is_summed_across_hours(app, fakes, zone):
    """T12. FR-03 Rule (Team Decision): forecast precipitation is summed from now until the watering time. 
    2.0 + 2.0 +1.0 = 5.0 mm meets a 5.0 mm threshold although no single hour does"""
    _, weather = fakes
    weather.rain_by_hour = {datetime(2026, 12, 7, 12): 2.0, datetime(2026, 12, 7, 18): 2.0,
                            datetime(2026, 12, 8, 2): 1.0}
    _, created = retrieve_and_generate(app)
    assert len(created) == 1
    assert created[0].predicted_rainfall == pytest.approx(5.0)


def test_t13_rain_after_the_watering_does_not_count(app, fakes, zone):
    """T13. FR-03 rule (team decision): only rain *until* the watering time counts. 10 mm at 06:00, the
    watering hour itself, falls outside [now, watering) and must not raise a notification."""
    _, weather = fakes
    weather.rain_by_hour = {WATERING: 10.0, datetime(2026, 12, 8, 9): 10.0}
    _, created = retrieve_and_generate(app)
    assert created == []
 
 
def test_t14_one_notification_per_watering(app, fakes, zone):
    """T14. P2 Q6: a notification is raised at the *first* hourly reading that meets the threshold;
    the next hourly reading must not raise a second one for the same watering."""
    _, weather = fakes
    weather.rain_by_hour = {RAIN_HOUR: 10.0}
    _, first = retrieve_and_generate(app)
    _, second = retrieve_and_generate(app)
    assert len(first) == 1 and second == []

 
def test_t15_reading_older_than_two_hours_raises_nothing(app, fakes, zone, fake_clock):
    """T15. P2 R9 / UC-01 A2: a reading older than 2 hours is stale; no notification from it (2 h 01 min)."""
    _, weather = fakes
    weather.rain_by_hour = {RAIN_HOUR: 10.0}
    reading = app.background.weather.retrieve()
    fake_clock.advance(hours=2, minutes=1)
    assert app.dashboard_api.skip.generate_notifications(reading) == []

 
def test_t16_reading_under_two_hours_old_still_raises(app, fakes, zone, fake_clock):
    """T16. P2 R9: the other side of the boundary. A 1 h 59 min old reading is not stale."""
    _, weather = fakes
    weather.rain_by_hour = {RAIN_HOUR: 10.0}
    reading = app.background.weather.retrieve()
    fake_clock.advance(hours=1, minutes=59)
    assert len(app.dashboard_api.skip.generate_notifications(reading)) == 1

 
def test_t17_raised_exactly_one_hour_before_watering(app, fakes, zone, fake_clock):
    """T17. P2 Q6: raised no later than one hour before the watering, so 05:00 for a 06:00 watering is allowed."""
    _, weather = fakes
    fake_clock.current = datetime(2026, 12, 8, 5, 0)
    weather.rain_by_hour = {datetime(2026, 12, 8, 5): 10.0}
    _, created = retrieve_and_generate(app)
    assert len(created) == 1

 
def test_t18_not_raised_less_than_one_hour_before_watering(app, fakes, zone, fake_clock):
    """T18. P2 Q6: 59 minutes before the watering is too late to raise a notification."""
    _, weather = fakes
    fake_clock.current = datetime(2026, 12, 8, 5, 1)
    weather.rain_by_hour = {datetime(2026, 12, 8, 5): 10.0}
    _, created = retrieve_and_generate(app)
    assert created == []



# UC-02: acting on a rain-skip notification

def test_t19_confirmed_skip_is_recorded(app, fakes, zone):
    """T19. UC-02 main flow, P2 5.2.1 rows 8a-8c: after the controller acknowledges, a SkipDecision is
    recorded with the approver, the watering is marked skipped and the notification confirmed."""
    controller, _ = fakes
    n = raise_notification(app, fakes, zone[0])
    outcome = app.dashboard_api.skip.confirm_skip(n.id, ADMIN_ID)
    data = app.data_access
    assert outcome.confirmed
    assert ("skip", zone[0], WATERING) in controller.calls                          # row 6b
    assert data.skip_decision_for(n.id).approver_id == ADMIN_ID                     # row 8a
    assert data.get_scheduled_watering(n.scheduled_watering_id).state == ScheduledWateringState.SKIPPED  # 8b
    assert data.get_notification(n.id).status == NotificationStatus.CONFIRMED       # row 8c

 
@pytest.mark.parametrize("mode", ["decline", "no_answer"])
def test_t20_controller_does_not_acknowledge_skip(app, fakes, zone, mode):
    """T20. P1 UC-02 5a (kept by P2 Q5): without an acknowledgement the watering is recorded as not
    skipped and the administrator is told to disable it manually."""
    controller, _ = fakes
    controller.skip_mode = mode
    n = raise_notification(app, fakes, zone[0])
    outcome = app.dashboard_api.skip.confirm_skip(n.id, ADMIN_ID)
    data = app.data_access
    assert not outcome.confirmed
    assert "manually" in outcome.message
    assert data.get_scheduled_watering(n.scheduled_watering_id).state == ScheduledWateringState.PLANNED
    assert data.skip_decision_for(n.id) is None
    assert data.get_notification(n.id).status == NotificationStatus.ACTIVE

 
def test_t21_threshold_no_longer_met_cancels(app, fakes, zone):
    """T21. UC-02 A1: when the re-checked rainfall no longer meets the threshold, the notification is cancelled."""
    _, weather = fakes
    n = raise_notification(app, fakes, zone[0])
    weather.rain_by_hour = {}                                     # forecast dried up
    check = app.dashboard_api.skip.verify_skip(n.id)
    assert not check.threshold_met
    assert app.data_access.get_notification(n.id).status == NotificationStatus.CANCELLED

 
def test_t22_threshold_still_met_keeps_notification_active(app, fakes, zone):
    """T22. UC-02 main flow rows 2b-4c with the FR-03 rule (>= means met): the re-checked forecast is exactly
    the 5.0 mm threshold, so the notification stays Active for a decision."""
    _, weather = fakes
    n = raise_notification(app, fakes, zone[0])
    weather.rain_by_hour = {RAIN_HOUR: THRESHOLD}
    check = app.dashboard_api.skip.verify_skip(n.id)
    assert check.threshold_met
    assert app.data_access.get_notification(n.id).status == NotificationStatus.ACTIVE

 
def test_t23_rejected_skip_is_missed_and_watering_kept(app, fakes, zone):
    """T23. UC-02 A2: the administrator rejects; the watering is not skipped and the notification is Missed."""
    n = raise_notification(app, fakes, zone[0])
    app.dashboard_api.skip.reject_skip(n.id)
    data = app.data_access
    assert data.get_notification(n.id).status == NotificationStatus.MISSED
    assert data.get_scheduled_watering(n.scheduled_watering_id).state == ScheduledWateringState.PLANNED

 
def test_t24_no_decision_before_watering_time_is_missed(app, fakes, zone, fake_clock):
    """T24. UC-02 A2 and FR-02: nobody acts before 06:00, so the notification becomes Missed and the
    watering is sent to the controller as scheduled."""
    controller, _ = fakes
    n = raise_notification(app, fakes, zone[0])
    fake_clock.current = WATERING
    app.background.planner.run_due()
    assert app.data_access.get_notification(n.id).status == NotificationStatus.MISSED
    assert ("water", zone[0], WATERING) in controller.calls

 
def test_t25_skip_retries_once_with_60_second_timeout(app, monkeypatch):
    """T25. P1 UC-02 5a via P2 Q5: a skip that gets no answer is sent once more (two attempts in total),
    each waiting 60 seconds, and then reported as unreachable."""
    attempts = []
 
    def no_answer(url, json, timeout):
        attempts.append(timeout)
        raise requests.ConnectionError("no answer")
 
    monkeypatch.setattr(ci_module.requests, "post", no_answer)
    controller = app.dashboard_api.skip.controller           # the real adapter, built from app config
    assert isinstance(controller, ControllerInterface)
    with pytest.raises(ControllerUnreachable):
        controller.skip_watering(1, WATERING)
    assert attempts == [60, 60]



# UC-04: configuring a zone

def settings(schedule_id, zone_id, flow=12.0, threshold=6.0, days=("Mon", "Thu"), start=time(7, 0),
             duration=20):
    return ZoneSettings(flow, threshold, [WateringSchedule(schedule_id, zone_id, list(days), start, duration)])
 
 
@pytest.mark.parametrize("change, why", [
    ({"flow": 0.0}, "flow rate must be > 0"),
    ({"flow": -1.0}, "flow rate must be > 0"),
    ({"threshold": -0.1}, "threshold must be >= 0"),
    ({"days": ()}, "at least one day"),
    ({"duration": 0}, "duration 1 to 120"),
    ({"duration": 121}, "duration 1 to 120"),
])
def test_t26_invalid_settings_are_rejected_and_nothing_changes(app, fakes, zone, change, why):
    """T26. UC-04 A1 (validation rules: team decision, CLAUDE.md): invalid settings are not saved, the
    controller is never contacted, and the zone keeps its old values."""
    controller, _ = fakes
    zone_id, schedule_id = zone
    result = app.dashboard_api.config.save_settings(zone_id, settings(schedule_id, zone_id, **change), ADMIN_ID)
    z = app.data_access.get_zone(zone_id)
    assert not result.saved and result.errors, why
    assert not any(c[0] == "configuration" for c in controller.calls)
    assert (z.flow_rate, z.rain_threshold) == (10.0, THRESHOLD)
    assert app.data_access.configuration_changes_for_zone(zone_id) == []
 
 
@pytest.mark.parametrize("change", [
    {"flow": 0.1}, {"threshold": 0.0}, {"duration": 1}, {"duration": 120}, {"days": ("Sun",)},
])
def test_t27_boundary_values_that_are_valid_are_saved(app, fakes, zone, change):
    """T27. UC-04 A1 (team decision): the valid side of each boundary (flow 0.1, threshold 0,
    duration 1 and 120, a single day) is accepted."""
    zone_id, schedule_id = zone
    result = app.dashboard_api.config.save_settings(zone_id, settings(schedule_id, zone_id, **change), ADMIN_ID)
    assert result.saved, result.errors
 
 
def test_t28_valid_settings_are_saved_and_recorded(app, fakes, zone):
    """T28. UC-04 main flow, P2 5.2.2 rows 4c and 6a-6c: settings sent to the controller, then the zone,
    the schedule and a ConfigurationChange with the administrator are stored."""
    controller, _ = fakes
    zone_id, schedule_id = zone
    result = app.dashboard_api.config.save_settings(zone_id, settings(schedule_id, zone_id), ADMIN_ID)
    data = app.data_access
    z = data.get_zone(zone_id)
    [s] = data.schedules_for_zone(zone_id)
    [change] = data.configuration_changes_for_zone(zone_id)
    assert result.saved
    assert any(c[0] == "configuration" and c[1] == zone_id for c in controller.calls)   # row 4c
    assert (z.flow_rate, z.rain_threshold) == (12.0, 6.0)                                # row 6a
    assert (s.days, s.start_time, s.duration) == (["Mon", "Thu"], time(7, 0), 20)       # row 6b
    assert change.made_by_id == ADMIN_ID                                                 # row 6c
 
 
def test_t29_schedule_change_replans_future_waterings(app, fakes, zone):
    """T29. FR-02 with UC-04 row 6b: after moving the schedule from Tuesday 06:00 to Thursday 07:00,
    the old Tuesday watering is gone and a Thursday 07:00 watering is planned."""
    zone_id, schedule_id = zone
    app.dashboard_api.config.save_settings(zone_id, settings(schedule_id, zone_id, days=("Thu",)), ADMIN_ID)
    week = app.data_access.waterings_for_zone(zone_id, datetime(2026, 12, 7), datetime(2026, 12, 14))
    assert [w.date_and_time for w in week] == [datetime(2026, 12, 10, 7, 0)]
 
 
@pytest.mark.parametrize("mode", ["decline", "no_answer"])
def test_t30_controller_does_not_confirm_configuration(app, fakes, zone, mode):
    """T30. UC-04 A2: the controller does not confirm, so settings are not saved and the user is told."""
    controller, _ = fakes
    controller.configuration_mode = mode
    zone_id, schedule_id = zone
    result = app.dashboard_api.config.save_settings(zone_id, settings(schedule_id, zone_id), ADMIN_ID)
    z = app.data_access.get_zone(zone_id)
    assert not result.saved
    assert "controller" in result.message
    assert (z.flow_rate, z.rain_threshold) == (10.0, THRESHOLD)
    assert app.data_access.configuration_changes_for_zone(zone_id) == []
 
 
def test_t31_configuration_sent_once_with_60_second_timeout(app, monkeypatch):
    """T31. Team decision (CLAUDE.md, README config table): configuration waits 60 s with no retry."""
    attempts = []
 
    def no_answer(url, json, timeout):
        attempts.append(timeout)
        raise requests.ConnectionError("no answer")
 
    monkeypatch.setattr(ci_module.requests, "post", no_answer)
    with pytest.raises(ControllerUnreachable):
        app.dashboard_api.config.controller.send_configuration(1, {})
    assert attempts == [60]



# FR-01 / ADR-02: hourly retrieval

def test_t32_weather_retrieved_once_an_hour(app, fakes, fake_clock):
    """T32. FR-01 ("at least once hourly") and ADR-02 (poll hourly): the background tick, run every minute,
    retrieves at 09:00, not again at 09:59, and again at 10:00. Checked in the retrieval log (FR-01 acceptance)."""
    jobs = app.background
    jobs.tick()
    fake_clock.advance(minutes=59)
    jobs.tick()
    assert len(app.data_access.retrieval_log()) == 1
    fake_clock.advance(minutes=1)
    jobs.tick()
    assert len(app.data_access.retrieval_log()) == 2
 
 
def test_t33_failed_retrieval_is_logged(app, fakes, fake_clock):
    """T33. FR-01 acceptance ("checking the retrieval log") and CON-01: when the weather API is down the
    attempt is still logged, as failed, and no reading is stored."""
    _, weather = fakes
    weather.fail = True
    assert app.background.weather.retrieve() is None
    [entry] = app.data_access.retrieval_log()
    assert entry["succeeded"] == 0
    assert app.data_access.latest_weather_reading() is None