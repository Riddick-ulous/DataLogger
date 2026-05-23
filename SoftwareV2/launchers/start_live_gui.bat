@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_CMD=py -3.9"
where py >nul 2>nul || set "PYTHON_CMD=python"

call %PYTHON_CMD% sysadmin\live\live_gui.py --device local-sim --registry sysadmin\state\findsys_devices.toml --sessions-file sysadmin\state\device_sessions.toml --use-network %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [error] Live GUI exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
