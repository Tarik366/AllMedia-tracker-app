# -*- coding: utf-8 -*-
"""SQLite veritabanı bağlantısı, şema yönetimi, geçişler (migrations) ve doğrulayıcılar."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import urllib.parse
from datetime import datetime
from typing import Any

from . import config

DB_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def norm_title_key(title: str) -> str:
    return re.sub(r"[^\w]+", "", str(title or "").casefold(), flags=re.UNICODE).replace("_", "")


def parse_flexible_date(raw: Any) -> str:
    """YYYY-MM-DD veya MM-DD-YY tarihlerini güvenli YYYY-MM-DD biçimine çevirir."""
    s = str(raw or "").strip()
    if not s or s.startswith("0000") or "00-00" in s:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1950 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
        return ""
    m2 = re.match(r"^(\d{2})-(\d{2})-(\d{2})$", s)
    if m2:
        a, b, yy = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        year = 2000 + yy if yy <= 69 else 1900 + yy
        mo, d = (a, b) if 1 <= a <= 12 and 1 <= b <= 31 else ((b, a) if 1 <= b <= 12 and 1 <= a <= 31 else (0, 0))
        if mo and d:
            return f"{year:04d}-{mo:02d}-{d:02d}"
    return ""


def parse_flexible_release_date(raw: Any, strict: bool = False) -> str:
    """Esnek çıkış tarihi doğrulayıcısı: YYYY-MM-DD, YYYY-MM, YYYY veya DD.MM.YYYY kabul eder."""
    s = str(raw or "").strip()
    if not s:
        return ""
    # YYYY-MM-DD
    m_full = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m_full:
        y, mo, d = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
        if 1800 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # DD.MM.YYYY or DD/MM/YYYY
    m_tr = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})$", s)
    if m_tr:
        d, mo, y = int(m_tr.group(1)), int(m_tr.group(2)), int(m_tr.group(3))
        if 1800 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # YYYY-MM
    m_ym = re.match(r"^(\d{4})-(\d{1,2})$", s)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        if 1800 <= y <= 2100 and 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}"
    # YYYY
    m_y = re.match(r"^(\d{4})$", s)
    if m_y:
        y = int(m_y.group(1))
        if 1800 <= y <= 2100:
            return f"{y:04d}"
    if strict:
        raise ValueError("Geçersiz çıkış tarihi formatı. Örn: 2022-02-25, 2026-11 veya 1965")
    return ""


def ensure_directories() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.COVERS_DIR.mkdir(parents=True, exist_ok=True)
    config.GIFS_DIR.mkdir(parents=True, exist_ok=True)
    config.PLUGINS_USER_DIR.mkdir(parents=True, exist_ok=True)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    ensure_directories()
    with DB_LOCK:
        conn = get_db()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    start_date TEXT DEFAULT '',
                    end_date TEXT DEFAULT '',
                    progress_current REAL DEFAULT 0,
                    progress_total REAL DEFAULT 0,
                    progress_unit TEXT DEFAULT '',
                    rating REAL DEFAULT 0,
                    platform_meta TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    cover_url TEXT DEFAULT '',
                    favorite INTEGER DEFAULT 0,
                    external_id TEXT DEFAULT '',
                    source_url TEXT DEFAULT '',
                    tags TEXT DEFAULT '',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    synopsis TEXT DEFAULT '',
                    release_date TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_entries_category ON entries(category);
                CREATE INDEX IF NOT EXISTS idx_entries_status ON entries(status);
                CREATE INDEX IF NOT EXISTS idx_entries_end_date ON entries(end_date);

                CREATE TABLE IF NOT EXISTS tier_lists (
                    list_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    tiers_json TEXT NOT NULL,
                    placements_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS award_lists (
                    list_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    subtitle TEXT NOT NULL DEFAULT '',
                    awards_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    setting_key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entry_id INTEGER NOT NULL,
                    season INTEGER NOT NULL DEFAULT 1,
                    episode_number INTEGER NOT NULL,
                    title TEXT DEFAULT '',
                    rating REAL DEFAULT 0,
                    watched INTEGER DEFAULT 0,
                    note TEXT DEFAULT '',
                    air_date TEXT DEFAULT '',
                    runtime INTEGER DEFAULT 0,
                    is_filler INTEGER DEFAULT 0,
                    is_recap INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    UNIQUE(entry_id, season, episode_number),
                    FOREIGN KEY(entry_id) REFERENCES entries(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_episodes_entry ON episodes(entry_id, season, episode_number);

                CREATE TABLE IF NOT EXISTS gifs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    gif_url TEXT NOT NULL,
                    source_url TEXT DEFAULT '',
                    tags TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    favorite INTEGER DEFAULT 0,
                    width INTEGER DEFAULT 0,
                    height INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_gifs_updated ON gifs(updated_at);

                CREATE TABLE IF NOT EXISTS calendar_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'game',
                    event_date TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'release',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    cover_url TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    linked_entry_id INTEGER DEFAULT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_calendar_events_date ON calendar_events(event_date);
                """
            )
            # Safe migrations for pre-existing databases
            entry_cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()}
            for col_name, col_def in (
                ("external_id", "TEXT DEFAULT ''"),
                ("source_url", "TEXT DEFAULT ''"),
                ("tags", "TEXT DEFAULT ''"),
                ("priority", "TEXT NOT NULL DEFAULT 'medium'"),
                ("synopsis", "TEXT DEFAULT ''"),
                ("release_date", "TEXT DEFAULT ''"),
            ):
                if col_name not in entry_cols:
                    conn.execute(f"ALTER TABLE entries ADD COLUMN {col_name} {col_def}")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_external_id ON entries(external_id)")

            cal_cols = {r[1] for r in conn.execute("PRAGMA table_info(calendar_events)").fetchall()}
            for col_name, col_def in (
                ("priority", "TEXT NOT NULL DEFAULT 'medium'"),
                ("cover_url", "TEXT DEFAULT ''"),
            ):
                if col_name not in cal_cols:
                    conn.execute(f"ALTER TABLE calendar_events ADD COLUMN {col_name} {col_def}")

            ep_cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes)").fetchall()}
            for col_name, col_def in (
                ("air_date", "TEXT DEFAULT ''"),
                ("runtime", "INTEGER DEFAULT 0"),
                ("is_filler", "INTEGER DEFAULT 0"),
                ("is_recap", "INTEGER DEFAULT 0"),
            ):
                if col_name not in ep_cols:
                    conn.execute(f"ALTER TABLE episodes ADD COLUMN {col_name} {col_def}")

            conn.commit()
        finally:
            conn.close()


# -------------------- Row Serializers & Sanitizers --------------------

def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())
    return {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "status": row["status"],
        "start_date": row["start_date"] or "",
        "end_date": row["end_date"] or "",
        "progress_current": row["progress_current"] if row["progress_current"] is not None else 0,
        "progress_total": row["progress_total"] if row["progress_total"] is not None else 0,
        "progress_unit": row["progress_unit"] or config.default_unit_for_category(row["category"]),
        "rating": row["rating"] if row["rating"] is not None else 0,
        "platform_meta": row["platform_meta"] or "",
        "notes": row["notes"] or "",
        "cover_url": row["cover_url"] or "",
        "favorite": bool(row["favorite"]),
        "external_id": (row["external_id"] or "") if "external_id" in keys else "",
        "source_url": (row["source_url"] or "") if "source_url" in keys else "",
        "tags": (row["tags"] or "") if "tags" in keys else "",
        "priority": (row["priority"] or "medium") if "priority" in keys else "medium",
        "synopsis": (row["synopsis"] or "") if "synopsis" in keys else "",
        "release_date": (row["release_date"] or "") if "release_date" in keys else "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def sanitize_entry_payload(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "title" in data:
        title = str(data.get("title", "")).strip()
        if not title:
            raise ValueError("İsim boş bırakılamaz.")
        out["title"] = title[:240]

    if not partial or "category" in data:
        category = str(data.get("category", "game")).strip()
        if category not in config.VALID_CATEGORIES:
            raise ValueError(f"Geçersiz kategori: {category}")
        out["category"] = category

    if not partial or "status" in data:
        status = str(data.get("status", "in_progress")).strip()
        if status not in config.VALID_STATUSES:
            raise ValueError(f"Geçersiz durum: {status}")
        out["status"] = status

    for date_field in ("start_date", "end_date"):
        if not partial or date_field in data:
            val = str(data.get(date_field, "") or "").strip()
            if val and not re.match(r"^\d{4}-\d{2}-\d{2}$", val):
                raise ValueError(f"Geçersiz tarih formatı ({date_field}): YYYY-AA-GG olmalı.")
            out[date_field] = val

    for num_field in ("progress_current", "progress_total", "rating"):
        if not partial or num_field in data:
            raw = data.get(num_field, 0)
            if raw in ("", None):
                val_num = 0.0
            else:
                try:
                    val_num = float(raw)
                except (TypeError, ValueError):
                    val_num = 0.0
            if num_field == "rating":
                val_num = max(0.0, min(10.0, round(val_num, 1)))
            else:
                val_num = max(0.0, round(val_num, 2))
            out[num_field] = val_num

    if not partial or "progress_unit" in data:
        unit = str(data.get("progress_unit", "") or "").strip()
        if not unit and "category" in out:
            unit = config.default_unit_for_category(out["category"])
        out["progress_unit"] = unit[:32]

    if not partial or "platform_meta" in data:
        out["platform_meta"] = str(data.get("platform_meta", "") or "").strip()[:160]

    if not partial or "notes" in data:
        out["notes"] = str(data.get("notes", "") or "").strip()[:8000]

    if not partial or "cover_url" in data:
        out["cover_url"] = str(data.get("cover_url", "") or "").strip()[:1200]

    if not partial or "favorite" in data:
        out["favorite"] = 1 if data.get("favorite") else 0

    if "external_id" in data:
        out["external_id"] = str(data.get("external_id", "") or "").strip()[:120]

    if not partial or "source_url" in data:
        surl = str(data.get("source_url", "") or "").strip()[:1200]
        if surl:
            parsed = urllib.parse.urlparse(surl)
            if parsed.scheme not in ("http", "https"):
                raise ValueError("Bağlantı http:// veya https:// ile başlamalı.")
        out["source_url"] = surl

    if not partial or "tags" in data:
        raw_tags = str(data.get("tags", "") or "").strip()
        out["tags"] = ", ".join(t.strip() for t in raw_tags.split(",") if t.strip())[:400]

    if not partial or "priority" in data:
        prio = str(data.get("priority", "medium") or "medium").strip().lower()
        out["priority"] = prio if prio in config.VALID_PRIORITIES else "medium"

    if not partial or "synopsis" in data:
        out["synopsis"] = str(data.get("synopsis", "") or "").strip()[:4000]

    if not partial or "release_date" in data:
        out["release_date"] = parse_flexible_release_date(data.get("release_date", ""), strict=True)

    return out


def episode_row_to_dict(r: sqlite3.Row) -> dict[str, Any]:
    keys = set(r.keys())
    return {
        "id": r["id"],
        "entry_id": r["entry_id"],
        "season": int(r["season"]),
        "episode_number": int(r["episode_number"]),
        "title": r["title"] or "",
        "rating": float(r["rating"]) if r["rating"] is not None else 0.0,
        "watched": bool(r["watched"]),
        "note": r["note"] or "",
        "air_date": (r["air_date"] or "") if "air_date" in keys else "",
        "runtime": int(r["runtime"] or 0) if "runtime" in keys else 0,
        "is_filler": bool(r["is_filler"]) if "is_filler" in keys else False,
        "is_recap": bool(r["is_recap"]) if "is_recap" in keys else False,
        "updated_at": r["updated_at"],
    }


def calendar_event_row_to_dict(r: sqlite3.Row) -> dict[str, Any]:
    keys = set(r.keys())
    return {
        "id": r["id"],
        "title": r["title"],
        "category": r["category"],
        "event_date": r["event_date"],
        "event_type": r["event_type"] or "release",
        "priority": (r["priority"] or "medium") if "priority" in keys else "medium",
        "cover_url": (r["cover_url"] or "") if "cover_url" in keys else "",
        "notes": r["notes"] or "",
        "linked_entry_id": r["linked_entry_id"],
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def sanitize_calendar_event_payload(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "title" in data:
        title = str(data.get("title", "") or "").strip()
        if not title:
            raise ValueError("Etkinlik / çıkış adı boş bırakılamaz.")
        out["title"] = title[:200]
    if not partial or "category" in data:
        cat = str(data.get("category", "game") or "game").strip()
        if cat not in config.VALID_CATEGORIES:
            raise ValueError(f"Geçersiz kategori: {cat}")
        out["category"] = cat
    if not partial or "event_date" in data:
        dt = parse_flexible_date(data.get("event_date"))
        if not dt:
            raise ValueError("Geçerli bir tarih seçin (YYYY-AA-GG).")
        out["event_date"] = dt
    if not partial or "event_type" in data:
        et = str(data.get("event_type", "release") or "release").strip()
        if et not in ("release", "reminder", "custom"):
            et = "release"
        out["event_type"] = et
    if not partial or "priority" in data:
        prio = str(data.get("priority", "medium") or "medium").strip().lower()
        out["priority"] = prio if prio in config.VALID_PRIORITIES else "medium"
    if not partial or "cover_url" in data:
        out["cover_url"] = str(data.get("cover_url", "") or "").strip()[:1200]
    if not partial or "notes" in data:
        out["notes"] = str(data.get("notes", "") or "").strip()[:2000]
    if "linked_entry_id" in data:
        raw_lid = data.get("linked_entry_id")
        out["linked_entry_id"] = int(raw_lid) if isinstance(raw_lid, int) else None
    return out


def gif_row_to_dict(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"],
        "title": r["title"],
        "gif_url": r["gif_url"],
        "source_url": r["source_url"] or "",
        "tags": r["tags"] or "",
        "notes": r["notes"] or "",
        "favorite": bool(r["favorite"]),
        "width": int(r["width"] or 0),
        "height": int(r["height"] or 0),
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def sanitize_gif_payload(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "title" in data:
        title = str(data.get("title", "") or "").strip()
        if not title:
            raise ValueError("GIF için bir isim girin.")
        out["title"] = title[:160]
    if not partial or "gif_url" in data:
        gurl = str(data.get("gif_url", "") or "").strip()
        if not gurl:
            raise ValueError("GIF dosyası veya adresi gerekli.")
        out["gif_url"] = gurl[:1200]
    if not partial or "source_url" in data:
        surl = str(data.get("source_url", "") or "").strip()[:1200]
        if surl:
            parsed = urllib.parse.urlparse(surl)
            if parsed.scheme not in ("http", "https"):
                raise ValueError("Kaynak URL http:// veya https:// ile başlamalı.")
        out["source_url"] = surl
    if not partial or "tags" in data:
        raw_tags = str(data.get("tags", "") or "").strip()
        out["tags"] = ", ".join(t.strip() for t in raw_tags.split(",") if t.strip())[:400]
    if not partial or "notes" in data:
        out["notes"] = str(data.get("notes", "") or "").strip()[:2000]
    if not partial or "favorite" in data:
        out["favorite"] = 1 if data.get("favorite") else 0
    for dim in ("width", "height"):
        if dim in data:
            try:
                out[dim] = max(0, int(data.get(dim) or 0))
            except (TypeError, ValueError):
                out[dim] = 0
    return out


def sanitize_search_engines(raw_map: Any) -> dict[str, list[dict[str, str]]]:
    if not isinstance(raw_map, dict):
        raise ValueError("Geçersiz arama motoru yapılandırması.")
    cleaned: dict[str, list[dict[str, str]]] = {}
    for cat in config.VALID_CATEGORIES:
        items = raw_map.get(cat)
        if items is None:
            cleaned[cat] = [dict(x) for x in config.DEFAULT_SEARCH_ENGINES[cat]]
            continue
        if not isinstance(items, list):
            raise ValueError(f"{cat} için liste bekleniyor.")
        cat_list: list[dict[str, str]] = []
        for idx, item in enumerate(items[:20]):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()[:60]
            url = str(item.get("url") or "").strip()[:500]
            if not url:
                continue
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError(f"Geçersiz arama URL'si: {url} (http:// veya https:// ile başlamalı)")
            if not name:
                name = parsed.netloc.removeprefix("www.")
            sid = str(item.get("id") or f"se_{cat}_{idx}_{int(time.time())}").strip()[:64]
            cat_list.append({"id": sid, "name": name, "url": url})
        cleaned[cat] = cat_list
    return cleaned


def sanitize_widget_config(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Geçersiz widget yapılandırması.")
    cfg = dict(config.DEFAULT_WIDGET_CONFIG)
    tab = str(raw.get("default_tab", cfg["default_tab"])).strip()
    if tab in ("progress", "backlog", "calendar", "releases", "summary"):
        cfg["default_tab"] = tab
    cats = raw.get("categories")
    if isinstance(cats, list):
        valid_cats = [str(c) for c in cats if str(c) in config.VALID_CATEGORIES]
        cfg["categories"] = valid_cats if valid_cats else list(config.DEFAULT_WIDGET_CONFIG["categories"])
    density = str(raw.get("density", cfg["density"])).strip()
    if density in ("poster", "compact"):
        cfg["density"] = density
    cfg["always_on_top"] = bool(raw.get("always_on_top", cfg["always_on_top"]))
    cfg["locked"] = bool(raw.get("locked", cfg["locked"]))
    try:
        cfg["opacity"] = round(max(0.55, min(1.0, float(raw.get("opacity", cfg["opacity"])))), 2)
    except (TypeError, ValueError):
        pass
    try:
        cfg["max_items"] = max(3, min(100, int(raw.get("max_items", cfg["max_items"]))))
    except (TypeError, ValueError):
        pass
    cfg["show_search_btn"] = bool(raw.get("show_search_btn", cfg["show_search_btn"]))
    cfg["show_progress_bar"] = bool(raw.get("show_progress_bar", cfg["show_progress_bar"]))
    cfg["hide_tabs"] = bool(raw.get("hide_tabs", cfg["hide_tabs"]))
    rscope = str(raw.get("releases_scope", cfg["releases_scope"])).strip()
    if rscope in ("month", "upcoming"):
        cfg["releases_scope"] = rscope
    cfg["releases_hype_only"] = bool(raw.get("releases_hype_only", cfg["releases_hype_only"]))
    for dim, lo, hi in (("width", 300, 760), ("height", 360, 1080)):
        try:
            cfg[dim] = max(lo, min(hi, int(raw.get(dim, cfg[dim]))))
        except (TypeError, ValueError):
            pass
    for pos in ("x", "y"):
        val = raw.get(pos)
        if val is None or val == "":
            cfg[pos] = None
        else:
            try:
                cfg[pos] = int(val)
            except (TypeError, ValueError):
                cfg[pos] = None
    try:
        cfg["auto_refresh_sec"] = max(0, min(300, int(raw.get("auto_refresh_sec", cfg["auto_refresh_sec"]))))
    except (TypeError, ValueError):
        pass
    return cfg


def sanitize_episode_settings(raw: Any) -> dict[str, Any]:
    cfg = dict(config.DEFAULT_EPISODE_SETTINGS)
    if not isinstance(raw, dict):
        return cfg
    cfg["fetch_titles"] = bool(raw.get("fetch_titles", cfg["fetch_titles"]))
    cfg["fetch_dates_runtime"] = bool(raw.get("fetch_dates_runtime", cfg["fetch_dates_runtime"]))
    cfg["fetch_filler"] = bool(raw.get("fetch_filler", cfg["fetch_filler"]))
    cfg["tmdb_api_key"] = str(raw.get("tmdb_api_key") or "").strip()[:400]
    lang = str(raw.get("tmdb_language") or "tr-TR").strip()
    cfg["tmdb_language"] = lang if lang in ("tr-TR", "en-US", "ja-JP") else "tr-TR"
    return cfg


def load_episode_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute(
        "SELECT value_json FROM settings WHERE setting_key = 'episode_settings'"
    ).fetchone()
    if not row:
        return dict(config.DEFAULT_EPISODE_SETTINGS)
    try:
        return sanitize_episode_settings(json.loads(row["value_json"]))
    except Exception:
        return dict(config.DEFAULT_EPISODE_SETTINGS)


def sanitize_cover_settings(raw: Any) -> dict[str, Any]:
    cfg = dict(config.DEFAULT_COVER_SETTINGS)
    if not isinstance(raw, dict):
        return cfg
    cfg["steamgriddb_api_key"] = str(raw.get("steamgriddb_api_key") or "").strip()[:300]
    return cfg


def load_cover_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute(
        "SELECT value_json FROM settings WHERE setting_key = 'cover_settings'"
    ).fetchone()
    if not row:
        return dict(config.DEFAULT_COVER_SETTINGS)
    try:
        return sanitize_cover_settings(json.loads(row["value_json"]))
    except Exception:
        return dict(config.DEFAULT_COVER_SETTINGS)


def _clean_browser_id(val: Any, default: str) -> str:
    s = str(val or "").strip().lower()
    if not s:
        return default
    if re.fullmatch(r"[a-z0-9_-]{1,32}", s):
        return s
    return default


def sanitize_browser_settings(raw: Any) -> dict[str, Any]:
    cfg = dict(config.DEFAULT_BROWSER_SETTINGS)
    if not isinstance(raw, dict):
        return cfg
    eng = str(raw.get("app_window_engine") or cfg["app_window_engine"]).strip().lower()
    cfg["app_window_engine"] = eng if eng in ("auto", "chromium", "webview", "browser") else "auto"
    cfg["app_browser"] = _clean_browser_id(raw.get("app_browser"), "auto")
    cfg["external_browser"] = _clean_browser_id(raw.get("external_browser"), "system")
    oauth_raw = _clean_browser_id(raw.get("oauth_browser"), "system")
    # Eski "auto" (izole pencere) varsayılanını reCAPTCHA döngüsünü önlemek için normal sistem tarayıcısına geçir
    cfg["oauth_browser"] = "system" if oauth_raw == "auto" else oauth_raw
    return cfg


def load_browser_settings(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    if conn is None:
        with DB_LOCK:
            c = get_db()
            try:
                return load_browser_settings(c)
            finally:
                c.close()
    row = conn.execute(
        "SELECT value_json FROM settings WHERE setting_key = 'browser_settings'"
    ).fetchone()
    if not row:
        return dict(config.DEFAULT_BROWSER_SETTINGS)
    try:
        return sanitize_browser_settings(json.loads(row["value_json"]))
    except Exception:
        return dict(config.DEFAULT_BROWSER_SETTINGS)
