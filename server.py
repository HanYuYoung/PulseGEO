"""PulseGEO — 独立生成式 AI 搜索引擎优化（GEO）监测、信源溯源与分发平台

运行方式：
    python server.py --port 8791
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import sqlite3
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse

from engine.geo import (
    GEO_PRESETS,
    PLATFORMS,
    PUBLISH_CHANNELS,
    generate_geo_article,
    run_geo_audit,
    suggest_geo_keywords,
)
from engine.llm_bridge import get_llm_status

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR / "data" / "pulsegeo.db"


def init_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS geo_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                category TEXT NOT NULL,
                platforms_json TEXT NOT NULL,
                models_json TEXT NOT NULL,
                prompt_count INTEGER NOT NULL,
                query_count INTEGER NOT NULL,
                total_runs INTEGER NOT NULL,
                mention_rate REAL NOT NULL,
                sov_pct REAL NOT NULL,
                top1_rate REAL NOT NULL,
                sentiment_score REAL NOT NULL,
                avg_rank REAL,
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        # Safe migration for existing DBs without avg_rank column
        cols = {r[1] for r in conn.execute("PRAGMA table_info(geo_tasks)").fetchall()}
        if "avg_rank" not in cols:
            conn.execute("ALTER TABLE geo_tasks ADD COLUMN avg_rank REAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS publish_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                title TEXT NOT NULL,
                channels_json TEXT NOT NULL,
                geo_score INTEGER NOT NULL,
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def save_geo_task(result: Dict[str, Any], db_path: Path = DB_PATH) -> int:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    s = result["summary"]
    plats = [p["short"] for p in result["platform_stats"]]
    models = result.get("live_models") or []
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO geo_tasks(
                brand, category, platforms_json, models_json, prompt_count, query_count,
                total_runs, mention_rate, sov_pct, top1_rate, sentiment_score, avg_rank, mode, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result["brand"][:80],
                result["category"][:80],
                json.dumps(plats, ensure_ascii=False),
                json.dumps(models, ensure_ascii=False),
                len(result["prompts"]),
                int(result["query_count"]),
                int(result["total_runs"]),
                float(s["mention_rate"]),
                float(s["sov_pct"]),
                float(s["top1_rate"]),
                float(s["sentiment_score"]),
                float(s["avg_rank"]) if s.get("avg_rank") is not None else None,
                result.get("mode", "benchmark_sim"),
                "completed",
                ts,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def save_publish_task(result: Dict[str, Any], db_path: Path = DB_PATH) -> int:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    ch_names = [p["channel_name"] for p in result.get("publish_plan", [])]
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO publish_tasks(brand, title, channels_json, geo_score, mode, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result["brand"][:80],
                result["title"][:160],
                json.dumps(ch_names, ensure_ascii=False),
                int(result.get("geo_score", 94)),
                result.get("mode", "local_engine"),
                "scheduled",
                ts,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_geo_tasks(limit: int = 20, db_path: Path = DB_PATH) -> list[Dict[str, Any]]:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM geo_tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["platforms"] = json.loads(item.pop("platforms_json") or "[]")
        item["models"] = json.loads(item.pop("models_json") or "[]")
        out.append(item)
    return out


def list_publish_tasks(limit: int = 20, db_path: Path = DB_PATH) -> list[Dict[str, Any]]:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM publish_tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["channels"] = json.loads(item.pop("channels_json") or "[]")
        out.append(item)
    return out


def dispatch_api(method: str, path: str, query: Dict[str, list[str]], body: Dict[str, Any], db_path: Path = DB_PATH) -> tuple[int, Dict[str, Any]]:
    llm_info = get_llm_status()

    if method == "GET" and path == "/api/health":
        tasks = list_geo_tasks(limit=50, db_path=db_path)
        pubs = list_publish_tasks(limit=50, db_path=db_path)
        return 200, {
            "status": "ok",
            "app": "PulseGEO · AI Search Visibility & GEO Platform",
            "version": "1.0.0",
            "llm": llm_info,
            "geo_tasks_count": len(tasks),
            "publish_tasks_count": len(pubs),
        }

    if method == "GET" and path == "/api/geo/presets":
        return 200, {
            "presets": GEO_PRESETS,
            "platforms": PLATFORMS,
            "publish_channels": PUBLISH_CHANNELS,
        }

    if method == "GET" and path == "/api/geo/tasks":
        items = list_geo_tasks(limit=25, db_path=db_path)
        pubs = list_publish_tasks(limit=25, db_path=db_path)
        avg_sov = round(sum(t["sov_pct"] for t in items) / len(items), 1) if items else 0.0
        return 200, {
            "items": items,
            "publish_items": pubs,
            "stats": {
                "total": len(items),
                "publish_total": len(pubs),
                "total_runs": sum(t["total_runs"] for t in items),
                "avg_sov": avg_sov,
            },
        }

    if method == "POST" and path == "/api/geo/keywords":
        return 200, suggest_geo_keywords(body)

    if method == "POST" and path == "/api/geo/audit":
        result = run_geo_audit(body)
        result["task_id"] = save_geo_task(result, db_path=db_path)
        return 200, result

    if method == "POST" and path == "/api/geo/article":
        result = generate_geo_article(body)
        result["publish_task_id"] = save_publish_task(result, db_path=db_path)
        return 200, result

    return 404, {"error": f"Unknown endpoint: {method} {path}"}


def make_handler(db_path: Path = DB_PATH):
    class GeoHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, status: int, data: Dict[str, Any]) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _serve_static(self, rel_path: str) -> None:
            target = (STATIC_DIR / (rel_path.lstrip("/") or "index.html")).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "File not found")
                return
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type",
                f"{mime or 'application/octet-stream'}; charset=utf-8"
                if (mime or "").startswith("text/") or mime == "application/javascript"
                else (mime or "application/octet-stream"),
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                status, data = dispatch_api("GET", parsed.path, parse_qs(parsed.query), {}, db_path=db_path)
                self._send_json(status, data)
            else:
                self._serve_static("index.html" if parsed.path in ("", "/") else parsed.path)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                self._send_json(400, {"error": "Invalid JSON body"})
                return
            status, data = dispatch_api("POST", parsed.path, parse_qs(parsed.query), body, db_path=db_path)
            self._send_json(status, data)

    return GeoHandler


def main() -> None:
    ap = argparse.ArgumentParser(description="PulseGEO · 生成式 AI 搜索引擎优化监测平台")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8791)
    args = ap.parse_args()

    init_db(DB_PATH)
    print(f"[PulseGEO] Starting standalone GEO platform at http://{args.host}:{args.port}")
    server = ThreadingHTTPServer((args.host, args.port), make_handler(DB_PATH))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[PulseGEO] Server stopped.")


if __name__ == "__main__":
    main()
