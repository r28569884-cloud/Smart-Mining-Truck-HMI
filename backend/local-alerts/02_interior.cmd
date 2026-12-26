@echo off
setlocal DisableDelayedExpansion
if /i "%~1"=="--check" goto check
call "%~dp0_launch.cmd" interior
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
:check
call "%~dp0_launch.cmd" interior --check
exit /b %errorlevel%
