# Sprinkler Tracking System (STS) — P3 application

CS 3354 · Team 02 · Section 010. Layered web application from the P2
architecture (P2 §6, ADR-01). Python 3.10 or newer, Flask, SQLite, pytest.

## Layout: one package per P2 §6.3 component

| Folder | P2 component | Holds |
|---|---|---|
| `sts/web_dashboard/` | Web Dashboard (UI) | DashboardView and ConfigView (`views.py`), pages, stylesheet |
| `sts/authentication/` | Authentication | Auth API (`auth_api.py`), StaffMember, sign-in page |
| `sts/irrigation_service/` | Irrigation Service | Dashboard API, SkipCoordinator, ConfigCoordinator, Weather Data API client, Controller Interface, domain classes (P2 §5.1) |
| `sts/irrigation_database/` | Irrigation Database | Data Access (`data_access.py`) and `schema.sql` |
| `simulator/` | *Outside STS* | Simulated Irrigation Controller and Weather API (test harness, P2 R1) |
| `tests/` | — | pytest tests |

## Build and run from a clean clone

Prerequisites: Python 3.10+ and Git.

**Windows, one step:** double-click `run_windows.bat` (or run `run_windows.bat real`
for the live Open-Meteo weather). It creates `.venv`, installs the requirements,
asks for an Administrator and a Maintenance account on the first run, adds the
demo zones, starts the simulator in its own window, and opens the dashboard.

The manual steps below do the same thing. Commands are for macOS/Linux;
Windows differences are in brackets.

```bash
git clone https://github.com/LucasIgl/CS3354.010_FALL26_TEAM02.git
cd CS3354.010_FALL26_TEAM02/app
python3 -m venv .venv                      # [Windows: py -m venv .venv]
source .venv/bin/activate                  # [Windows: .venv\Scripts\activate]
pip install -r requirements.txt
```

**Terminal 1: the simulated external systems** (controller and weather):

```bash
python -m simulator                        # http://127.0.0.1:5001 (control page)
```

**Terminal 2: STS.** For a demo, point the weather client at the simulator so
rainfall can be set by hand. Leave `STS_WEATHER_API_URL` unset to use the real
Open-Meteo API (no key needed).

```bash
export STS_WEATHER_API_URL=http://127.0.0.1:5001     # [Windows: set STS_WEATHER_API_URL=http://127.0.0.1:5001]
flask --app sts create-staff               # prompts for name, username, role, password
flask --app sts seed-demo                  # 4 demo zones and their schedules
python -m sts                              # http://127.0.0.1:5000
```

Create one Administrator and one Maintenance account to see both roles. No
account or password is stored in the repository.

**Run the tests:**

```bash
python -m pytest
```

Run this from the `app/` folder with the virtual environment active. Expected
result: **44 passed**. Add `-v` to list each test by name.

| File | Tests | Covers |
|---|---|---|
| `tests/test_authentication.py` | T1–T9 | FR-06, QR-04, CON-02, ADR-03 (sign-in, 30-minute idle expiry, roles) |
| `tests/test_irrigation_service.py` | T10–T33 | FR-01, FR-03, UC-02, UC-04, ADR-02 (hourly weather retrieval, rain-skip rule, skip approval, zone configuration) |

The controller and weather API are replaced by fakes (`tests/conftest.py`)
and time by a fake clock, so the tests need no network and no simulator.
Each test's docstring names the requirement, use-case step or team decision
its expected result comes from (P3 §4.3).

**Coverage (optional):**

```bash
pip install pytest-cov
python -m pytest --cov=sts --cov-branch
```

**Windows PowerShell:** if `.venv\Scripts\activate` fails with "running
scripts is disabled", run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
once, or use Command Prompt instead.

## Configuration not in the repository

Everything has a default. Any setting can be overridden with an environment
variable prefixed `STS_`:

| Variable | Default | Source |
|---|---|---|
| `STS_DATABASE` | `instance/sts.sqlite3` | created on first run |
| `STS_WEATHER_API_URL` | `https://api.open-meteo.com` | spike S-01 |
| `STS_CONTROLLER_URL` | `http://127.0.0.1:5001` | simulator |
| `STS_SESSION_IDLE_MINUTES` | `30` | QR-04 |
| `STS_CONTROLLER_STATUS_TIMEOUT` | `10` (s) | P1 UC-01 5a, kept by P2 Q5 |
| `STS_CONTROLLER_SKIP_TIMEOUT` / `_RETRIES` | `60` (s) / `1` | P1 UC-02 5a, kept by P2 Q5 |
| `STS_CONTROLLER_CONFIGURATION_TIMEOUT` | `60` (s) | agreed for P3 (not in P1/P2) |

The session signing key is generated into `instance/secret_key` on first
run. `instance/` is ignored by Git.

## Driving the alternate flows in a demo

Open the simulator control page (http://127.0.0.1:5001) and choose how each
external system answers:

| To show | Set on the simulator |
|---|---|
| FR-03 notification, UC-02 main flow | Rain per hour above a zone's threshold, then **Refresh weather** on the dashboard (or `flask --app sts retrieve-weather`) |
| UC-02 A1 (threshold no longer met) | Set rain back to 0 before opening the notification |
| UC-02 5a (no acknowledgement) | Skip: `no_answer` or `decline` |
| UC-04 A2 (controller does not confirm) | Configuration: `decline` or `no_answer` |
| UC-01 A1 (controller unreachable) | Zone status: `no_answer` |
| UC-01 A2 (stale weather) | Weather: `error`, and wait 2 hours, or use an old database |
