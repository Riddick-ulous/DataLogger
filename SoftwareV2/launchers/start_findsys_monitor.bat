@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_CMD=py -3.9"
where py >nul 2>nul || set "PYTHON_CMD=python"

call %PYTHON_CMD% sysadmin\scripts\findsys.py --output sysadmin\state\findsys_devices.toml %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [error] FindSys monitor exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
