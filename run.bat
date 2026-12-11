@echo off
rem ==========================================================================
rem  Delhi stubble smoke and PM2.5 - Windows launcher
rem
rem  Double-click this file and pick an option from the menu.
rem  You can also pass an option directly, for example:
rem
rem      run.bat site        New website: story, maps, forecast lab (needs Node.js)
rem      run.bat snapshot    Classic dashboard from the bundled data (no database, no keys)
rem      run.bat full        API + dashboard from your local PostgreSQL database
rem      run.bat refresh     Today's data update and forecast (after 18:30 IST)
rem      run.bat health      Model and data health report
rem      run.bat schedule    Turn the automatic daily refresh on or off
rem      run.bat publish     Check the dashboard data before you push it to GitHub
rem      run.bat test        Code checks and tests
rem      run.bat setup       Install or update the Python packages
rem ==========================================================================
setlocal
cd /d "%~dp0"
title Delhi stubble smoke and PM2.5


rem --------------------------------------------------------------------------
rem  Step 1: make sure uv (the Python tool this project uses) is installed
rem --------------------------------------------------------------------------
where uv >nul 2>nul
if errorlevel 1 (
    echo.
    echo  uv was not found on this computer.
    echo  Install it from https://docs.astral.sh/uv/ and then run this file again.
    echo.
    pause
    exit /b 1
)


rem --------------------------------------------------------------------------
rem  Step 2: first-time setup (only runs if the packages are not installed yet)
rem --------------------------------------------------------------------------
if not exist ".venv\" (
    echo.
    echo  First run: installing the Python packages. This takes a few minutes ...
    call :do_setup
    if errorlevel 1 exit /b 1
)


rem --------------------------------------------------------------------------
rem  Step 3: run the option given on the command line, or show the menu
rem --------------------------------------------------------------------------
set "MODE=%~1"
if "%MODE%"=="" goto menu

for %%m in (site snapshot full refresh health schedule publish test setup) do (
    if /i "%MODE%"=="%%m" goto %%m
)

echo.
echo  Unknown option "%MODE%".
echo  Use one of: site, snapshot, full, refresh, health, schedule, publish, test, setup
echo  or run without an option to see the menu.
exit /b 1


rem ==========================================================================
rem  Menu
rem ==========================================================================
:menu
cls
echo.
echo  ==========================================================
echo   Delhi stubble smoke and PM2.5
echo  ==========================================================
echo.
echo   VIEW THE RESULTS
echo     1  New website: story, season replay, forecast lab, what-if
echo        (no database or keys; needs Node.js)
echo.
echo     2  Classic dashboard from the bundled data
echo        (works straight away: no database, no API keys)
echo.
echo     3  Full app: API + dashboard on your own database
echo        (needs PostgreSQL and a .env file with your keys)
echo.
echo   KEEP IT UP TO DATE
echo     4  Run today's refresh now (best after 18:30 IST, about 10 min)
echo     5  Automatic daily refresh: turn on, check or turn off
echo     6  Model and data health report
echo.
echo   SHARE AND MAINTAIN
echo     7  Check the public website and dashboard before pushing to GitHub
echo     8  Run code checks and tests
echo     9  Install or update the Python packages
echo.
echo     Q  Quit
echo.
choice /c 123456789Q /n /m "  Type a number (1-9) or Q: "
if errorlevel 10 exit /b 0
if errorlevel 9 goto setup
if errorlevel 8 goto test
if errorlevel 7 goto publish
if errorlevel 6 goto health
if errorlevel 5 goto schedule
if errorlevel 4 goto refresh
if errorlevel 3 goto full
if errorlevel 2 goto snapshot
if errorlevel 1 goto site


rem ==========================================================================
rem  1. New website (static site built from the snapshot, ADR-013)
rem ==========================================================================
:site
call :need_node
if errorlevel 1 goto pause_and_exit
if not exist "web\node_modules\" (
    echo.
    echo  First run: installing the website tools into web\node_modules ...
    call npm ci --prefix web
    if errorlevel 1 goto pause_and_exit
)
echo.
echo  Preparing the website data from sample_data\snapshot ...
uv run python scripts/export_web_data.py
if errorlevel 1 goto pause_and_exit
echo  Starting the website. It opens in your browser when ready. A second window
echo  runs the server: close that window to stop it.
start "Website - close this window to stop" cmd /k "cd web && set OBSERVABLE_TELEMETRY_DISABLE=true && npx --no-install observable preview --no-open --port 3000"
call :open_when_up 3000 / "http://127.0.0.1:3000"
goto finished


rem ==========================================================================
rem  2. Classic dashboard from the bundled snapshot
rem ==========================================================================
:snapshot
echo.
echo  Starting the dashboard from sample_data\snapshot ...
echo  It opens in your browser when ready. A second window runs the server:
echo  close that window to stop the dashboard.
start "Dashboard (snapshot) - close this window to stop" cmd /k "set "AQI_DATA_DIR=sample_data/snapshot" && uv run streamlit run app/dashboard.py"
call :open_when_up 8501 /_stcore/health "http://127.0.0.1:8501"
goto finished


rem ==========================================================================
rem  3. Full app: API + dashboard
rem ==========================================================================
:full
call :need_env
if errorlevel 1 goto pause_and_exit

echo.
echo  Starting the API on port 8000 ...
start "API - close this window to stop" cmd /k "uv run uvicorn aqi.api.main:app --host 127.0.0.1 --port 8000"
call :wait_for 8000 /health 60

echo  Starting the dashboard on port 8501 ...
start "Dashboard - close this window to stop" cmd /k "set "AQI_DATA_DIR=" && uv run streamlit run app/dashboard.py"
call :open_when_up 8501 /_stcore/health "http://127.0.0.1:8501"
echo.
echo  API documentation: http://127.0.0.1:8000/docs
goto finished


rem ==========================================================================
rem  4. Today's refresh
rem ==========================================================================
:refresh
call :need_env
if errorlevel 1 goto pause_and_exit

echo.
echo  Running the daily refresh: download, clean, check, forecast,
echo  attribution, monitoring and dashboard snapshot ...
echo.
uv run python scripts/daily_refresh.py
set "RC=%errorlevel%"
echo.
if "%RC%"=="0" (
    echo  Refresh finished successfully.
) else (
    echo  Refresh finished with errors ^(exit code %RC%^). See the logs folder for details.
)
echo.
echo  Recent refresh runs:
uv run python scripts/daily_refresh.py --history
goto pause_and_exit


rem ==========================================================================
rem  5. Automatic daily refresh (Windows Task Scheduler)
rem ==========================================================================
:schedule
echo.
echo  Automatic daily refresh (Windows Task Scheduler, every day at 18:45,
echo  only while you are logged in). Current status:
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\schedule_refresh.ps1 -Status
echo.
echo     T  Turn it on (or update it)
echo     O  Turn it off
echo     H  Show the recent refresh runs
echo     B  Back
echo.
choice /c TOHB /n /m "  Type T, O, H or B: "
if errorlevel 4 goto menu
if errorlevel 3 goto schedule_history
if errorlevel 2 goto schedule_off

call :need_env
if errorlevel 1 goto pause_and_exit
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\schedule_refresh.ps1 -Register
echo  Output of each automatic run is written to logs\scheduled_refresh.log
goto pause_and_exit

:schedule_off
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\schedule_refresh.ps1 -Unregister
goto pause_and_exit

:schedule_history
uv run python scripts/daily_refresh.py --history
goto pause_and_exit


rem ==========================================================================
rem  6. Model and data health report
rem ==========================================================================
:health
call :need_env
if errorlevel 1 goto pause_and_exit
echo.
uv run python -m aqi.models.monitoring
goto pause_and_exit


rem ==========================================================================
rem  7. Check the public website and dashboard
rem ==========================================================================
:publish
echo.
echo  The public website and dashboard read the files in sample_data\snapshot.
echo  The daily refresh updates them. This step checks that every page
echo  still works with them before you push them to GitHub.
echo.
uv run python scripts/check_public.py
if errorlevel 1 (
    echo.
    echo  Some dashboard pages failed. Do not push until this is fixed.
    goto pause_and_exit
)
where node >nul 2>nul
if errorlevel 1 (
    echo  Node.js not found: skipping the website check.
    goto publish_done
)
if not exist "web\node_modules\" call npm ci --prefix web
uv run python scripts/export_web_data.py
pushd web
set "OBSERVABLE_TELEMETRY_DISABLE=true"
call npx --no-install observable build
popd
uv run python scripts/check_web.py
if errorlevel 1 (
    echo.
    echo  Some pages failed. Do not push until this is fixed.
    goto pause_and_exit
)
echo.
:publish_done
echo  All pages work. To update the public site:
echo    1. Open GitHub Desktop.
echo    2. Commit the changed files in sample_data\snapshot.
echo    3. Click "Push origin". The website rebuilds on GitHub within a few minutes.
goto pause_and_exit


rem ==========================================================================
rem  8. Code checks and tests
rem ==========================================================================
:test
echo.
echo  Code style checks ...
uv run ruff check .
echo.
echo  Tests ...
uv run pytest -q
goto pause_and_exit


rem ==========================================================================
rem  9. Install or update the Python packages
rem ==========================================================================
:setup
call :do_setup
goto pause_and_exit


rem ==========================================================================
rem  Endings
rem ==========================================================================
:finished
echo.
echo  The server runs in its own window. Close that window to stop it.
echo  This window closes in a few seconds.
ping -n 6 127.0.0.1 >nul
exit /b 0

:pause_and_exit
echo.
pause
exit /b 0


rem ==========================================================================
rem  Helpers
rem ==========================================================================

:do_setup
rem Install the exact package versions from uv.lock.
uv sync
if errorlevel 1 (
    echo.
    echo  Installing the packages failed. Check your internet connection and try again.
    pause
    exit /b 1
)
echo  Packages are installed.
exit /b 0

:need_node
rem The new website needs Node.js 18 or newer (https://nodejs.org).
where node >nul 2>nul
if errorlevel 1 (
    echo.
    echo  Node.js was not found. Install it from https://nodejs.org and run this again.
    echo  Option 2 works without it.
    exit /b 1
)
exit /b 0

:need_env
rem Options that use the database need a .env file (copy .env.example and fill it in).
if exist ".env" exit /b 0
echo.
echo  This option needs a .env file with your database settings and API keys.
echo  Copy .env.example to .env and fill in your own values first.
echo  (Options 1 and 2 work without it.)
exit /b 1

:wait_for
rem Wait until http://127.0.0.1:PORT/PATH answers.   %1 port  %2 path  %3 seconds
set /a "_n=0"
:wait_loop
curl -s -o nul -f "http://127.0.0.1:%~1%~2" && exit /b 0
set /a "_n+=1"
if %_n% geq %~3 (
    echo  Port %~1 did not answer within %~3 seconds. Check the server window for errors.
    exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto wait_loop

:open_when_up
rem Open the browser once the server is ready.   %1 port  %2 health path  %3 URL
call :wait_for %~1 %~2 90 && start "" "%~3"
exit /b 0
