@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PORT=%~1"
if "%PORT%"=="" set "PORT=8791"

where python >nul 2>nul
if %errorlevel%==0 (
  set "PY_CMD=python"
) else (
  where py >nul 2>nul
  if %errorlevel%==0 (
    set "PY_CMD=py -3"
  ) else (
    echo [PulseGEO] 未检测到 Python 3.10+，请先从 https://www.python.org/downloads/ 安装 Python。
    pause
    exit /b 1
  )
)

echo [PulseGEO] 正在启动 AI 搜索品牌体检工作台 (http://127.0.0.1:%PORT%) ...
%PY_CMD% server.py --port %PORT% --open
pause
