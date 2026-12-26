@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
if "%~1"=="exterior" goto ready
if "%~1"=="interior" goto ready
echo Run 01_exterior.cmd or 02_interior.cmd.
exit /b 2
:ready
set "ROOT=%~dp0"
set "VENV=%ROOT%.venv"
set "APP=%ROOT%%~1\run_local.py"
set "PY=%VENV%\Scripts\python.exe"
set "REQ=%ROOT%..\MineTruck-Backend\requirements.txt"
if not exist "%REQ%" goto missing
if not exist "%APP%" goto missing
if exist "%PY%" goto packages
python -I -B -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
if errorlevel 1 goto launcher
python -I -B -m venv "%VENV%"
if errorlevel 1 goto failed
goto packages
:launcher
py -3.12 -I -B -m venv "%VENV%"
if errorlevel 1 goto failed
:packages
"%PY%" -I -B -X utf8 -c "from importlib.metadata import version; import pathlib,sys; sys.exit(0 if all(version(a)==b for a,b in (s.split('==') for s in pathlib.Path(sys.argv[1]).read_text(encoding='utf-8-sig').splitlines() if s.strip() and not s.startswith('#'))) else 1)" "%REQ%" >nul 2>&1
if not errorlevel 1 goto check
"%PY%" -I -B -X utf8 -m pip --disable-pip-version-check --no-input install -r "%REQ%"
if errorlevel 1 goto failed
:check
"%PY%" -I -B -X utf8 "%APP%" --check
if errorlevel 1 goto failed
if /i "%~2"=="--check" exit /b 0
"%PY%" -I -B -u -X utf8 "%APP%"
exit /b %errorlevel%
:missing
echo Download and extract the whole repository, including backend\MineTruck-Backend.
exit /b 2
:failed
echo Check Python 3.12, pip, venv and the messages above.
exit /b 1
