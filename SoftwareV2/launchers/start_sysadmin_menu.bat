@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_CMD=py -3.9"
where py >nul 2>nul || set "PYTHON_CMD=python"

call %PYTHON_CMD% sysadmin\scripts\sysadmin_menu.py --device-alias local-sim %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [error] SysAdmin menu exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
