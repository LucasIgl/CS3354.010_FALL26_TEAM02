# CLAUDE.md: rules for changing the STS app

Sprinkler Tracking System (STS), CS 3354 Team 02, Fall 2026. This folder is
the P3 implementation of the design in `P2/CS3354_F2026_P2_Team02.docx`.
Read this before changing anything. AI use is allowed in this course **with
disclosure** (see "Commits and disclosure").

## The rule above all others: no assumptions
Every decision must trace to a source. Check in this order:
1. **P2** (`P2/`): the authority for the design. P2 §4.2 expanded use cases supersede the §3.4 versions (P2 change CH-03). Where P2 §4.2 text and the §5.2 sequence diagrams disagree, **follow the sequences**.
2. **P1** (`P1/`): only where P2 points back to it (for example P2 §11 Q5 keeps the P1 timeouts).
3. **Team decisions** listed below.
4. **Course slides**: for definitions and grading expectations only, never for what our system does.

If none of these answers the question, **stop and ask the team**. Don't invent a value. Every code comment that makes a design choice names its source (for example `# P2 5.2.1 row 6b`, `# P2 Q6`). Keep doing that.

## Architecture (P2 §6.2 layered style, ADR-01; components from P2 §6.3)
| Package | P2 component | May call |
|---|---|---|
| `sts/web_dashboard/` | Web Dashboard: DashboardView, ConfigView | Dashboard API, Auth API only |
| `sts/authentication/` | Authentication: Auth API, StaffMember | Data Access (staff only) |
| `sts/irrigation_service/` | Irrigation Service: Dashboard API, SkipCoordinator, ConfigCoordinator, weather client, Controller Interface, planner | Data Access, Controller Interface, Weather API |
| `sts/irrigation_database/` | Irrigation Database: Data Access, `schema.sql` | SQLite |
| `simulator/` | **Outside STS**: simulated Irrigation Controller and Weather API (P2 R1) | nothing in `sts/` |

Hard rules:
- **SQL only in `data_access.py`** (P2 10.2: "reads and writes ... only through Data Access").
- **The UI never touches the database.** Views call `DashboardAPI` (P2 6.6 information hiding).
- **All controller traffic goes through `controller_interface.py`** (P2 R8). UC-01 A1, UC-02 5a and UC-04 A2 are handled there and in the coordinators, not in the views.
- **Every request passes `auth_api.guard`**, so there's no per-route opt-in. Only `auth.sign_in` and `static` are public. A new route is protected automatically; `tests/test_authentication.py` checks every route.
- Coordinator methods map one-to-one onto the P2 §5.2 scenario-table rows, and the row is named in each docstring. Keep that mapping when you edit.
- Time comes from `sts/clock.py` (campus time, America/Chicago), never `datetime.now()`, so tests can move time.

## Decisions already made (don't re-decide; change only with the team)
- Scope: UC-01, UC-02, UC-04 and FR-07 problem reporting (UC-03). Not built: UC-05/FR-08 CSV export, "cost and water savings", and FR-04 create or deactivate zones.
- Stack: Python 3.10+, Flask, SQLite (a declared deviation from the P2 §6.4 Database Server), pytest.
- Units: rainfall and rain threshold in **mm**; flow rate in **gal/min**.
- FR-03: compare **forecast precipitation summed from now until the watering time** with the zone threshold (≥ means met). A notification is raised at the first hourly reading that meets it, no later than 1 h before the watering (P2 Q6), and only from readings under 2 h old (P2 R9).
- UC-04 A1 validation: flow rate > 0; threshold ≥ 0; at least one day; a valid start time; duration 1–120 min.
- ProblemReport status: Open or Resolved (only administrators resolve).
- Roles: Administrator only for UC-02 (approve or reject skips) and UC-04 (configuration). Both roles can view and report problems.
- Controller timeouts: status 10 s; skip 60 s with 1 retry (P1 via P2 Q5); configuration 60 s, no retry (team decision).
- Weather: Open-Meteo at the S-01 campus coordinates (32.985, -96.750), no API key. Weather is stale after 2 h (UC-01 A2).
- Demo data is labelled "Demo Zone N". **No accounts or passwords in the repo**; use `flask --app sts create-staff`.
- UI style: tech-grid with UTD Orange `#E87500` as the accent (never as text on light paper; use `#954700` for orange text). One orange button per screen. Status is always shown as a word, never by color alone.

## When you change something
- If the code now differs from P2, **add it to the P3 §3.3 deviations list** (the team keeps that list).
- Tests: every expected result must name its source: a requirement ID, an ADR, or a use-case step. **Never use "what the code returned" as the expected value** (P3 template §4.3).
- Run `python -m pytest` before committing. Don't skip or delete a failing test to get green.
- Don't commit `instance/`, `.venv/`, databases, keys or passwords (P3 template §3.1: a committed credential is a serious defect).

## Commits and disclosure (graded, see course slides L19–20 slide 12)
- Commit from **your own GitHub account**. One change per commit, with the requirement ID first: `FR-03: ...`, `UC-04 A1: ...`.
- Work on a branch and open a PR. **Someone else reviews and merges. Never merge your own PR.** Use merge commits, not squash.
- If an AI tool wrote or changed anything you commit, add a row for yourself in P3 §9 (tool, what it did, how you checked it). You must be able to explain every line you commit at the demo.
- P3 document text is drafted in the team's SharePoint copy (see `P3/README.txt`); don't edit `P3/*.docx` directly.

## Run and test
- Windows: `run_windows.bat` (demo weather) or `run_windows.bat real`.
- Otherwise see `README.md`. In short: `python -m simulator` in one terminal, then `python -m sts` in another, then `python -m pytest`.
