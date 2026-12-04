@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [PulseGEO] 正在启动独立 GEO AI 搜索可见度优化分析平台 (http://127.0.0.1:8791) ...
start "" "http://127.0.0.1:8791"
python server.py --port 8791
pause
