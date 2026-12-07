@echo off
rem Sprinkler Tracking System - one-step run script for Windows.
rem   run_windows.bat        demo mode: weather comes from the simulator (rain set by hand)
rem   run_windows.bat real   weather comes from the real Open-Meteo API
rem First run: creates .venv, installs requirements, asks for an Administrator
rem and a Maintenance account, and adds the demo zones. Later runs just start.

setlocal
cd /d "%~dp0"

rem ---- Find Python 3.10 or newer ----
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during setup, then run this script again.
  goto :fail
)

rem ---- Virtual environment and requirements ----
if not exist ".venv\Scripts\python.exe" (
  echo Creating the virtual environment in .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
set "VPY=%CD%\.venv\Scripts\python.exe"
echo Installing requirements ...
"%VPY%" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail

rem ---- Weather source ----
if /i "%~1"=="real" (
  set "STS_WEATHER_API_URL="
  echo Weather: real Open-Meteo API
) else (
  set "STS_WEATHER_API_URL=http://127.0.0.1:5001"
  echo Weather: simulator - set rainfall on http://127.0.0.1:5001
)

rem ---- First-run setup: accounts and demo zones ----
if not exist "instance\setup-done" (
  echo.
  echo First run. Create the Administrator account:
  "%VPY%" -m flask --app sts create-staff --role Administrator
  if errorlevel 1 goto :fail
  echo.
  echo Create the Maintenance account:
  "%VPY%" -m flask --app sts create-staff --role Maintenance
  if errorlevel 1 goto :fail
  "%VPY%" -m flask --app sts seed-demo
  if errorlevel 1 goto :fail
  echo done> "instance\setup-done"
)

rem ---- Start the simulator in its own window, then STS here ----
echo.
echo Starting the simulator in a new window ...
start "STS simulator - close this window when finished" "%VPY%" -m simulator
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:5000"
echo Starting STS on http://127.0.0.1:5000  - press Ctrl+C here to stop it.
"%VPY%" -m sts
goto :eof

:fail
echo.
echo Setup stopped because of the error above.
pause
exit /b 1
