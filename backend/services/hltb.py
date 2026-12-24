# -*- coding: utf-8 -*-
"""HowLongToBeat (HLTB) süre çekme servisi — dinamik uç nokta & token keşfi + güvenli manuel yedek."""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .. import db, logger as app_logger

HLTB_BASE = "https://howlongtobeat.com"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_CACHE_LOCK = threading.Lock()
_DISCOVERY_CACHE: dict[str, Any] = {
    "endpoint": "",
    "token": "",
    "fetched_at": 0.0,
}
_CACHE_TTL_SEC = 900.0  # 15 minutes


def _http_get_text(url: str, timeout: float = 6.0, extra_headers: dict[str, str] | None = None) -> str:
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/json,*/*;q=0.8",
        "Referer": f"{HLTB_BASE}/",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(3 * 1024 * 1024).decode("utf-8", errors="replace")


def _http_post_json(url: str, payload: dict[str, Any], token: str = "", timeout: float = 7.0) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "User-Agent": _USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Referer": f"{HLTB_BASE}/",
        "Origin": HLTB_BASE,
    }
    if token:
        headers["x-auth-token"] = token
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
        return json.loads(raw)


def _discover_hltb_endpoint_and_token(force: bool = False) -> tuple[str, str]:
    """HLTB ana sayfası ve JS paketlerinden güncel arama uç noktasını ve x-auth-token bilgisini keşfeder."""
    now = time.time()
    with _CACHE_LOCK:
        if not force and _DISCOVERY_CACHE["endpoint"] and (now - _DISCOVERY_CACHE["fetched_at"] < _CACHE_TTL_SEC):
            return _DISCOVERY_CACHE["endpoint"], _DISCOVERY_CACHE["token"]

    endpoint = ""
    token = ""

    # 1. Try /api/search/init (modern HLTB auth token endpoint)
    try:
        init_raw = _http_get_text(f"{HLTB_BASE}/api/search/init?t={int(now * 1000)}", timeout=4.5)
        init_json = json.loads(init_raw)
        if isinstance(init_json, dict) and init_json.get("token"):
            token = str(init_json["token"]).strip()
    except Exception:
        pass

    # 2. Inspect homepage Next.js chunks to discover active search path (/api/search/... or /api/locate/...)
    try:
        home_html = _http_get_text(f"{HLTB_BASE}/", timeout=6.0)
        script_paths = re.findall(r'src=["\'](/_next/static/chunks/[^"\']+\.js)["\']', home_html)
        # Prioritize _app / index / main chunks
        script_paths.sort(key=lambda p: (0 if ("_app" in p or "pages/index" in p) else 1, p))
        for sp in script_paths[:10]:
            try:
                js = _http_get_text(f"{HLTB_BASE}{sp}", timeout=5.0)
            except Exception:
                continue
            # Pattern A: fetch("/api/search/" .concat("...")) or fetch("/api/locate/...")
            m_concat = re.search(
                r'fetch\(\s*["\'](/api/(?:search|s|locate)/?)["\']\s*\.concat\(([^)]+)\)',
                js,
            )
            if m_concat:
                base_ep = m_concat.group(1).rstrip("/")
                parts = re.findall(r'["\']([a-zA-Z0-9_-]+)["\']', m_concat.group(2))
                suffix = "".join(parts)
                endpoint = f"{base_ep}/{suffix}" if suffix else base_ep
                break
            # Pattern B: direct "/api/search/<hash>" or "/api/locate/<hash>"
            m_direct = re.search(r'["\'](/api/(?:search|locate)/[a-zA-Z0-9]{6,32})["\']', js)
            if m_direct:
                endpoint = m_direct.group(1)
                break
            # Pattern C: direct "/api/search" or "/api/locate" with method:"POST"
            m_post = re.search(r'fetch\(\s*["\'](/api/(?:search|locate))["\']\s*,\s*\{\s*method:\s*["\']POST["\']', js)
            if m_post:
                endpoint = m_post.group(1)
                break
    except Exception:
        pass

    if not endpoint:
        endpoint = "/api/search"

    with _CACHE_LOCK:
        _DISCOVERY_CACHE["endpoint"] = endpoint
        _DISCOVERY_CACHE["token"] = token
        _DISCOVERY_CACHE["fetched_at"] = now
    return endpoint, token


def _build_hltb_search_payload(title: str) -> dict[str, Any]:
    terms = [t for t in re.split(r"\s+", title.strip()) if t]
    return {
        "searchType": "games",
        "searchTerms": terms,
        "searchPage": 1,
        "size": 10,
        "searchOptions": {
            "games": {
                "userId": 0,
                "platform": "",
                "sortCategory": "popular",
                "rangeCategory": "main",
                "rangeTime": {"min": None, "max": None},
                "gameplay": {"perspective": "", "flow": "", "genre": "", "difficulty": ""},
                "rangeYear": {"min": "", "max": ""},
                "modifier": "",
            },
            "users": {"sortCategory": "postcount"},
            "lists": {"sortCategory": "follows"},
            "filter": "",
            "sort": 0,
            "randomizer": 0,
        },
        "useCache": True,
    }


def parse_hltb_rows(raw_data: dict[str, Any], query: str) -> list[dict[str, Any]]:
    rows = raw_data.get("data") if isinstance(raw_data, dict) else []
    if not isinstance(rows, list):
        return []

    def _sec_to_hours(sec: Any) -> float:
        try:
            val = float(sec or 0)
        except (TypeError, ValueError):
            return 0.0
        if val <= 0:
            return 0.0
        return round(val / 3600.0, 1)

    q_norm = db.norm_title_key(query)
    out: list[dict[str, Any]] = []
    for item in rows[:10]:
        if not isinstance(item, dict):
            continue
        gid = item.get("game_id")
        gname = str(item.get("game_name") or "").strip()
        if not gname:
            continue
        main_h = _sec_to_hours(item.get("comp_main"))
        plus_h = _sec_to_hours(item.get("comp_plus"))
        full_h = _sec_to_hours(item.get("comp_100"))
        rel_y = item.get("release_world") or ""
        norm_name = db.norm_title_key(gname)
        exact = 0 if norm_name == q_norm else (1 if (q_norm and (q_norm in norm_name or norm_name in q_norm)) else 2)
        out.append(
            {
                "hltb_id": int(gid) if isinstance(gid, int) and gid > 0 else 0,
                "game_name": gname,
                "main_hours": main_h,
                "main_extra_hours": plus_h,
                "completionist_hours": full_h,
                "release_year": int(rel_y) if str(rel_y).isdigit() else 0,
                "hltb_url": f"{HLTB_BASE}/game/{int(gid)}" if isinstance(gid, int) and gid > 0 else "",
                "source": "HowLongToBeat",
                "_rank": (exact, 0 if main_h > 0 else 1),
            }
        )
    out.sort(key=lambda r: r["_rank"])
    for r in out:
        r.pop("_rank", None)
    return out


def fetch_hltb_times(title: str) -> dict[str, Any]:
    """Oyun adı için HowLongToBeat sürelerini (Ana Hikaye, Ana+Yan, %100) çeker."""
    q = str(title or "").strip()
    if not q:
        raise ValueError("HowLongToBeat araması için oyun adı gerekli.")

    payload = _build_hltb_search_payload(q)
    endpoint, token = _discover_hltb_endpoint_and_token(force=False)
    candidates = [endpoint]
    for fb in ("/api/search", "/api/locate"):
        if fb not in candidates:
            candidates.append(fb)

    last_err = ""
    for attempt in range(2):
        for ep in candidates:
            url = f"{HLTB_BASE}{ep}" if ep.startswith("/") else ep
            try:
                data = _http_post_json(url, payload, token=token, timeout=7.0)
                parsed = parse_hltb_rows(data, q)
                if parsed:
                    return {
                        "ok": True,
                        "found": True,
                        "best": parsed[0],
                        "results": parsed[:6],
                        "source": "HowLongToBeat",
                        "search_url": f"{HLTB_BASE}/?q={urllib.parse.quote(q)}",
                    }
                # Valid JSON response with 0 hits -> no need to retry other endpoints
                return {
                    "ok": True,
                    "found": False,
                    "best": None,
                    "results": [],
                    "source": "HowLongToBeat",
                    "search_url": f"{HLTB_BASE}/?q={urllib.parse.quote(q)}",
                    "message": "HowLongToBeat üzerinde eşleşen oyun bulunamadı. Süreleri aşağıya manuel girebilirsin.",
                }
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code}"
                if exc.code in (401, 403, 404) and attempt == 0:
                    # Endpoint or token may have rotated -> force rediscovery once
                    break
            except Exception as exc:
                last_err = str(exc)

        if attempt == 0:
            endpoint, token = _discover_hltb_endpoint_and_token(force=True)
            candidates = [endpoint]

    app_logger.warning("hltb", f"HLTB sorgusu başarısız ({q}): {last_err}")
    return {
        "ok": True,
        "found": False,
        "best": None,
        "results": [],
        "source": "HowLongToBeat",
        "search_url": f"{HLTB_BASE}/?q={urllib.parse.quote(q)}",
        "message": f"HowLongToBeat şu an yanıt vermedi ({last_err or 'bağlantı hatası'}). HLTB linkinden bakıp süreleri manuel girebilirsin.",
    }
