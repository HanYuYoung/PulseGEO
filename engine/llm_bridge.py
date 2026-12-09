"""PulseMKT × GEO — 多厂商大模型实时桥接层（支持 DeepSeek + Kimi K3 原生并行路由）

严禁硬编码或跨项目读取密钥，仅通过环境变量或本目录 .env 读取。
支持：
- DeepSeek API (`DEEPSEEK_API_KEY` -> `deepseek-chat`)
- Moonshot Kimi API (`KIMI_API_KEY` -> `kimi-k3`, 自动关闭长思考耗时直出结果)
- 通用 OpenAI 兼容接口 (`OPENAI_API_KEY`)
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_local_env() -> Dict[str, str]:
    env_file = BASE_DIR / ".env"
    vals: Dict[str, str] = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def _get_val(name: str, local_env: Dict[str, str], default: str = "") -> str:
    return (os.environ.get(name) or local_env.get(name) or default).strip()


def get_provider_configs() -> Dict[str, Dict[str, Any]]:
    """Return configured live LLM provider endpoints without exposing raw keys in public status."""
    local_env = _load_local_env()
    out: Dict[str, Dict[str, Any]] = {}

    ds_key = _get_val("DEEPSEEK_API_KEY", local_env)
    if ds_key:
        out["deepseek"] = {
            "id": "deepseek",
            "label": "DeepSeek",
            "api_key": ds_key,
            "base_url": _get_val("PULSEMKT_BASE_URL", local_env, "https://api.deepseek.com/v1"),
            "model": _get_val("PULSEMKT_MODEL", local_env, "deepseek-chat"),
            "extra": {},
        }

    kimi_key = _get_val("KIMI_API_KEY", local_env)
    if kimi_key:
        kimi_model = _get_val("KIMI_MODEL", local_env, "kimi-k3")
        extra = {"thinking": {"type": "disabled"}} if kimi_model.startswith("kimi-k") else {}
        out["kimi"] = {
            "id": "kimi",
            "label": "Kimi K3",
            "api_key": kimi_key,
            "base_url": _get_val("KIMI_BASE_URL", local_env, "https://api.moonshot.cn/v1"),
            "model": kimi_model,
            "extra": extra,
        }

    oa_key = _get_val("OPENAI_API_KEY", local_env)
    if oa_key:
        out["openai"] = {
            "id": "openai",
            "label": "OpenAI",
            "api_key": oa_key,
            "base_url": _get_val("OPENAI_BASE_URL", local_env, "https://api.openai.com/v1"),
            "model": _get_val("OPENAI_MODEL", local_env, "gpt-4o-mini"),
            "extra": {},
        }
    return out


def get_llm_status() -> Dict[str, Any]:
    provs = get_provider_configs()
    if not provs:
        return {
            "configured": False,
            "web_search_ready": False,
            "provider": "Local Structured Marketing Engine",
            "model": "pulsemkt-local-v1",
            "base_url": "",
            "active_providers": [],
            "provider_models": {},
            "mode": "local_engine",
        }
    labels = [p["label"] for p in provs.values()]
    first = next(iter(provs.values()))
    return {
        "configured": True,
        "web_search_ready": "kimi" in provs,
        "provider": " + ".join(labels),
        "model": " / ".join(p["model"] for p in provs.values()),
        "base_url": first["base_url"],
        "active_providers": list(provs.keys()),
        "provider_models": {k: v["model"] for k, v in provs.items()},
        "mode": "hybrid_llm",
    }


def web_search_kimi(query: str, limit: int = 5, timeout: int = 15) -> List[Dict[str, str]]:
    """Query Moonshot Kimi official live web search REST API (POST /v1/tools/search)."""
    provs = get_provider_configs()
    cfg = provs.get("kimi")
    if not cfg or not (query or "").strip():
        return []

    url = cfg["base_url"].rstrip("/") + "/tools/search"
    payload = {
        "text_query": query.strip()[:160],
        "limit": max(1, min(8, int(limit))),
        "timeout_seconds": max(5, min(20, int(timeout))),
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
            "User-Agent": "PulseGEO/2.0",
        },
        method="POST",
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout + 5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(1.2)
                continue
            return []
        except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError, TimeoutError, OSError):
            if attempt == 0:
                time.sleep(0.8)
                continue
            return []
    else:
        return []

    results: List[Dict[str, str]] = []
    for item in data.get("search_results") or []:
        u = (item.get("url") or "").strip()
        if not u:
            continue
        results.append({
            "title": (item.get("title") or "").strip()[:120],
            "url": u,
            "site_name": (item.get("site_name") or "").strip()[:40],
            "date": (item.get("date") or "").strip()[:20],
            "snippet": (item.get("snippet") or item.get("text") or "").strip()[:260],
        })
    return results


def call_provider(
    provider_id: Optional[str],
    system_prompt: str,
    user_prompt: str,
    timeout: int = 35,
    max_tokens: Optional[int] = None,
    temperature: float = 0.4,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Call a specific configured provider (or fallback to best available).
    Returns: (reply_text, actual_provider_id, actual_model_name).
    """
    provs = get_provider_configs()
    if not provs:
        return None, None, None

    cfg = provs.get(provider_id or "") if provider_id else None
    if cfg is None:
        # Prefer deepseek -> kimi -> openai as default fallback
        for cand in ("deepseek", "kimi", "openai"):
            if cand in provs:
                cfg = provs[cand]
                break
    if cfg is None:
        return None, None, None

    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload: Dict[str, Any] = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    # Some reasoning/Kimi endpoints restrict temperature; include when safe
    if cfg["id"] != "kimi":
        payload["temperature"] = temperature
    if max_tokens is not None:
        payload["max_tokens"] = int(max_tokens)
    if cfg.get("extra"):
        payload.update(cfg["extra"])

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
            "User-Agent": "PulseMKT-GEO/2.0",
        },
        method="POST",
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = (data["choices"][0]["message"].get("content") or "").strip()
                return (text or None), cfg["id"], cfg["model"]
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(1.5)
                continue
            return None, None, None
        except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError, TimeoutError, OSError):
            return None, None, None
    return None, None, None


def polish_with_llm(
    system_prompt: str,
    user_prompt: str,
    timeout: int = 35,
    max_tokens: Optional[int] = None,
    temperature: float = 0.4,
    provider: Optional[str] = None,
) -> Optional[str]:
    text, _, _ = call_provider(
        provider,
        system_prompt,
        user_prompt,
        timeout=timeout,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return text
