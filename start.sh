#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
PORT="${1:-8791}"

if command -v python3 >/dev/null 2>&1; then
  PY_CMD="python3"
elif command -v python >/dev/null 2>&1; then
  PY_CMD="python"
else
  echo "[PulseGEO] 未检测到 Python 3.10+，请先安装 Python 3。"
  exit 1
fi

echo "[PulseGEO] 正在启动 AI 搜索品牌体检工作台 (http://127.0.0.1:${PORT}) ..."
exec "$PY_CMD" server.py --port "$PORT" --open
