@echo off
setlocal
cd /d "%~dp0"
set "MINE_API_TOKEN="
set "MINE_DASHBOARD_ORIGIN="
set "PYTHONUTF8=1"
python -c "import json,urllib.request as u; d=json.load(u.urlopen('http://127.0.0.1:5080/api/v1/health', timeout=1)); assert d.get('vehicle_id')=='DEMO-DEVICE-01' and d.get('source')=='mock' and d.get('team_version')=='2.0' and not d.get('auth_required')" >nul 2>&1
if not errorlevel 1 (
    start "" "http://127.0.0.1:5080/team"
    exit /b 0
)
where python >nul 2>&1
if errorlevel 1 goto failed
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import flask, waitress" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -B -X utf8 app.py --team-ui --open
if errorlevel 1 goto failed
exit /b 0
:failed
echo Use Python 3.11 to 3.13, verify dependencies and check port 5080.
pause
exit /b 1
