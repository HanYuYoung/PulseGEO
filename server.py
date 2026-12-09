"""PulseGEO — 独立生成式 AI 搜索引擎优化（GEO）监测、信源溯源与分发平台

运行方式：
    python server.py --port 8791
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import sqlite3
import threading
import time
import webbrowser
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
    simulate_publish_lift,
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


def list_geo_tasks(limit: int = 20, brand: str | None = None, db_path: Path = DB_PATH) -> list[Dict[str, Any]]:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        if brand:
            rows = conn.execute(
                "SELECT * FROM geo_tasks WHERE brand = ? ORDER BY id DESC LIMIT ?",
                (brand.strip(), limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM geo_tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["platforms"] = json.loads(item.pop("platforms_json") or "[]")
        item["models"] = json.loads(item.pop("models_json") or "[]")
        out.append(item)
    return out


def list_publish_tasks(limit: int = 20, brand: str | None = None, db_path: Path = DB_PATH) -> list[Dict[str, Any]]:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        if brand:
            rows = conn.execute(
                "SELECT * FROM publish_tasks WHERE brand = ? ORDER BY id DESC LIMIT ?",
                (brand.strip(), limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM publish_tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["channels"] = json.loads(item.pop("channels_json") or "[]")
        out.append(item)
    return out


def delete_geo_task(task_id: int, db_path: Path = DB_PATH) -> int:
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute("DELETE FROM geo_tasks WHERE id = ?", (task_id,))
        conn.commit()
        return int(cur.rowcount)


def clear_all_tasks(brand: str | None = None, db_path: Path = DB_PATH) -> Dict[str, int]:
    with sqlite3.connect(db_path) as conn:
        if brand:
            c1 = conn.execute("DELETE FROM geo_tasks WHERE brand = ?", (brand.strip(),))
            c2 = conn.execute("DELETE FROM publish_tasks WHERE brand = ?", (brand.strip(),))
        else:
            c1 = conn.execute("DELETE FROM geo_tasks")
            c2 = conn.execute("DELETE FROM publish_tasks")
        conn.commit()
        return {"deleted_geo": int(c1.rowcount), "deleted_publish": int(c2.rowcount)}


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
        brand_filter = (query.get("brand") or [""])[0].strip() or None
        items = list_geo_tasks(limit=50, brand=brand_filter, db_path=db_path)
        pubs = list_publish_tasks(limit=50, brand=brand_filter, db_path=db_path)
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

    if method == "DELETE" and path == "/api/geo/tasks":
        brand_filter = (query.get("brand") or [""])[0].strip() or None
        deleted = clear_all_tasks(brand=brand_filter, db_path=db_path)
        return 200, {"status": "ok", **deleted}

    if method == "DELETE" and path.startswith("/api/geo/tasks/"):
        raw_id = path.rsplit("/", 1)[-1]
        if not raw_id.isdigit():
            return 400, {"error": "Invalid task id"}
        removed = delete_geo_task(int(raw_id), db_path=db_path)
        if removed == 0:
            return 404, {"error": "Task not found"}
        return 200, {"status": "ok", "deleted": removed, "id": int(raw_id)}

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

    if method == "POST" and path == "/api/geo/preview_lift":
        return 200, simulate_publish_lift(body)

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
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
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

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/"):
                self.send_error(HTTPStatus.METHOD_NOT_ALLOWED)
                return
            status, data = dispatch_api("DELETE", parsed.path, parse_qs(parsed.query), {}, db_path=db_path)
            self._send_json(status, data)

    return GeoHandler


class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    # Prevent silent port shadowing on Windows when an older instance already owns the port
    allow_reuse_address = False


def main() -> None:
    ap = argparse.ArgumentParser(description="PulseGEO · AI 搜索品牌体检与优化平台")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--open", action="store_true", help="启动后自动在默认浏览器打开工作台")
    args = ap.parse_args()

    init_db(DB_PATH)
    url = f"http://{args.host}:{args.port}"
    try:
        server = ExclusiveThreadingHTTPServer((args.host, args.port), make_handler(DB_PATH))
    except OSError as exc:
        print(f"[PulseGEO] ERROR: Port {args.port} is already in use ({exc}).")
        print(f"[PulseGEO] Please close the older PulseGEO window first, or run: start.bat {args.port + 1}")
        raise SystemExit(1)
    print(f"[PulseGEO] Starting standalone GEO platform at {url}")
    if args.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[PulseGEO] Server stopped.")


if __name__ == "__main__":
    main()
