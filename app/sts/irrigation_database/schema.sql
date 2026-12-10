-- Irrigation Database schema.
-- Source: P2 5.1 domain model. One table per class, one column per attribute,
-- one foreign key per association. Two additions are marked "ADDED" with the
-- requirement that needs them.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS irrigation_controller (
    id               INTEGER PRIMARY KEY,
    location         TEXT NOT NULL,
    connection_state TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS staff_member (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('Maintenance', 'Administrator')),
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS zone (
    id                INTEGER PRIMARY KEY,
    name              TEXT NOT NULL,
    location          TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('active', 'inactive')),
    watering_state    TEXT NOT NULL CHECK (watering_state IN ('idle', 'watering', 'offline')),
    -- ADDED (UC-01 3.4 step 5a): time the watering state was last received
    -- from the controller, shown with "controller unreachable".
    watering_state_at TEXT,
    flow_rate         REAL NOT NULL,
    rain_threshold    REAL NOT NULL,
    controller_id     INTEGER NOT NULL REFERENCES irrigation_controller(id)
);

CREATE TABLE IF NOT EXISTS watering_schedule (
    id         INTEGER PRIMARY KEY,
    zone_id    INTEGER NOT NULL REFERENCES zone(id),
    days       TEXT NOT NULL,          -- comma-separated, e.g. 'Mon,Wed,Fri'
    start_time TEXT NOT NULL,          -- 'HH:MM'
    duration   INTEGER NOT NULL        -- minutes
);

CREATE TABLE IF NOT EXISTS scheduled_watering (
    id            INTEGER PRIMARY KEY,
    schedule_id   INTEGER NOT NULL REFERENCES watering_schedule(id),
    date_and_time TEXT NOT NULL,
    state         TEXT NOT NULL CHECK (state IN ('planned', 'skipped', 'done')),
    UNIQUE (schedule_id, date_and_time)
);

CREATE TABLE IF NOT EXISTS weather_reading (
    id              INTEGER PRIMARY KEY,
    retrieved_at    TEXT NOT NULL,
    rainfall_amount REAL NOT NULL,
    forecast_period TEXT NOT NULL
);

-- ADDED (FR-03, as agreed for P3: the forecast rainfall compared with a
-- zone's threshold is summed from the reading time until the watering time,
-- so the reading keeps its hourly forecast).
CREATE TABLE IF NOT EXISTS weather_forecast_hour (
    weather_reading_id INTEGER NOT NULL REFERENCES weather_reading(id),
    hour               TEXT NOT NULL,
    precipitation      REAL NOT NULL,
    PRIMARY KEY (weather_reading_id, hour)
);

-- ADDED (FR-01 acceptance criterion: "checking the retrieval log"). One row
-- per attempt, successful or not; a successful attempt also has a reading.
CREATE TABLE IF NOT EXISTS weather_retrieval_log (
    id                 INTEGER PRIMARY KEY,
    attempted_at       TEXT NOT NULL,
    succeeded          INTEGER NOT NULL,
    message            TEXT NOT NULL,
    weather_reading_id INTEGER REFERENCES weather_reading(id)
);

CREATE TABLE IF NOT EXISTS rain_skip_notification (
    id                    INTEGER PRIMARY KEY,
    created_at            TEXT NOT NULL,
    predicted_rainfall    REAL NOT NULL,
    status                TEXT NOT NULL CHECK (status IN ('Active', 'Confirmed', 'Cancelled', 'Missed')),
    zone_id               INTEGER NOT NULL REFERENCES zone(id),
    weather_reading_id    INTEGER NOT NULL REFERENCES weather_reading(id),
    scheduled_watering_id INTEGER NOT NULL REFERENCES scheduled_watering(id)
);

CREATE TABLE IF NOT EXISTS skip_decision (
    id              INTEGER PRIMARY KEY,
    approved_at     TEXT NOT NULL,
    approver_id     INTEGER NOT NULL REFERENCES staff_member(id),
    notification_id INTEGER NOT NULL UNIQUE REFERENCES rain_skip_notification(id)
);

CREATE TABLE IF NOT EXISTS problem_report (
    id          INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    reported_at TEXT NOT NULL,
    status      TEXT NOT NULL,
    zone_id     INTEGER NOT NULL REFERENCES zone(id),
    filed_by_id INTEGER NOT NULL REFERENCES staff_member(id)
);

CREATE TABLE IF NOT EXISTS configuration_change (
    id         INTEGER PRIMARY KEY,
    changed_at TEXT NOT NULL,
    old_value  TEXT NOT NULL,
    new_value  TEXT NOT NULL,
    zone_id    INTEGER NOT NULL REFERENCES zone(id),
    made_by_id INTEGER NOT NULL REFERENCES staff_member(id)
);
