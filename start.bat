@echo off
setlocal
cd /d "%~dp0"

set "PORT=%~1"
if "%PORT%"=="" set "PORT=8791"

set "PY_CMD="
where python >nul 2>nul
if %errorlevel%==0 set "PY_CMD=python"
if not defined PY_CMD (
    where py >nul 2>nul
    if %errorlevel%==0 set "PY_CMD=py -3"
)

if not defined PY_CMD (
    echo [PulseGEO] Python 3.10+ not found. Please install from https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [PulseGEO] Starting server at http://127.0.0.1:%PORT% ...
%PY_CMD% server.py --port %PORT% --open
pause
