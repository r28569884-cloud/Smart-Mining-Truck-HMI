@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "..\MineTruck-IoTDA\simulator.py" (
    echo Keep MineTruck-Backend and MineTruck-IoTDA next to each other.
    goto failed
)
if not defined MINE_DEVICE_KEY_FILE (
    echo Set MINE_DEVICE_KEY_FILE to the private device file outside the repository.
    exit /b 1
)
where python >nul 2>&1
if errorlevel 1 goto failed
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import flask, waitress, paho.mqtt.client as m; assert hasattr(m,'CallbackAPIVersion')" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt -r "..\MineTruck-IoTDA\requirements.txt"
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -B -X utf8 monitor.py --key "%MINE_DEVICE_KEY_FILE%" --open
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check Python 3.11-3.13, the two project folders, and local port 5082.
pause
exit /b 1
