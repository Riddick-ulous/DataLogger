@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_CMD=py -3.9"
where py >nul 2>nul || set "PYTHON_CMD=python"

call %PYTHON_CMD% projects\PICU_A100\firmware\runtime\power_on.py --device-root devices\local-sim --live-enabled --spi-comm --stm-sim %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [error] power_on exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
