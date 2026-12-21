#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Medya Günlüğü — Yerel Oyun, Film, Dizi, Anime, Manga ve Kitap Takip Uygulaması
Sıfır dış bağımlılık: Python 3.12 + SQLite3 + Modern Yerel Arayüz
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import gzip
import hashlib
import json
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

APP_NAME = "Medya Günlüğü"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 47821

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
COVERS_DIR = DATA_DIR / "covers"
GIFS_DIR = DATA_DIR / "gifs"
DB_PATH = DATA_DIR / "media_tracker.db"

VALID_CATEGORIES = {"game", "movie", "series", "anime", "manga", "book", "youtube"}
VALID_STATUSES = {"in_progress", "completed", "planned", "on_hold", "dropped"}
DEFAULT_TIERS = [
    {"id": "S", "label": "S", "color": "#ff595e"},
    {"id": "A", "label": "A", "color": "#ff924c"},
    {"id": "B", "label": "B", "color": "#ffca3a"},
    {"id": "C", "label": "C", "color": "#8ac926"},
    {"id": "D", "label": "D", "color": "#1982c4"},
    {"id": "F", "label": "F", "color": "#8b5cf6"},
]

DEFAULT_SEARCH_ENGINES = {
    "game": [
        {"id": "se_hltb", "name": "HowLongToBeat", "url": "https://howlongtobeat.com/?q=%s"},
        {"id": "se_steam", "name": "Steam", "url": "https://store.steampowered.com/search/?term=%s"},
        {"id": "se_backloggd", "name": "Backloggd", "url": "https://www.backloggd.com/search/games/%s"},
    ],
    "movie": [
        {"id": "se_letterboxd", "name": "Letterboxd", "url": "https://letterboxd.com/search/%s/"},
        {"id": "se_imdb_m", "name": "IMDb", "url": "https://www.imdb.com/find/?q=%s&s=tt&ttype=ft"},
    ],
    "series": [
        {"id": "se_imdb_s", "name": "IMDb", "url": "https://www.imdb.com/find/?q=%s&s=tt&ttype=tv"},
        {"id": "se_tvmaze", "name": "TVMaze", "url": "https://www.tvmaze.com/search?q=%s"},
    ],
    "anime": [
        {"id": "se_anilist_a", "name": "AniList", "url": "https://anilist.co/search/anime?search=%s"},
        {"id": "se_mal_a", "name": "MyAnimeList", "url": "https://myanimelist.net/anime.php?q=%s"},
    ],
    "manga": [
        {"id": "se_mangadex", "name": "MangaDex", "url": "https://mangadex.org/titles?q=%s"},
        {"id": "se_anilist_m", "name": "AniList", "url": "https://anilist.co/search/manga?search=%s"},
        {"id": "se_mal_m", "name": "MyAnimeList", "url": "https://myanimelist.net/manga.php?q=%s"},
    ],
    "book": [
        {"id": "se_1000kitap", "name": "1000Kitap", "url": "https://1000kitap.com/ara?q=%s"},
        {"id": "se_goodreads", "name": "Goodreads", "url": "https://www.goodreads.com/search?q=%s"},
    ],
    "youtube": [
        {"id": "se_youtube", "name": "YouTube", "url": "https://www.youtube.com/results?search_query=%s"},
    ],
}

DEFAULT_WIDGET_CONFIG = {
    "default_tab": "progress",  # progress | backlog | summary
    "categories": ["game", "movie", "series", "anime", "manga", "book"],
    "density": "poster",        # poster | compact
    "always_on_top": False,
    "locked": False,
    "opacity": 0.96,
    "max_items": 12,
    "show_search_btn": True,
    "show_progress_bar": True,
    "width": 390,
    "height": 600,
    "x": None,
    "y": None,
    "auto_refresh_sec": 10,
}

DEFAULT_EPISODE_SETTINGS = {
    "fetch_titles": True,
    "fetch_dates_runtime": True,
    "fetch_filler": True,
    "tmdb_api_key": "",
    "tmdb_language": "tr-TR",
}

DB_LOCK = threading.Lock()
SERVER_REF: dict[str, Any] = {"httpd": None}


def ensure_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    GIFS_DIR.mkdir(parents=True, exist_ok=True)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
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
                """
            )
            # Safe schema migration for existing DBs: add external_id, source_url, tags columns if missing
            cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()}
            if "external_id" not in cols:
                conn.execute("ALTER TABLE entries ADD COLUMN external_id TEXT DEFAULT ''")
            if "source_url" not in cols:
                conn.execute("ALTER TABLE entries ADD COLUMN source_url TEXT DEFAULT ''")
            if "tags" not in cols:
                conn.execute("ALTER TABLE entries ADD COLUMN tags TEXT DEFAULT ''")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_external_id ON entries(external_id)")

            conn.executescript(
                """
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
                """
            )

            conn.executescript(
                """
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
                """
            )
            # Safe migration for existing episodes tables
            ep_cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes)").fetchall()}
            if "air_date" not in ep_cols:
                conn.execute("ALTER TABLE episodes ADD COLUMN air_date TEXT DEFAULT ''")
            if "runtime" not in ep_cols:
                conn.execute("ALTER TABLE episodes ADD COLUMN runtime INTEGER DEFAULT 0")
            if "is_filler" not in ep_cols:
                conn.execute("ALTER TABLE episodes ADD COLUMN is_filler INTEGER DEFAULT 0")
            if "is_recap" not in ep_cols:
                conn.execute("ALTER TABLE episodes ADD COLUMN is_recap INTEGER DEFAULT 0")
            conn.commit()
        finally:
            conn.close()


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def default_unit_for_category(category: str) -> str:
    return {
        "game": "saat",
        "movie": "dk",
        "series": "bölüm",
        "anime": "bölüm",
        "manga": "bölüm",
        "book": "sayfa",
        "youtube": "dk",
    }.get(category, "birim")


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
        "progress_unit": row["progress_unit"] or default_unit_for_category(row["category"]),
        "rating": row["rating"] if row["rating"] is not None else 0,
        "platform_meta": row["platform_meta"] or "",
        "notes": row["notes"] or "",
        "cover_url": row["cover_url"] or "",
        "favorite": bool(row["favorite"]),
        "external_id": (row["external_id"] or "") if "external_id" in keys else "",
        "source_url": (row["source_url"] or "") if "source_url" in keys else "",
        "tags": (row["tags"] or "") if "tags" in keys else "",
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
        if category not in VALID_CATEGORIES:
            raise ValueError(f"Geçersiz kategori: {category}")
        out["category"] = category

    if not partial or "status" in data:
        status = str(data.get("status", "in_progress")).strip()
        if status not in VALID_STATUSES:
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
            unit = default_unit_for_category(out["category"])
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
        cleaned_tags = ", ".join(t.strip() for t in raw_tags.split(",") if t.strip())
        out["tags"] = cleaned_tags[:400]

    return out


def fetch_url_bytes(url: str, timeout: float = 8.0) -> tuple[bytes, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Sadece http/https URL desteklenir.")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MedyaGunlugu/1.0",
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "application/octet-stream").split(";")[0].strip()
        data = resp.read(12 * 1024 * 1024)  # max 12 MB
        return data, ctype


def save_cover_bytes(raw: bytes, ext: str = ".jpg") -> str:
    ensure_directories()
    if len(raw) > 10 * 1024 * 1024:
        raise ValueError("Görsel 10 MB'tan büyük olamaz.")
    ext = ext.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        ext = ".jpg"
    digest = hashlib.sha256(raw).hexdigest()[:18]
    filename = f"cover_{digest}{ext}"
    target = COVERS_DIR / filename
    if not target.exists():
        target.write_bytes(raw)
    return f"/api/covers/{filename}"


def get_image_dimensions(raw: bytes) -> tuple[int, int] | None:
    """Saf Python ile PNG, JPEG, WEBP ve GIF görsellerinin (genişlik, yükseklik) boyutunu okur."""
    n = len(raw)
    if n < 10:
        return None
    # PNG
    if n >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        return (w, h) if w > 0 and h > 0 else None
    # GIF
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", raw[6:10])
        return (w, h) if w > 0 and h > 0 else None
    # WEBP
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and n >= 30:
        chunk = raw[12:16]
        if chunk == b"VP8X" and n >= 30:
            w = 1 + int.from_bytes(raw[24:27], "little")
            h = 1 + int.from_bytes(raw[27:30], "little")
            return (w, h)
        if chunk == b"VP8 " and n >= 30 and raw[23:26] == b"\x9d\x01\x2a":
            w = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
            return (w, h) if w > 0 and h > 0 else None
        if chunk == b"VP8L" and n >= 25 and raw[20] == 0x2F:
            bits = struct.unpack("<I", raw[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return (w, h)
    # JPEG
    if raw[:2] == b"\xff\xd8":
        pos = 2
        while pos + 9 < n:
            if raw[pos] != 0xFF:
                pos += 1
                continue
            while pos < n and raw[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if pos + 2 > n:
                break
            seg_len = struct.unpack(">H", raw[pos:pos + 2])[0]
            if seg_len < 2 or pos + seg_len > n:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if pos + 7 <= n:
                    h, w = struct.unpack(">HH", raw[pos + 3:pos + 7])
                    return (w, h) if w > 0 and h > 0 else None
            pos += seg_len
    return None


def classify_orientation(w: int, h: int) -> str:
    if h >= w * 1.05:
        return "vertical"
    if w >= h * 1.15:
        return "horizontal"
    return "square"


def infer_image_ext(url: str, ctype: str) -> str | None:
    ext = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(ctype.lower())
    if ext:
        return ext
    if not ctype.lower().startswith("image/"):
        path_ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if path_ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            return ".jpg" if path_ext == ".jpeg" else path_ext
        return None
    return ".jpg"


def fetch_cover_candidate(url: str, timeout: float = 6.0) -> dict[str, Any]:
    raw, ctype = fetch_url_bytes(url, timeout=timeout)
    ext = infer_image_ext(url, ctype)
    if not ext:
        raise ValueError("URL geçerli bir görsel döndürmedi.")
    dims = get_image_dimensions(raw)
    if dims:
        w, h = dims
        # Reject tiny 1x1 / placeholder images (e.g. Open Library empty cover)
        if w < 60 or h < 60:
            raise ValueError("Görsel çok küçük veya boş yer tutucu.")
        orientation = classify_orientation(w, h)
    else:
        w, h, orientation = 0, 0, "unknown"
    return {"raw": raw, "ext": ext, "width": w, "height": h, "orientation": orientation, "url": url}


def save_gif_bytes(raw: bytes, ext: str = ".gif") -> tuple[str, int, int]:
    ensure_directories()
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError("GIF dosyası 25 MB'tan büyük olamaz.")
    ext = ext.lower()
    if ext not in (".gif", ".webp", ".png", ".jpg", ".jpeg"):
        ext = ".gif"
    dims = get_image_dimensions(raw)
    w, h = dims if dims else (0, 0)
    digest = hashlib.sha256(raw).hexdigest()[:18]
    filename = f"gif_{digest}{ext}"
    target = GIFS_DIR / filename
    if not target.exists():
        target.write_bytes(raw)
    return f"/api/gifs/file/{filename}", w, h


def cache_remote_gif(url: str) -> tuple[str, int, int, str]:
    """Doğrudan GIF/WebP URL'sini veya Tenor/Giphy sayfa linkini yerel data/gifs/ klasörüne önbellekler."""
    target_url = url.strip()
    parsed = urllib.parse.urlparse(target_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Geçerli bir http/https GIF adresi girin.")

    raw, ctype = fetch_url_bytes(target_url, timeout=10.0)
    ctype_low = ctype.lower()

    # If user pasted a Tenor/Giphy HTML page URL instead of direct .gif, extract og:image or media .gif URL
    if ctype_low.startswith("text/html"):
        html_text = raw.decode("utf-8", errors="replace")
        m_og = re.search(
            r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            html_text,
            flags=re.I,
        ) or re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
            html_text,
            flags=re.I,
        )
        gif_match = re.search(r'https?://[^\s"\'<>]+\.gif(?:\?[^\s"\'<>]*)?', html_text, flags=re.I)
        extracted = (gif_match.group(0) if gif_match else (m_og.group(1) if m_og else "")).replace("&amp;", "&")
        if not extracted:
            raise ValueError("Bu sayfadan GIF dosyası çıkarılamadı. Doğrudan .gif linki yapıştırabilir veya PC'den yükleyebilirsin.")
        raw, ctype = fetch_url_bytes(extracted, timeout=10.0)
        ctype_low = ctype.lower()
        target_url = extracted

    ext = infer_image_ext(target_url, ctype_low)
    if not ext:
        raise ValueError("URL geçerli bir GIF/görsel döndürmedi.")
    local_url, w, h = save_gif_bytes(raw, ext)
    return local_url, w, h, target_url


def extract_youtube_id(url: str) -> str:
    s = str(url or "").strip()
    if re.match(r"^[A-Za-z0-9_-]{11}$", s):
        return s
    parsed = urllib.parse.urlparse(s)
    host = (parsed.netloc or "").lower().removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
        return vid if re.match(r"^[A-Za-z0-9_-]{11}$", vid) else ""
    if host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        qs = urllib.parse.parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            vid = qs["v"][0]
            if re.match(r"^[A-Za-z0-9_-]{11}$", vid):
                return vid
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
            vid = parts[1]
            if re.match(r"^[A-Za-z0-9_-]{11}$", vid):
                return vid
    return ""


def resolve_youtube_video(url: str) -> dict[str, Any]:
    """API key gerekmeden YouTube oEmbed + HD thumbnail önbellekleme ile video bilgilerini çeker."""
    vid = extract_youtube_id(url)
    if not vid:
        raise ValueError("Geçerli bir YouTube video linki girin (youtube.com/watch?v=... veya youtu.be/...).")

    canonical_url = f"https://www.youtube.com/watch?v={vid}"
    title = ""
    channel = ""
    oembed_thumb = ""

    try:
        oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(canonical_url, safe='')}&format=json"
        raw, _ = fetch_url_bytes(oembed_url, timeout=8.0)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        title = str(data.get("title") or "").strip()[:240]
        channel = str(data.get("author_name") or "").strip()[:160]
        oembed_thumb = str(data.get("thumbnail_url") or "").strip()
    except Exception:
        pass

    # Prefer sharp 16:9 HD thumbnail and cache locally so it survives even if video is deleted later
    thumb_candidates = [
        f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
        f"https://i.ytimg.com/vi/{vid}/sddefault.jpg",
        f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    ]
    if oembed_thumb and oembed_thumb not in thumb_candidates:
        thumb_candidates.append(oembed_thumb)

    local_cover = ""
    for cand in thumb_candidates:
        try:
            info = fetch_cover_candidate(cand, timeout=6.0)
            # YouTube returns a 120x90 gray placeholder when maxresdefault doesn't exist
            if info["width"] <= 120 and info["height"] <= 90:
                continue
            local_cover = save_cover_bytes(info["raw"], info["ext"])
            break
        except Exception:
            continue

    return {
        "video_id": vid,
        "source_url": canonical_url,
        "title": title,
        "platform_meta": channel,
        "cover_url": local_cover or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        "cached": bool(local_cover),
        "external_id": f"yt:{vid}",
    }


def cache_remote_cover(url: str) -> str:
    info = fetch_cover_candidate(url, timeout=8.0)
    return save_cover_bytes(info["raw"], info["ext"])


def _url_exists_quick(url: str, timeout: float = 2.2) -> bool:
    try:
        req = urllib.request.Request(
            url,
            method="HEAD",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MedyaGunlugu/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            return resp.status == 200 and (not ctype or ctype.startswith("image/"))
    except Exception:
        return False


def _search_wikipedia_vertical_covers(query: str, suffix: str, limit: int = 6) -> list[dict[str, Any]]:
    """Wikipedia pageimages API üzerinden dikey kapak/afiş görselleri arar (ücretsiz, API anahtarsız)."""
    try:
        term = f"{query} {suffix}".strip()
        qs = urllib.parse.urlencode(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": term,
                "gsrlimit": str(limit),
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": "600",
                "format": "json",
            }
        )
        raw, _ = fetch_url_bytes(f"https://en.wikipedia.org/w/api.php?{qs}", timeout=4.5)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        pages = payload.get("query", {}).get("pages", {}) or {}
        found: list[dict[str, Any]] = []
        for page in sorted(pages.values(), key=lambda p: p.get("index", 999)):
            thumb = page.get("thumbnail") or {}
            src = thumb.get("source") or ""
            w = int(thumb.get("width") or 0)
            h = int(thumb.get("height") or 0)
            if not src or w < 120 or h < 140:
                continue
            # Strictly keep vertical (or near-vertical) box art / posters
            if h >= w * 1.05:
                clean_title = re.sub(r"\s*\((video game|film|TV series|novel|book).*?\)$", "", page.get("title") or "", flags=re.I)
                found.append(
                    {
                        "title": clean_title.strip() or page.get("title") or "",
                        "cover_url": src,
                        "width": w,
                        "height": h,
                        "orientation": "vertical",
                    }
                )
        return found
    except Exception:
        return []


def _norm_title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def _parse_mal_date(raw: Any) -> str:
    """MAL tarih formatlarını (YYYY-MM-DD, MM-DD-YY vb.) güvenli YYYY-MM-DD formatına çevirir."""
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
        # MAL default short date is MM-DD-YY
        mo, d = (a, b) if 1 <= a <= 12 and 1 <= b <= 31 else ((b, a) if 1 <= b <= 12 and 1 <= a <= 31 else (0, 0))
        if mo and d:
            return f"{year:04d}-{mo:02d}-{d:02d}"
    return ""


def _map_mal_status(raw_status: Any) -> str:
    s = str(raw_status or "").strip().lower()
    mapping = {
        "1": "in_progress",
        "watching": "in_progress",
        "reading": "in_progress",
        "2": "completed",
        "completed": "completed",
        "3": "on_hold",
        "on-hold": "on_hold",
        "on hold": "on_hold",
        "4": "dropped",
        "dropped": "dropped",
        "6": "planned",
        "plan to watch": "planned",
        "plan to read": "planned",
    }
    return mapping.get(s, "planned")


def parse_mal_xml_bytes(raw_bytes: bytes) -> tuple[str, list[dict[str, Any]]]:
    """Resmi MAL .xml veya .xml.gz export dosyasını ayrıştırır (sıfır dış bağımlılık)."""
    if len(raw_bytes) > 25 * 1024 * 1024:
        raise ValueError("Dosya 25 MB'tan büyük olamaz.")
    xml_bytes = raw_bytes
    if raw_bytes[:2] == b"\x1f\x8b":
        try:
            xml_bytes = gzip.decompress(raw_bytes)
        except Exception as exc:
            raise ValueError("Gzip (.xml.gz) dosyası açılamadı.") from exc
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError("Geçerli bir MyAnimeList XML dosyası değil.") from exc

    items: list[dict[str, Any]] = []
    anime_nodes = root.findall(".//anime")
    manga_nodes = root.findall(".//manga")

    def _txt(node: ET.Element, tag: str) -> str:
        el = node.find(tag)
        return (el.text or "").strip() if el is not None else ""

    def _num(node: ET.Element, tag: str) -> float:
        raw = _txt(node, tag)
        try:
            return max(0.0, float(raw))
        except ValueError:
            return 0.0

    if anime_nodes:
        media_type = "anime"
        for node in anime_nodes:
            title = _txt(node, "series_title")
            if not title:
                continue
            mal_id = _txt(node, "series_animedb_id")
            items.append(
                {
                    "title": title,
                    "category": "anime",
                    "status": _map_mal_status(_txt(node, "my_status")),
                    "start_date": _parse_mal_date(_txt(node, "my_start_date")),
                    "end_date": _parse_mal_date(_txt(node, "my_finish_date")),
                    "progress_current": _num(node, "my_watched_episodes"),
                    "progress_total": _num(node, "series_episodes"),
                    "progress_unit": "bölüm",
                    "rating": min(10.0, _num(node, "my_score")),
                    "platform_meta": _txt(node, "series_type") or "MyAnimeList",
                    "notes": _txt(node, "my_comments"),
                    "cover_url": "",
                    "external_id": f"mal:anime:{mal_id}" if mal_id else "",
                }
            )
        return media_type, items

    if manga_nodes:
        media_type = "manga"
        for node in manga_nodes:
            title = _txt(node, "manga_title")
            if not title:
                continue
            mal_id = _txt(node, "manga_mangadb_id")
            items.append(
                {
                    "title": title,
                    "category": "manga",
                    "status": _map_mal_status(_txt(node, "my_status")),
                    "start_date": _parse_mal_date(_txt(node, "my_start_date")),
                    "end_date": _parse_mal_date(_txt(node, "my_finish_date")),
                    "progress_current": _num(node, "my_read_chapters"),
                    "progress_total": _num(node, "manga_chapters"),
                    "progress_unit": "bölüm",
                    "rating": min(10.0, _num(node, "my_score")),
                    "platform_meta": _txt(node, "manga_type") or "MyAnimeList",
                    "notes": _txt(node, "my_comments"),
                    "cover_url": "",
                    "external_id": f"mal:manga:{mal_id}" if mal_id else "",
                }
            )
        return media_type, items

    raise ValueError("XML içinde <anime> veya <manga> kaydı bulunamadı.")


def fetch_mal_public_list(username: str, media_type: str) -> list[dict[str, Any]]:
    """Herkese açık (Public) MAL Anime/Manga listesini API key olmadan sayfalayarak çeker."""
    user = username.strip()
    if not re.match(r"^[A-Za-z0-9_-]{2,32}$", user):
        raise ValueError("Geçersiz MAL kullanıcı adı (sadece harf, rakam, _ ve - kullanılabilir).")
    if media_type not in ("anime", "manga"):
        raise ValueError("Geçersiz liste türü.")

    list_slug = "animelist" if media_type == "anime" else "mangalist"
    items: list[dict[str, Any]] = []
    offset = 0
    max_pages = 20  # up to 6,000 items

    for page_idx in range(max_pages):
        url = f"https://myanimelist.net/{list_slug}/{urllib.parse.quote(user)}/load.json?offset={offset}&status=7"
        try:
            raw, _ = fetch_url_bytes(url, timeout=10.0)
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 403, 404):
                raise ValueError(
                    f"'{user}' için {media_type} listesine erişilemedi (kullanıcı bulunamadı veya liste Gizli/Private). "
                    "Gizli listeler için MAL Export (.xml.gz) yüklemeyi kullanabilirsin."
                ) from exc
            raise ValueError(f"MyAnimeList geçici hata verdi (HTTP {exc.code}).") from exc

        try:
            batch = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise ValueError("MyAnimeList beklenmeyen bir yanıt döndürdü.") from exc

        if not isinstance(batch, list):
            if isinstance(batch, dict) and batch.get("errors"):
                raise ValueError("MAL listesi gizli (Private) veya erişilemiyor. .xml.gz aktarımını deneyebilirsin.")
            break
        if not batch:
            break

        for row in batch:
            if not isinstance(row, dict):
                continue
            if media_type == "anime":
                mal_id = str(row.get("anime_id") or "").strip()
                title = str(row.get("anime_title") or row.get("anime_title_eng") or "").strip()
                if not title:
                    continue
                img = str(row.get("anime_image_path") or "").strip()
                items.append(
                    {
                        "title": title,
                        "category": "anime",
                        "status": _map_mal_status(row.get("status")),
                        "start_date": _parse_mal_date(row.get("start_date_string")),
                        "end_date": _parse_mal_date(row.get("finish_date_string")),
                        "progress_current": float(row.get("num_watched_episodes") or 0),
                        "progress_total": float(row.get("anime_num_episodes") or 0),
                        "progress_unit": "bölüm",
                        "rating": min(10.0, float(row.get("score") or 0)),
                        "platform_meta": str(row.get("anime_media_type_string") or "MyAnimeList").strip(),
                        "notes": "",
                        "cover_url": img,
                        "external_id": f"mal:anime:{mal_id}" if mal_id else "",
                    }
                )
            else:
                mal_id = str(row.get("manga_id") or "").strip()
                title = str(row.get("manga_title") or row.get("manga_english") or "").strip()
                if not title:
                    continue
                img = str(row.get("manga_image_path") or "").strip()
                items.append(
                    {
                        "title": title,
                        "category": "manga",
                        "status": _map_mal_status(row.get("status")),
                        "start_date": _parse_mal_date(row.get("start_date_string")),
                        "end_date": _parse_mal_date(row.get("finish_date_string")),
                        "progress_current": float(row.get("num_read_chapters") or 0),
                        "progress_total": float(row.get("manga_num_chapters") or 0),
                        "progress_unit": "bölüm",
                        "rating": min(10.0, float(row.get("score") or 0)),
                        "platform_meta": str(row.get("manga_media_type_string") or "MyAnimeList").strip(),
                        "notes": "",
                        "cover_url": img,
                        "external_id": f"mal:manga:{mal_id}" if mal_id else "",
                    }
                )

        if len(batch) < 300:
            break
        offset += len(batch)
        if page_idx < max_pages - 1:
            time.sleep(0.35)

    return items


def _post_json_url(url: str, payload: dict[str, Any], timeout: float = 10.0) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MedyaGunlugu/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(8 * 1024 * 1024)
        return json.loads(raw.decode("utf-8", errors="replace"))


def _fetch_tvmaze_episodes(query: str, timeout: float = 12.0) -> list[dict[str, Any]]:
    encoded = urllib.parse.quote(query)
    eps: list[dict[str, Any]] = []
    try:
        raw, _ = fetch_url_bytes(
            f"https://api.tvmaze.com/singlesearch/shows?q={encoded}&embed=episodes",
            timeout=timeout,
        )
        data = json.loads(raw.decode("utf-8", errors="replace"))
        eps = (data.get("_embedded") or {}).get("episodes") or []
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Fallback to fuzzy search + /shows/{id}/episodes
            raw_s, _ = fetch_url_bytes(f"https://api.tvmaze.com/search/shows?q={encoded}", timeout=timeout)
            hits = json.loads(raw_s.decode("utf-8", errors="replace"))
            if hits and isinstance(hits, list):
                show_id = (hits[0].get("show") or {}).get("id")
                if show_id:
                    raw_e, _ = fetch_url_bytes(f"https://api.tvmaze.com/shows/{show_id}/episodes", timeout=timeout)
                    eps = json.loads(raw_e.decode("utf-8", errors="replace")) or []
        else:
            raise

    out: list[dict[str, Any]] = []
    for ep in eps:
        season = int(ep.get("season") or 1)
        number = ep.get("number")
        if number is None:
            continue
        air = _parse_mal_date(ep.get("airdate"))
        try:
            rt = max(0, int(ep.get("runtime") or 0))
        except (TypeError, ValueError):
            rt = 0
        out.append(
            {
                "season": max(1, season),
                "episode_number": max(1, int(number)),
                "title": str(ep.get("name") or "").strip()[:160],
                "air_date": air,
                "runtime": rt,
                "is_filler": False,
                "is_recap": False,
            }
        )
    return out


def _fetch_tmdb_json(path: str, api_key: str, params: dict[str, str] | None = None, timeout: float = 9.0) -> dict[str, Any]:
    key = api_key.strip()
    q = dict(params or {})
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MedyaGunlugu/1.0",
    }
    # Support both TMDB v3 API Key and v4 Bearer Read Access Token
    if len(key) > 60 and "." in key:
        headers["Authorization"] = f"Bearer {key}"
    else:
        q["api_key"] = key
    url = f"https://api.themoviedb.org/3{path}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(8 * 1024 * 1024).decode("utf-8", errors="replace"))


def _fetch_tmdb_episodes(title: str, api_key: str, language: str = "tr-TR") -> list[dict[str, Any]]:
    """Opsiyonel TMDB API Key ile Türkçe/İngilizce sezon, bölüm adı, yayın tarihi ve süre çeker."""
    if not api_key.strip():
        return []
    search = _fetch_tmdb_json("/search/tv", api_key, {"query": title, "language": language})
    results = search.get("results") or []
    if not results:
        return []
    tv_id = results[0].get("id")
    if not tv_id:
        return []

    details = _fetch_tmdb_json(f"/tv/{tv_id}", api_key, {"language": language})
    default_rt = 0
    ep_run = details.get("episode_run_time") or []
    if ep_run and isinstance(ep_run, list):
        try:
            default_rt = max(0, int(ep_run[0]))
        except (TypeError, ValueError):
            default_rt = 0

    seasons = [
        int(s["season_number"])
        for s in (details.get("seasons") or [])
        if isinstance(s.get("season_number"), int) and s["season_number"] >= 1
    ][:20]
    if not seasons:
        return []

    def _load_season(s_num: int) -> list[dict[str, Any]]:
        try:
            sdata = _fetch_tmdb_json(f"/tv/{tv_id}/season/{s_num}", api_key, {"language": language})
            rows: list[dict[str, Any]] = []
            for ep in sdata.get("episodes") or []:
                num = ep.get("episode_number")
                if not isinstance(num, int) or num <= 0:
                    continue
                rt = ep.get("runtime") or default_rt or 0
                try:
                    rt_int = max(0, int(rt))
                except (TypeError, ValueError):
                    rt_int = default_rt
                rows.append(
                    {
                        "season": s_num,
                        "episode_number": num,
                        "title": str(ep.get("name") or "").strip()[:160],
                        "air_date": _parse_mal_date(ep.get("air_date")),
                        "runtime": rt_int,
                        "is_filler": False,
                        "is_recap": False,
                    }
                )
            return rows
        except Exception:
            return []

    out: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(seasons))) as pool:
        for batch in pool.map(_load_season, seasons):
            out.extend(batch)
    return out


def _fetch_anilist_episodes(title: str, mal_id: str = "") -> list[dict[str, Any]]:
    """AniList public GraphQL API üzerinden hızlı (~250ms) anime bölüm sayısı, süresi ve başlıklarını çeker."""
    if mal_id and mal_id.isdigit():
        gql = """
        query ($idMal: Int) {
          Media(idMal: $idMal, type: ANIME) {
            episodes
            duration
            nextAiringEpisode { episode }
            streamingEpisodes { title }
          }
        }
        """
        variables: dict[str, Any] = {"idMal": int(mal_id)}
    else:
        gql = """
        query ($search: String) {
          Media(search: $search, type: ANIME) {
            episodes
            duration
            nextAiringEpisode { episode }
            streamingEpisodes { title }
          }
        }
        """
        variables = {"search": title}

    res = _post_json_url("https://graphql.anilist.co", {"query": gql, "variables": variables}, timeout=8.0)
    media = (res.get("data") or {}).get("Media")
    if not media:
        return []

    ep_titles: dict[int, str] = {}
    for idx, se in enumerate(media.get("streamingEpisodes") or [], start=1):
        raw_t = str((se or {}).get("title") or "").strip()
        m = re.match(r"^(?:Episode|Ep\.?)\s*(\d+)\s*[-:–—]?\s*(.*)$", raw_t, flags=re.I)
        if m:
            num = int(m.group(1))
            clean_t = m.group(2).strip()[:160]
            if num > 0:
                ep_titles[num] = clean_t
        elif raw_t:
            ep_titles[idx] = raw_t[:160]

    total = int(media.get("episodes") or 0)
    duration = max(0, int(media.get("duration") or 0))
    next_ep = (media.get("nextAiringEpisode") or {}).get("episode")
    if total <= 0 and isinstance(next_ep, int) and next_ep > 1:
        total = next_ep - 1
    if ep_titles:
        total = max(total, max(ep_titles.keys()))
    if total <= 0:
        return []

    total = min(total, 500)
    return [
        {
            "season": 1,
            "episode_number": n,
            "title": ep_titles.get(n, ""),
            "air_date": "",
            "runtime": duration,
            "is_filler": False,
            "is_recap": False,
        }
        for n in range(1, total + 1)
    ]


def _parse_jikan_duration_mins(raw: Any) -> int:
    m = re.search(r"(\d+)\s*min", str(raw or ""), flags=re.I)
    return int(m.group(1)) if m else 0


def _fetch_jikan_episodes(title: str, mal_id: str = "") -> list[dict[str, Any]]:
    encoded = urllib.parse.quote(title)
    known_total = 0
    known_rt = 0
    if not mal_id:
        raw_s, _ = fetch_url_bytes(
            f"https://api.jikan.moe/v4/anime?q={encoded}&limit=1&sfw=false",
            timeout=13.0,
        )
        sdata = json.loads(raw_s.decode("utf-8", errors="replace")).get("data") or []
        if not sdata:
            return []
        mal_id = str(sdata[0].get("mal_id") or "")
        known_total = int(sdata[0].get("episodes") or 0)
        known_rt = _parse_jikan_duration_mins(sdata[0].get("duration"))
    if not mal_id:
        return []

    out: list[dict[str, Any]] = []
    for page in range(1, 6):
        raw_e, _ = fetch_url_bytes(
            f"https://api.jikan.moe/v4/anime/{mal_id}/episodes?page={page}",
            timeout=13.0,
        )
        payload = json.loads(raw_e.decode("utf-8", errors="replace"))
        batch = payload.get("data") or []
        for ep in batch:
            num = ep.get("mal_id")
            if not isinstance(num, int) or num <= 0:
                continue
            ep_title = str(ep.get("title") or ep.get("title_romanji") or "").strip()[:160]
            aired_raw = str(ep.get("aired") or "")[:10]
            out.append(
                {
                    "season": 1,
                    "episode_number": num,
                    "title": ep_title,
                    "air_date": _parse_mal_date(aired_raw),
                    "runtime": known_rt,
                    "is_filler": bool(ep.get("filler")),
                    "is_recap": bool(ep.get("recap")),
                }
            )
        has_next = bool((payload.get("pagination") or {}).get("has_next_page"))
        if not has_next or not batch:
            break
        time.sleep(0.35)

    if not out and known_total > 0:
        out = [
            {
                "season": 1,
                "episode_number": n,
                "title": "",
                "air_date": "",
                "runtime": known_rt,
                "is_filler": False,
                "is_recap": False,
            }
            for n in range(1, min(known_total, 500) + 1)
        ]
    return out


def fetch_online_episodes(
    category: str,
    title: str,
    external_id: str = "",
    tmdb_api_key: str = "",
    tmdb_language: str = "tr-TR",
    source: str = "auto",
) -> tuple[str, list[dict[str, Any]]]:
    """TVMaze, AniList, Jikan ve opsiyonel TMDB üzerinden bölüm detaylarını çeker."""
    q = title.strip()
    if not q:
        return ("", [])

    use_tmdb = bool(tmdb_api_key.strip()) and source in ("auto", "tmdb")

    if category == "series":
        if use_tmdb:
            try:
                tmdb_eps = _fetch_tmdb_episodes(q, tmdb_api_key, tmdb_language)
                if tmdb_eps:
                    return (f"TMDB ({tmdb_language})", tmdb_eps)
            except Exception:
                if source == "tmdb":
                    raise
        return ("TVMaze", _fetch_tvmaze_episodes(q, timeout=12.0))

    if category == "anime":
        mal_id = ""
        if external_id and external_id.startswith("mal:anime:"):
            candidate = external_id.split(":")[-1]
            if candidate.isdigit():
                mal_id = candidate

        errors: list[str] = []
        jikan_eps: list[dict[str, Any]] = []
        anilist_eps: list[dict[str, Any]] = []
        tmdb_eps: list[dict[str, Any]] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_ani = pool.submit(_fetch_anilist_episodes, q, mal_id) if source != "tmdb" else None
            f_jik = pool.submit(_fetch_jikan_episodes, q, mal_id)
            f_tmdb = pool.submit(_fetch_tmdb_episodes, q, tmdb_api_key, tmdb_language) if use_tmdb else None

            if f_ani:
                try:
                    anilist_eps = f_ani.result()
                except Exception as exc:
                    errors.append(f"AniList: {exc}")
            try:
                jikan_eps = f_jik.result()
            except Exception as exc:
                errors.append(f"Jikan: {exc}")
            if f_tmdb:
                try:
                    tmdb_eps = f_tmdb.result()
                except Exception as exc:
                    errors.append(f"TMDB: {exc}")

        # If TMDB returned episodes, enrich with Jikan filler/recap flags by sequential episode number
        if tmdb_eps:
            jikan_by_num = {e["episode_number"]: e for e in jikan_eps}
            seq = 0
            for ep in tmdb_eps:
                seq += 1
                jm = jikan_by_num.get(seq)
                if jm:
                    ep["is_filler"] = jm["is_filler"]
                    ep["is_recap"] = jm["is_recap"]
                    if not ep["air_date"] and jm["air_date"]:
                        ep["air_date"] = jm["air_date"]
            return (f"TMDB ({tmdb_language}) + Jikan", tmdb_eps)

        # Merge AniList + Jikan (prefer Jikan titles, air_date, filler/recap; fill runtime/missing count from AniList)
        if jikan_eps or anilist_eps:
            merged: dict[int, dict[str, Any]] = {}
            for ep in anilist_eps:
                merged[ep["episode_number"]] = dict(ep)
            for ep in jikan_eps:
                n = ep["episode_number"]
                if n not in merged:
                    merged[n] = dict(ep)
                else:
                    if ep["title"]:
                        merged[n]["title"] = ep["title"]
                    if ep["air_date"]:
                        merged[n]["air_date"] = ep["air_date"]
                    if ep["runtime"] and not merged[n]["runtime"]:
                        merged[n]["runtime"] = ep["runtime"]
                    merged[n]["is_filler"] = ep["is_filler"]
                    merged[n]["is_recap"] = ep["is_recap"]
            src_name = "Jikan + AniList" if (jikan_eps and anilist_eps) else ("Jikan" if jikan_eps else "AniList")
            return (src_name, [merged[k] for k in sorted(merged.keys())])

        try:
            tv_eps = _fetch_tvmaze_episodes(q, timeout=10.0)
            if tv_eps:
                return ("TVMaze", tv_eps)
        except Exception as exc:
            errors.append(f"TVMaze: {exc}")

        if errors:
            raise ValueError(f"Bölüm servisleri yanıt vermedi ({'; '.join(errors[:2])})")

    return ("", [])


def sync_external_items(items: list[dict[str, Any]], mode: str = "smart") -> dict[str, int]:
    """Akıllı eşleştirme (external_id -> kategori+isim) ile çift kayıt yapmadan senkronize eder."""
    ts = now_iso()
    added = 0
    updated = 0
    skipped = 0

    with DB_LOCK:
        conn = get_db()
        try:
            existing_rows = conn.execute(
                "SELECT id, title, category, external_id, notes, cover_url, start_date, end_date, rating, progress_total, platform_meta FROM entries"
            ).fetchall()

            by_ext_id: dict[str, sqlite3.Row] = {}
            by_cat_title: dict[tuple[str, str], sqlite3.Row] = {}
            for r in existing_rows:
                ext = (r["external_id"] or "").strip()
                if ext:
                    by_ext_id[ext] = r
                tkey = (r["category"], _norm_title_key(r["title"]))
                by_cat_title[tkey] = r

            for raw_item in items:
                try:
                    clean = sanitize_entry_payload(raw_item, partial=False)
                except ValueError:
                    skipped += 1
                    continue
                ext_id = clean.get("external_id", "")
                match = by_ext_id.get(ext_id) if ext_id else None
                if match is None:
                    match = by_cat_title.get((clean["category"], _norm_title_key(clean["title"])))

                if match is None:
                    cur = conn.execute(
                        """
                        INSERT INTO entries (
                            title, category, status, start_date, end_date,
                            progress_current, progress_total, progress_unit,
                            rating, platform_meta, notes, cover_url, favorite,
                            external_id, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            clean["title"],
                            clean["category"],
                            clean["status"],
                            clean["start_date"],
                            clean["end_date"],
                            clean["progress_current"],
                            clean["progress_total"],
                            clean["progress_unit"],
                            clean["rating"],
                            clean["platform_meta"],
                            clean["notes"],
                            clean["cover_url"],
                            0,
                            ext_id,
                            ts,
                            ts,
                        ),
                    )
                    new_row = conn.execute(
                        "SELECT id, title, category, external_id, notes, cover_url, start_date, end_date, rating, progress_total, platform_meta FROM entries WHERE id = ?",
                        (cur.lastrowid,),
                    ).fetchone()
                    if ext_id:
                        by_ext_id[ext_id] = new_row
                    by_cat_title[(clean["category"], _norm_title_key(clean["title"]))] = new_row
                    added += 1
                else:
                    if mode == "add_only":
                        skipped += 1
                        continue
                    # Smart merge: update status/progress/dates/score without wiping existing user notes or local cover
                    merged_cover = match["cover_url"] or clean["cover_url"]
                    merged_notes = match["notes"] or clean["notes"]
                    merged_start = clean["start_date"] or match["start_date"] or ""
                    merged_end = clean["end_date"] or match["end_date"] or ""
                    merged_rating = clean["rating"] if clean["rating"] > 0 else (match["rating"] or 0)
                    merged_total = clean["progress_total"] if clean["progress_total"] > 0 else (match["progress_total"] or 0)
                    merged_meta = match["platform_meta"] or clean["platform_meta"]
                    merged_ext = ext_id or (match["external_id"] or "")
                    conn.execute(
                        """
                        UPDATE entries SET
                            status = ?,
                            start_date = ?,
                            end_date = ?,
                            progress_current = ?,
                            progress_total = ?,
                            rating = ?,
                            platform_meta = ?,
                            notes = ?,
                            cover_url = ?,
                            external_id = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            clean["status"],
                            merged_start,
                            merged_end,
                            clean["progress_current"],
                            merged_total,
                            merged_rating,
                            merged_meta,
                            merged_notes,
                            merged_cover,
                            merged_ext,
                            ts,
                            match["id"],
                        ),
                    )
                    updated += 1

            conn.commit()
        finally:
            conn.close()

    return {"added": added, "updated": updated, "skipped": skipped, "total": len(items)}


def search_online_media(category: str, query: str) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []
    encoded = urllib.parse.quote(q)
    results: list[dict[str, Any]] = []

    if category == "anime":
        raw, _ = fetch_url_bytes(f"https://api.jikan.moe/v4/anime?q={encoded}&limit=8&sfw=false", timeout=7.0)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for item in payload.get("data", [])[:8]:
            imgs = item.get("images", {})
            cover = (
                imgs.get("jpg", {}).get("large_image_url")
                or imgs.get("webp", {}).get("large_image_url")
                or imgs.get("jpg", {}).get("image_url")
                or ""
            )
            fallbacks = [
                u for u in (
                    imgs.get("webp", {}).get("large_image_url"),
                    imgs.get("jpg", {}).get("image_url"),
                ) if u and u != cover
            ]
            studios = ", ".join(s.get("name", "") for s in item.get("studios", []) if s.get("name"))
            year = item.get("year") or (item.get("aired", {}).get("prop", {}).get("from", {}).get("year"))
            results.append(
                {
                    "title": item.get("title") or item.get("title_english") or "",
                    "subtitle": f"{year or ''}{' · ' if year and studios else ''}{studios}".strip(),
                    "cover_url": cover,
                    "fallback_cover_urls": fallbacks,
                    "orientation": "vertical",
                    "progress_total": item.get("episodes") or 0,
                    "progress_unit": "bölüm",
                    "platform_meta": studios,
                }
            )

    elif category == "manga":
        raw, _ = fetch_url_bytes(f"https://api.jikan.moe/v4/manga?q={encoded}&limit=8&sfw=false", timeout=7.0)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for item in payload.get("data", [])[:8]:
            imgs = item.get("images", {})
            cover = (
                imgs.get("jpg", {}).get("large_image_url")
                or imgs.get("webp", {}).get("large_image_url")
                or imgs.get("jpg", {}).get("image_url")
                or ""
            )
            fallbacks = [
                u for u in (
                    imgs.get("webp", {}).get("large_image_url"),
                    imgs.get("jpg", {}).get("image_url"),
                ) if u and u != cover
            ]
            authors = ", ".join(a.get("name", "") for a in item.get("authors", []) if a.get("name"))
            results.append(
                {
                    "title": item.get("title") or item.get("title_english") or "",
                    "subtitle": authors,
                    "cover_url": cover,
                    "fallback_cover_urls": fallbacks,
                    "orientation": "vertical",
                    "progress_total": item.get("chapters") or 0,
                    "progress_unit": "bölüm",
                    "platform_meta": authors,
                }
            )

    elif category == "book":
        def _fetch_google_books() -> list[dict[str, Any]]:
            try:
                raw_g, _ = fetch_url_bytes(
                    f"https://www.googleapis.com/books/v1/volumes?q={encoded}&maxResults=8&printType=books",
                    timeout=5.5,
                )
                gdata = json.loads(raw_g.decode("utf-8", errors="replace"))
                out: list[dict[str, Any]] = []
                for vol in gdata.get("items", [])[:8]:
                    info = vol.get("volumeInfo") or {}
                    links = info.get("imageLinks") or {}
                    thumb = (
                        links.get("large")
                        or links.get("medium")
                        or links.get("thumbnail")
                        or links.get("smallThumbnail")
                        or ""
                    )
                    if thumb.startswith("http://"):
                        thumb = "https://" + thumb[7:]
                    # Request sharper vertical cover without curled page edge
                    hi_cover = re.sub(r"&edge=curl", "", thumb)
                    if "books.google" in hi_cover and "zoom=" in hi_cover:
                        hi_cover = re.sub(r"zoom=\d+", "zoom=2", hi_cover)
                    authors = ", ".join(info.get("authors", [])[:2])
                    year = (info.get("publishedDate") or "")[:4]
                    if info.get("title"):
                        out.append(
                            {
                                "title": info["title"],
                                "subtitle": f"{year}{' · ' if year and authors else ''}{authors}".strip(),
                                "cover_url": hi_cover or thumb,
                                "fallback_cover_urls": [u for u in (thumb,) if u and u != hi_cover],
                                "orientation": "vertical" if (hi_cover or thumb) else "unknown",
                                "progress_total": info.get("pageCount") or 0,
                                "progress_unit": "sayfa",
                                "platform_meta": authors,
                            }
                        )
                return out
            except Exception:
                return []

        def _fetch_open_library() -> list[dict[str, Any]]:
            try:
                raw_o, _ = fetch_url_bytes(
                    f"https://openlibrary.org/search.json?q={encoded}&limit=8&fields=title,author_name,cover_i,first_publish_year,number_of_pages_median",
                    timeout=5.5,
                )
                odata = json.loads(raw_o.decode("utf-8", errors="replace"))
                out: list[dict[str, Any]] = []
                for doc in odata.get("docs", [])[:8]:
                    cover_id = doc.get("cover_i")
                    # ?default=false ensures missing cover returns 404 instead of 1x1 blank gif
                    cover = f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg?default=false" if cover_id else ""
                    authors = ", ".join(doc.get("author_name", [])[:2])
                    year = doc.get("first_publish_year") or ""
                    if doc.get("title"):
                        out.append(
                            {
                                "title": doc["title"],
                                "subtitle": f"{year}{' · ' if year and authors else ''}{authors}".strip(),
                                "cover_url": cover,
                                "fallback_cover_urls": [],
                                "orientation": "vertical" if cover else "unknown",
                                "progress_total": doc.get("number_of_pages_median") or 0,
                                "progress_unit": "sayfa",
                                "platform_meta": authors,
                            }
                        )
                return out
            except Exception:
                return []

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_gb = pool.submit(_fetch_google_books)
            f_ol = pool.submit(_fetch_open_library)
            gb_list = f_gb.result()
            ol_list = f_ol.result()

        seen_keys: set[str] = set()
        for item in gb_list + ol_list:
            key = _norm_title_key(item["title"]) + ":" + _norm_title_key(item.get("platform_meta", ""))
            if not item.get("cover_url"):
                continue
            if key in seen_keys:
                continue
            seen_keys.add(key)
            results.append(item)
            if len(results) >= 10:
                break
        if not results:
            results = (gb_list + ol_list)[:8]

    elif category == "series":
        raw, _ = fetch_url_bytes(f"https://api.tvmaze.com/search/shows?q={encoded}", timeout=7.0)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for entry in payload[:8]:
            show = entry.get("show", {})
            img = show.get("image") or {}
            cover = img.get("original") or img.get("medium") or ""
            fallbacks = [u for u in (img.get("medium"),) if u and u != cover]
            network = (show.get("network") or show.get("webChannel") or {}).get("name", "")
            premiered = (show.get("premiered") or "")[:4]
            results.append(
                {
                    "title": show.get("name") or "",
                    "subtitle": f"{premiered}{' · ' if premiered and network else ''}{network}".strip(),
                    "cover_url": cover,
                    "fallback_cover_urls": fallbacks,
                    "orientation": "vertical" if cover else "unknown",
                    "progress_total": 0,
                    "progress_unit": "bölüm",
                    "platform_meta": network,
                }
            )

    elif category == "movie":
        def _fetch_itunes_movies() -> list[dict[str, Any]]:
            try:
                raw_m, _ = fetch_url_bytes(
                    f"https://itunes.apple.com/search?term={encoded}&media=movie&limit=8",
                    timeout=6.0,
                )
                payload = json.loads(raw_m.decode("utf-8", errors="replace"))
                out: list[dict[str, Any]] = []
                for item in payload.get("results", [])[:8]:
                    art = item.get("artworkUrl100") or ""
                    cover = art.replace("100x100bb", "600x900bb") if art else ""
                    director = item.get("artistName") or ""
                    year = (item.get("releaseDate") or "")[:4]
                    mins = round((item.get("trackTimeMillis") or 0) / 60000) if item.get("trackTimeMillis") else 0
                    out.append(
                        {
                            "title": item.get("trackName") or "",
                            "subtitle": f"{year}{' · ' if year and director else ''}{director}".strip(),
                            "cover_url": cover,
                            "fallback_cover_urls": [art.replace("100x100bb", "400x600bb")] if art else [],
                            "orientation": "vertical" if cover else "unknown",
                            "progress_total": mins,
                            "progress_unit": "dk",
                            "platform_meta": director,
                        }
                    )
                return out
            except Exception:
                return []

        results = _fetch_itunes_movies()
        if len(results) < 4:
            seen_m = {_norm_title_key(r["title"]) for r in results}
            for witem in _search_wikipedia_vertical_covers(q, "film", limit=5):
                if _norm_title_key(witem["title"]) not in seen_m:
                    seen_m.add(_norm_title_key(witem["title"]))
                    results.append(
                        {
                            "title": witem["title"],
                            "subtitle": "Wikipedia Afiş",
                            "cover_url": witem["cover_url"],
                            "fallback_cover_urls": [],
                            "orientation": "vertical",
                            "progress_total": 0,
                            "progress_unit": "dk",
                            "platform_meta": "",
                        }
                    )

    elif category == "game":
        def _fetch_steam() -> list[dict[str, Any]]:
            try:
                raw_s, _ = fetch_url_bytes(
                    f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US",
                    timeout=6.0,
                )
                return json.loads(raw_s.decode("utf-8", errors="replace")).get("items", [])[:8]
            except Exception:
                return []

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_steam = pool.submit(_fetch_steam)
            f_wiki = pool.submit(_search_wikipedia_vertical_covers, q, "video game", 6)
            steam_items = f_steam.result()
            wiki_items = f_wiki.result()

        wiki_by_key = {_norm_title_key(w["title"]): w for w in wiki_items}

        def _resolve_steam_item(item: dict[str, Any]) -> dict[str, Any]:
            name = item.get("name") or ""
            appid = item.get("id")
            wiki_match = wiki_by_key.get(_norm_title_key(name))
            if not wiki_match and wiki_items:
                nkey = _norm_title_key(name)
                for wkey, wval in wiki_by_key.items():
                    if wkey and (wkey in nkey or nkey in wkey):
                        wiki_match = wval
                        break

            vertical_candidates: list[str] = []
            horizontal_fallbacks: list[str] = []

            if appid:
                steam_verticals = [
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg",
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
                    f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg",
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_capsule.jpg",
                ]
                for sv in steam_verticals:
                    if _url_exists_quick(sv, timeout=1.8):
                        vertical_candidates.append(sv)
                        break
                if wiki_match:
                    vertical_candidates.append(wiki_match["cover_url"])
                horizontal_fallbacks.append(
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
                )
            elif wiki_match:
                vertical_candidates.append(wiki_match["cover_url"])

            if item.get("tiny_image"):
                horizontal_fallbacks.append(item["tiny_image"])

            all_urls = vertical_candidates + horizontal_fallbacks
            primary = all_urls[0] if all_urls else ""
            rest = all_urls[1:] if len(all_urls) > 1 else []
            orientation = "vertical" if vertical_candidates else "horizontal"

            return {
                "title": name,
                "subtitle": "Steam / PC" if (vertical_candidates and (not wiki_match or vertical_candidates[0] != wiki_match["cover_url"])) else ("Box Art · PC" if vertical_candidates else "Steam (Yatay)"),
                "cover_url": primary,
                "fallback_cover_url": rest[0] if rest else "",
                "fallback_cover_urls": rest,
                "orientation": orientation,
                "progress_total": 0,
                "progress_unit": "saat",
                "platform_meta": "PC",
            }

        if steam_items:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(steam_items))) as pool:
                results = list(pool.map(_resolve_steam_item, steam_items))

        # Add unique non-Steam / console vertical box arts from Wikipedia
        seen_game_keys = {_norm_title_key(r["title"]) for r in results}
        for witem in wiki_items:
            wkey = _norm_title_key(witem["title"])
            if wkey and wkey not in seen_game_keys:
                seen_game_keys.add(wkey)
                results.append(
                    {
                        "title": witem["title"],
                        "subtitle": "Kutu Kapağı · Dikey",
                        "cover_url": witem["cover_url"],
                        "fallback_cover_url": "",
                        "fallback_cover_urls": [],
                        "orientation": "vertical",
                        "progress_total": 0,
                        "progress_unit": "saat",
                        "platform_meta": "",
                    }
                )

        # Always rank verified vertical covers first!
        results.sort(key=lambda r: (0 if r.get("orientation") == "vertical" else 1))
        results = results[:10]

    return [r for r in results if r.get("title")]


def get_sample_entries() -> list[dict[str, Any]]:
    year = datetime.now().year
    return [
        {
            "title": "Elden Ring",
            "category": "game",
            "status": "completed",
            "start_date": f"{year}-01-12",
            "end_date": f"{year}-02-24",
            "progress_current": 112,
            "progress_total": 100,
            "progress_unit": "saat",
            "rating": 9.5,
            "platform_meta": "PC / Steam",
            "notes": "Keşif hissi ve boss savaşları inanılmazdı. Malenia birkaç günümü aldı ama değdi.",
            "cover_url": "",
            "favorite": True,
        },
        {
            "title": "Hades II",
            "category": "game",
            "status": "in_progress",
            "start_date": f"{year}-11-05",
            "end_date": "",
            "progress_current": 24,
            "progress_total": 45,
            "progress_unit": "saat",
            "rating": 9.0,
            "platform_meta": "PC",
            "notes": "Oynanış akıcılığı harika, her akşam birkaç run atıyorum.",
            "cover_url": "",
            "favorite": False,
        },
        {
            "title": "Dune: Part Two",
            "category": "movie",
            "status": "completed",
            "start_date": f"{year}-03-10",
            "end_date": f"{year}-03-10",
            "progress_current": 166,
            "progress_total": 166,
            "progress_unit": "dk",
            "rating": 9.5,
            "platform_meta": "Denis Villeneuve",
            "notes": "Ses tasarımı ve sinematografi yılın en iyisi.",
            "cover_url": "",
            "favorite": True,
        },
        {
            "title": "Severance",
            "category": "series",
            "status": "completed",
            "start_date": f"{year}-04-02",
            "end_date": f"{year}-04-14",
            "progress_current": 19,
            "progress_total": 19,
            "progress_unit": "bölüm",
            "rating": 9.0,
            "platform_meta": "Apple TV+",
            "notes": "Gizemi ve atmosferi çok sürükleyici, final bölümü nefes kesti.",
            "cover_url": "",
            "favorite": True,
        },
        {
            "title": "Frieren: Beyond Journey's End",
            "category": "anime",
            "status": "completed",
            "start_date": f"{year}-05-01",
            "end_date": f"{year}-05-19",
            "progress_current": 28,
            "progress_total": 28,
            "progress_unit": "bölüm",
            "rating": 10.0,
            "platform_meta": "Madhouse",
            "notes": "Müzikleri, dingin anlatımı ve karakter gelişimiyle başyapıt.",
            "cover_url": "",
            "favorite": True,
        },
        {
            "title": "Vagabond",
            "category": "manga",
            "status": "in_progress",
            "start_date": f"{year}-08-15",
            "end_date": "",
            "progress_current": 185,
            "progress_total": 327,
            "progress_unit": "bölüm",
            "rating": 9.5,
            "platform_meta": "Takehiko Inoue",
            "notes": "Çizimler sanat eseri seviyesinde.",
            "cover_url": "",
            "favorite": True,
        },
        {
            "title": "Dune",
            "category": "book",
            "status": "completed",
            "start_date": f"{year}-06-10",
            "end_date": f"{year}-07-04",
            "progress_current": 688,
            "progress_total": 688,
            "progress_unit": "sayfa",
            "rating": 9.0,
            "platform_meta": "Frank Herbert",
            "notes": "Evren kurgusu ve politik katmanlar filmi izledikten sonra bile büyüledi.",
            "cover_url": "",
            "favorite": False,
        },
        {
            "title": "Cyberpunk 2077: Phantom Liberty",
            "category": "game",
            "status": "planned",
            "start_date": "",
            "end_date": "",
            "progress_current": 0,
            "progress_total": 35,
            "progress_unit": "saat",
            "rating": 0,
            "platform_meta": "PC",
            "notes": "Kış tatilinde başlayacağım.",
            "cover_url": "",
            "favorite": False,
        },
    ]


class AppHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Quiet console logging unless DEBUG env is set
        if os.environ.get("MEDYA_DEBUG"):
            super().log_message(format, *args)

    def send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, data: bytes, content_type: str, status: int = 200, cache_max_age: int = 0) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if cache_max_age > 0:
            self.send_header("Cache-Control", f"public, max-age={cache_max_age}")
        else:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 20 * 1024 * 1024:
            raise ValueError("İstek gövdesi çok büyük.")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError("Geçersiz JSON verisi.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON nesnesi bekleniyor.")
        return parsed

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/api/health":
                self.send_json({"ok": True, "app": APP_NAME, "db": str(DB_PATH)})
                return

            if path == "/api/entries":
                self.handle_list_entries()
                return

            if path.startswith("/api/entries/"):
                if path.endswith("/episodes"):
                    entry_id = self._parse_entry_sub_id(path, "/episodes")
                    self.handle_list_episodes(entry_id)
                    return
                entry_id = self._parse_id(path, "/api/entries/")
                self.handle_get_entry(entry_id)
                return

            if path == "/api/tierlist":
                list_key = (qs.get("key", ["all:all"])[0] or "all:all").strip()
                self.handle_get_tierlist(list_key)
                return

            if path == "/api/tierlists":
                self.handle_list_tierlists()
                return

            if path == "/api/awards":
                list_key = (qs.get("key", [""])[0] or "").strip()
                if not list_key:
                    list_key = f"year:{datetime.now().year}"
                self.handle_get_award_list(list_key)
                return

            if path == "/api/awards/list":
                self.handle_list_award_lists()
                return

            if path == "/api/settings/search-engines":
                self.handle_get_search_engines()
                return

            if path == "/api/settings/widget":
                self.handle_get_widget_config()
                return

            if path == "/api/settings/episodes":
                self.handle_get_episode_settings()
                return

            if path == "/api/sync/mal/status":
                self.handle_mal_status()
                return

            if path == "/api/gifs":
                self.handle_list_gifs()
                return

            if path.startswith("/api/gifs/file/"):
                filename = Path(path.removeprefix("/api/gifs/file/")).name
                self.handle_serve_gif(filename)
                return

            if path == "/api/search":
                category = (qs.get("category", ["game"])[0] or "game").strip()
                q = (qs.get("q", [""])[0] or "").strip()
                self.handle_online_search(category, q)
                return

            if path == "/api/image-proxy":
                target_url = (qs.get("url", [""])[0] or "").strip()
                self.handle_image_proxy(target_url)
                return

            if path == "/api/export":
                self.handle_export_json()
                return

            if path.startswith("/api/covers/"):
                filename = Path(path.removeprefix("/api/covers/")).name
                self.handle_serve_cover(filename)
                return

            # Static files
            self.handle_static(path)

        except ValueError as exc:
            self.send_json({"error": str(exc)}, status=400)
        except FileNotFoundError:
            self.send_json({"error": "Bulunamadı."}, status=404)
        except Exception as exc:
            self.send_json({"error": f"Sunucu hatası: {exc}"}, status=500)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/entries":
                body = self.read_json_body()
                self.handle_create_entry(body)
                return

            if path.startswith("/api/entries/") and path.endswith("/episodes/bulk"):
                entry_id = self._parse_entry_sub_id(path, "/episodes/bulk")
                body = self.read_json_body()
                self.handle_bulk_episodes(entry_id, body)
                return

            if path.startswith("/api/entries/") and path.endswith("/episodes/fetch-online"):
                entry_id = self._parse_entry_sub_id(path, "/episodes/fetch-online")
                body = self.read_json_body()
                self.handle_fetch_online_episodes(entry_id, body)
                return

            if path.startswith("/api/entries/") and path.endswith("/episodes/mark-up-to"):
                entry_id = self._parse_entry_sub_id(path, "/episodes/mark-up-to")
                body = self.read_json_body()
                self.handle_mark_episodes_up_to(entry_id, body)
                return

            if path == "/api/covers/upload":
                body = self.read_json_body()
                self.handle_upload_cover(body)
                return

            if path == "/api/covers/cache":
                body = self.read_json_body()
                self.handle_cache_cover(body)
                return

            if path == "/api/import":
                body = self.read_json_body()
                self.handle_import_json(body)
                return

            if path == "/api/seed-sample":
                self.handle_seed_sample()
                return

            if path == "/api/open-external":
                body = self.read_json_body()
                self.handle_open_external(body)
                return

            if path == "/api/launch-widget":
                self.handle_launch_widget()
                return

            if path == "/api/sync/mal/username":
                body = self.read_json_body()
                self.handle_mal_sync_username(body)
                return

            if path == "/api/sync/mal/xml":
                body = self.read_json_body()
                self.handle_mal_sync_xml(body)
                return

            if path == "/api/sync/mal/fill-covers":
                body = self.read_json_body()
                self.handle_mal_fill_covers(body)
                return

            if path == "/api/youtube/resolve":
                body = self.read_json_body()
                self.handle_youtube_resolve(body)
                return

            if path == "/api/gifs":
                body = self.read_json_body()
                self.handle_create_gif(body)
                return

            if path == "/api/gifs/upload":
                body = self.read_json_body()
                self.handle_upload_gif(body)
                return

            if path == "/api/gifs/cache":
                body = self.read_json_body()
                self.handle_cache_gif(body)
                return

            if path == "/api/shutdown":
                self.send_json({"ok": True, "message": "Uygulama kapatılıyor..."})
                threading.Thread(target=self._shutdown_server, daemon=True).start()
                return

            self.send_json({"error": "Uç nokta bulunamadı."}, status=404)

        except ValueError as exc:
            self.send_json({"error": str(exc)}, status=400)
        except Exception as exc:
            self.send_json({"error": f"Sunucu hatası: {exc}"}, status=500)

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path.startswith("/api/entries/"):
                if path.endswith("/episodes/upsert"):
                    entry_id = self._parse_entry_sub_id(path, "/episodes/upsert")
                    body = self.read_json_body()
                    self.handle_upsert_episode(entry_id, body)
                    return
                entry_id = self._parse_id(path, "/api/entries/")
                body = self.read_json_body()
                self.handle_update_entry(entry_id, body, partial=False)
                return

            if path == "/api/tierlist":
                body = self.read_json_body()
                self.handle_save_tierlist(body)
                return

            if path == "/api/awards":
                body = self.read_json_body()
                self.handle_save_award_list(body)
                return

            if path == "/api/settings/search-engines":
                body = self.read_json_body()
                self.handle_save_search_engines(body)
                return

            if path == "/api/settings/widget":
                body = self.read_json_body()
                self.handle_save_widget_config(body)
                return

            if path == "/api/settings/episodes":
                body = self.read_json_body()
                self.handle_save_episode_settings(body)
                return

            if path.startswith("/api/gifs/"):
                gif_id = self._parse_id(path, "/api/gifs/")
                body = self.read_json_body()
                self.handle_update_gif(gif_id, body, partial=False)
                return

            self.send_json({"error": "Uç nokta bulunamadı."}, status=404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, status=400)
        except FileNotFoundError:
            self.send_json({"error": "Kayıt bulunamadı."}, status=404)
        except Exception as exc:
            self.send_json({"error": f"Sunucu hatası: {exc}"}, status=500)

    def do_PATCH(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path.startswith("/api/entries/"):
                entry_id = self._parse_id(path, "/api/entries/")
                body = self.read_json_body()
                self.handle_update_entry(entry_id, body, partial=True)
                return

            if path.startswith("/api/gifs/"):
                gif_id = self._parse_id(path, "/api/gifs/")
                body = self.read_json_body()
                self.handle_update_gif(gif_id, body, partial=True)
                return

            self.send_json({"error": "Uç nokta bulunamadı."}, status=404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, status=400)
        except FileNotFoundError:
            self.send_json({"error": "Kayıt bulunamadı."}, status=404)
        except Exception as exc:
            self.send_json({"error": f"Sunucu hatası: {exc}"}, status=500)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path.startswith("/api/entries/"):
                if path.endswith("/episodes"):
                    entry_id = self._parse_entry_sub_id(path, "/episodes")
                    self.handle_delete_episodes(entry_id, qs)
                    return
                entry_id = self._parse_id(path, "/api/entries/")
                self.handle_delete_entry(entry_id)
                return

            if path.startswith("/api/gifs/"):
                gif_id = self._parse_id(path, "/api/gifs/")
                self.handle_delete_gif(gif_id)
                return

            if path == "/api/tierlist":
                list_key = (qs.get("key", [""])[0] or "").strip()
                if not list_key:
                    raise ValueError("Liste anahtarı gerekli.")
                with DB_LOCK:
                    conn = get_db()
                    try:
                        conn.execute("DELETE FROM tier_lists WHERE list_key = ?", (list_key,))
                        conn.commit()
                    finally:
                        conn.close()
                self.send_json({"ok": True})
                return

            if path == "/api/awards":
                list_key = (qs.get("key", [""])[0] or "").strip()
                if not list_key:
                    raise ValueError("Liste anahtarı gerekli.")
                with DB_LOCK:
                    conn = get_db()
                    try:
                        conn.execute("DELETE FROM award_lists WHERE list_key = ?", (list_key,))
                        conn.commit()
                    finally:
                        conn.close()
                self.send_json({"ok": True})
                return

            self.send_json({"error": "Uç nokta bulunamadı."}, status=404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, status=400)
        except Exception as exc:
            self.send_json({"error": f"Sunucu hatası: {exc}"}, status=500)

    def _parse_id(self, path: str, prefix: str) -> int:
        raw = path.removeprefix(prefix).strip("/")
        if not raw.isdigit():
            raise ValueError("Geçersiz kayıt kimliği.")
        return int(raw)

    def _parse_entry_sub_id(self, path: str, suffix: str) -> int:
        raw = path.removeprefix("/api/entries/").removesuffix(suffix).strip("/")
        if not raw.isdigit():
            raise ValueError("Geçersiz kayıt kimliği.")
        return int(raw)

    def _shutdown_server(self) -> None:
        time.sleep(0.25)
        httpd = SERVER_REF.get("httpd")
        if httpd:
            httpd.shutdown()

    def handle_list_entries(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                rows = conn.execute(
                    "SELECT * FROM entries ORDER BY updated_at DESC, id DESC"
                ).fetchall()
                ep_rows = conn.execute(
                    """
                    SELECT entry_id,
                           COUNT(*) AS ep_total,
                           SUM(CASE WHEN rating > 0 THEN 1 ELSE 0 END) AS ep_rated,
                           AVG(CASE WHEN rating > 0 THEN rating ELSE NULL END) AS ep_avg
                    FROM episodes
                    GROUP BY entry_id
                    """
                ).fetchall()
            finally:
                conn.close()
        ep_map = {
            r["entry_id"]: {
                "episode_count": int(r["ep_total"] or 0),
                "episode_rated_count": int(r["ep_rated"] or 0),
                "episode_avg_rating": round(float(r["ep_avg"]), 2) if r["ep_avg"] is not None else 0,
            }
            for r in ep_rows
        }
        entries_out = []
        for r in rows:
            d = row_to_dict(r)
            meta = ep_map.get(r["id"])
            if meta:
                d.update(meta)
            else:
                d["episode_count"] = 0
                d["episode_rated_count"] = 0
                d["episode_avg_rating"] = 0
            entries_out.append(d)
        self.send_json({"entries": entries_out})

    def handle_get_entry(self, entry_id: int) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
            finally:
                conn.close()
        if not row:
            raise FileNotFoundError()
        self.send_json({"entry": row_to_dict(row)})

    def handle_create_entry(self, body: dict[str, Any]) -> None:
        clean = sanitize_entry_payload(body, partial=False)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO entries (
                        title, category, status, start_date, end_date,
                        progress_current, progress_total, progress_unit,
                        rating, platform_meta, notes, cover_url, favorite,
                        external_id, source_url, tags, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean["title"],
                        clean["category"],
                        clean["status"],
                        clean["start_date"],
                        clean["end_date"],
                        clean["progress_current"],
                        clean["progress_total"],
                        clean["progress_unit"],
                        clean["rating"],
                        clean["platform_meta"],
                        clean["notes"],
                        clean["cover_url"],
                        clean["favorite"],
                        clean.get("external_id", ""),
                        clean.get("source_url", ""),
                        clean.get("tags", ""),
                        ts,
                        ts,
                    ),
                )
                entry_id = cur.lastrowid
                conn.commit()
                row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
            finally:
                conn.close()
        self.send_json({"entry": row_to_dict(row)}, status=201)

    def handle_update_entry(self, entry_id: int, body: dict[str, Any], partial: bool) -> None:
        clean = sanitize_entry_payload(body, partial=partial)
        if not clean:
            raise ValueError("Güncellenecek alan yok.")
        clean["updated_at"] = now_iso()

        cols = ", ".join(f"{k} = ?" for k in clean.keys())
        vals = list(clean.values()) + [entry_id]

        with DB_LOCK:
            conn = get_db()
            try:
                exists = conn.execute("SELECT id FROM entries WHERE id = ?", (entry_id,)).fetchone()
                if not exists:
                    raise FileNotFoundError()
                conn.execute(f"UPDATE entries SET {cols} WHERE id = ?", vals)
                conn.commit()
                row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
            finally:
                conn.close()
        self.send_json({"entry": row_to_dict(row)})

    def handle_delete_entry(self, entry_id: int) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "deleted_id": entry_id})

    def handle_get_tierlist(self, list_key: str) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT * FROM tier_lists WHERE list_key = ?", (list_key,)
                ).fetchone()
            finally:
                conn.close()
        if not row:
            self.send_json(
                {
                    "list_key": list_key,
                    "title": "",
                    "tiers": DEFAULT_TIERS,
                    "placements": {t["id"]: [] for t in DEFAULT_TIERS},
                    "exists": False,
                }
            )
            return
        self.send_json(
            {
                "list_key": row["list_key"],
                "title": row["title"],
                "tiers": json.loads(row["tiers_json"]),
                "placements": json.loads(row["placements_json"]),
                "updated_at": row["updated_at"],
                "exists": True,
            }
        )

    def handle_list_tierlists(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                rows = conn.execute(
                    "SELECT list_key, title, updated_at FROM tier_lists ORDER BY updated_at DESC"
                ).fetchall()
            finally:
                conn.close()
        self.send_json(
            {
                "tier_lists": [
                    {
                        "list_key": r["list_key"],
                        "title": r["title"],
                        "updated_at": r["updated_at"],
                    }
                    for r in rows
                ]
            }
        )

    def handle_save_tierlist(self, body: dict[str, Any]) -> None:
        list_key = str(body.get("list_key", "")).strip()
        if not list_key:
            raise ValueError("list_key gerekli.")
        title = str(body.get("title", "")).strip()[:160]
        tiers = body.get("tiers") or DEFAULT_TIERS
        placements = body.get("placements") or {}
        if not isinstance(tiers, list) or not isinstance(placements, dict):
            raise ValueError("Geçersiz tier list formatı.")
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO tier_lists (list_key, title, tiers_json, placements_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(list_key) DO UPDATE SET
                        title = excluded.title,
                        tiers_json = excluded.tiers_json,
                        placements_json = excluded.placements_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        list_key,
                        title,
                        json.dumps(tiers, ensure_ascii=False),
                        json.dumps(placements, ensure_ascii=False),
                        ts,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "list_key": list_key, "updated_at": ts})

    def _sanitize_search_engines(self, raw_map: Any) -> dict[str, list[dict[str, str]]]:
        if not isinstance(raw_map, dict):
            raise ValueError("Geçersiz arama motoru yapılandırması.")
        cleaned: dict[str, list[dict[str, str]]] = {}
        for cat in VALID_CATEGORIES:
            items = raw_map.get(cat)
            if items is None:
                cleaned[cat] = [dict(x) for x in DEFAULT_SEARCH_ENGINES[cat]]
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

    def handle_get_search_engines(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT value_json, updated_at FROM settings WHERE setting_key = 'search_engines'"
                ).fetchone()
            finally:
                conn.close()
        if not row:
            self.send_json(
                {
                    "search_engines": DEFAULT_SEARCH_ENGINES,
                    "defaults": DEFAULT_SEARCH_ENGINES,
                    "custom": False,
                }
            )
            return
        saved = json.loads(row["value_json"])
        merged = {
            cat: saved.get(cat, DEFAULT_SEARCH_ENGINES[cat])
            for cat in VALID_CATEGORIES
        }
        self.send_json(
            {
                "search_engines": merged,
                "defaults": DEFAULT_SEARCH_ENGINES,
                "updated_at": row["updated_at"],
                "custom": True,
            }
        )

    def handle_save_search_engines(self, body: dict[str, Any]) -> None:
        raw_map = body.get("search_engines")
        cleaned = self._sanitize_search_engines(raw_map)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('search_engines', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(cleaned, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "search_engines": cleaned, "updated_at": ts})

    def handle_open_external(self, body: dict[str, Any]) -> None:
        url = str(body.get("url") or "").strip()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Sadece geçerli http/https adresleri açılabilir.")
        webbrowser.open(url, new=2)
        self.send_json({"ok": True, "url": url})

    def _sanitize_widget_config(self, raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValueError("Geçersiz widget yapılandırması.")
        cfg = dict(DEFAULT_WIDGET_CONFIG)
        tab = str(raw.get("default_tab", cfg["default_tab"])).strip()
        if tab in ("progress", "backlog", "summary"):
            cfg["default_tab"] = tab
        cats = raw.get("categories")
        if isinstance(cats, list):
            valid_cats = [str(c) for c in cats if str(c) in VALID_CATEGORIES]
            cfg["categories"] = valid_cats if valid_cats else list(DEFAULT_WIDGET_CONFIG["categories"])
        density = str(raw.get("density", cfg["density"])).strip()
        if density in ("poster", "compact"):
            cfg["density"] = density
        cfg["always_on_top"] = bool(raw.get("always_on_top", cfg["always_on_top"]))
        cfg["locked"] = bool(raw.get("locked", cfg["locked"]))
        try:
            op = float(raw.get("opacity", cfg["opacity"]))
            cfg["opacity"] = round(max(0.55, min(1.0, op)), 2)
        except (TypeError, ValueError):
            pass
        try:
            mi = int(raw.get("max_items", cfg["max_items"]))
            cfg["max_items"] = max(3, min(100, mi))
        except (TypeError, ValueError):
            pass
        cfg["show_search_btn"] = bool(raw.get("show_search_btn", cfg["show_search_btn"]))
        cfg["show_progress_bar"] = bool(raw.get("show_progress_bar", cfg["show_progress_bar"]))
        for dim, lo, hi in (("width", 300, 760), ("height", 360, 1080)):
            try:
                v = int(raw.get(dim, cfg[dim]))
                cfg[dim] = max(lo, min(hi, v))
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
            ar = int(raw.get("auto_refresh_sec", cfg["auto_refresh_sec"]))
            cfg["auto_refresh_sec"] = max(0, min(300, ar))
        except (TypeError, ValueError):
            pass
        return cfg

    def handle_get_widget_config(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT value_json, updated_at FROM settings WHERE setting_key = 'widget_config'"
                ).fetchone()
            finally:
                conn.close()
        if not row:
            self.send_json({"config": DEFAULT_WIDGET_CONFIG, "defaults": DEFAULT_WIDGET_CONFIG})
            return
        saved = json.loads(row["value_json"])
        merged = self._sanitize_widget_config(saved)
        self.send_json({"config": merged, "defaults": DEFAULT_WIDGET_CONFIG, "updated_at": row["updated_at"]})

    def handle_save_widget_config(self, body: dict[str, Any]) -> None:
        raw_cfg = body.get("config", body)
        clean = self._sanitize_widget_config(raw_cfg)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('widget_config', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(clean, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "config": clean, "updated_at": ts})

    def handle_launch_widget(self) -> None:
        widget_script = BASE_DIR / "widget.py"
        if not widget_script.is_file():
            raise ValueError("widget.py bulunamadı.")
        exe = sys.executable
        if os.name == "nt":
            pythonw = Path(exe).with_name("pythonw.exe")
            if pythonw.is_file():
                exe = str(pythonw)
        subprocess.Popen(
            [exe, str(widget_script)],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.send_json({"ok": True, "message": "Masaüstü widget başlatılıyor..."})

    def handle_get_award_list(self, list_key: str) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT * FROM award_lists WHERE list_key = ?", (list_key,)
                ).fetchone()
            finally:
                conn.close()
        if not row:
            self.send_json(
                {
                    "list_key": list_key,
                    "title": "",
                    "subtitle": "",
                    "awards": [],
                    "exists": False,
                }
            )
            return
        self.send_json(
            {
                "list_key": row["list_key"],
                "title": row["title"],
                "subtitle": row["subtitle"] or "",
                "awards": json.loads(row["awards_json"]),
                "updated_at": row["updated_at"],
                "exists": True,
            }
        )

    def handle_list_award_lists(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                rows = conn.execute(
                    "SELECT list_key, title, subtitle, updated_at FROM award_lists ORDER BY updated_at DESC"
                ).fetchall()
            finally:
                conn.close()
        self.send_json(
            {
                "award_lists": [
                    {
                        "list_key": r["list_key"],
                        "title": r["title"],
                        "subtitle": r["subtitle"] or "",
                        "updated_at": r["updated_at"],
                    }
                    for r in rows
                ]
            }
        )

    def handle_save_award_list(self, body: dict[str, Any]) -> None:
        list_key = str(body.get("list_key", "")).strip()[:120]
        if not list_key:
            raise ValueError("list_key gerekli.")
        title = str(body.get("title", "")).strip()[:160]
        subtitle = str(body.get("subtitle", "")).strip()[:240]
        awards = body.get("awards")
        if not isinstance(awards, list):
            raise ValueError("Geçersiz ödül listesi formatı.")

        clean_awards: list[dict[str, Any]] = []
        for idx, item in enumerate(awards):
            if not isinstance(item, dict):
                continue
            aid = str(item.get("id") or f"aw_{idx}_{int(time.time())}").strip()[:64]
            atitle = str(item.get("title") or "").strip()[:120]
            if not atitle:
                continue
            icon = str(item.get("icon") or "🏆").strip()[:12]
            winner_raw = item.get("winner_id")
            winner_id = int(winner_raw) if isinstance(winner_raw, int) or (isinstance(winner_raw, str) and winner_raw.isdigit()) else None
            nominees_raw = item.get("nominee_ids") or []
            nominee_ids: list[int] = []
            if isinstance(nominees_raw, list):
                for nid in nominees_raw:
                    if isinstance(nid, int):
                        nominee_ids.append(nid)
                    elif isinstance(nid, str) and nid.isdigit():
                        nominee_ids.append(int(nid))
            note = str(item.get("note") or "").strip()[:1000]
            clean_awards.append(
                {
                    "id": aid,
                    "title": atitle,
                    "icon": icon,
                    "winner_id": winner_id,
                    "nominee_ids": nominee_ids,
                    "note": note,
                }
            )

        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO award_lists (list_key, title, subtitle, awards_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(list_key) DO UPDATE SET
                        title = excluded.title,
                        subtitle = excluded.subtitle,
                        awards_json = excluded.awards_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        list_key,
                        title,
                        subtitle,
                        json.dumps(clean_awards, ensure_ascii=False),
                        ts,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "list_key": list_key, "updated_at": ts})

    def _sanitize_search_engines(self, raw_map: Any) -> dict[str, list[dict[str, str]]]:
        if not isinstance(raw_map, dict):
            raise ValueError("Geçersiz arama motoru yapılandırması.")
        cleaned: dict[str, list[dict[str, str]]] = {}
        for cat in VALID_CATEGORIES:
            items = raw_map.get(cat)
            if items is None:
                cleaned[cat] = [dict(x) for x in DEFAULT_SEARCH_ENGINES[cat]]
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

    def handle_get_search_engines(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT value_json, updated_at FROM settings WHERE setting_key = 'search_engines'"
                ).fetchone()
            finally:
                conn.close()
        if not row:
            self.send_json(
                {
                    "search_engines": DEFAULT_SEARCH_ENGINES,
                    "defaults": DEFAULT_SEARCH_ENGINES,
                    "custom": False,
                }
            )
            return
        saved = json.loads(row["value_json"])
        merged = {
            cat: saved.get(cat, DEFAULT_SEARCH_ENGINES[cat])
            for cat in VALID_CATEGORIES
        }
        self.send_json(
            {
                "search_engines": merged,
                "defaults": DEFAULT_SEARCH_ENGINES,
                "updated_at": row["updated_at"],
                "custom": True,
            }
        )

    def handle_save_search_engines(self, body: dict[str, Any]) -> None:
        raw_map = body.get("search_engines")
        cleaned = self._sanitize_search_engines(raw_map)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('search_engines', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(cleaned, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "search_engines": cleaned, "updated_at": ts})

    def handle_open_external(self, body: dict[str, Any]) -> None:
        url = str(body.get("url") or "").strip()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Sadece geçerli http/https adresleri açılabilir.")
        webbrowser.open(url, new=2)
        self.send_json({"ok": True, "url": url})

    def _sanitize_widget_config(self, raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValueError("Geçersiz widget yapılandırması.")
        cfg = dict(DEFAULT_WIDGET_CONFIG)
        tab = str(raw.get("default_tab", cfg["default_tab"])).strip()
        if tab in ("progress", "backlog", "summary"):
            cfg["default_tab"] = tab
        cats = raw.get("categories")
        if isinstance(cats, list):
            valid_cats = [str(c) for c in cats if str(c) in VALID_CATEGORIES]
            cfg["categories"] = valid_cats if valid_cats else list(DEFAULT_WIDGET_CONFIG["categories"])
        density = str(raw.get("density", cfg["density"])).strip()
        if density in ("poster", "compact"):
            cfg["density"] = density
        cfg["always_on_top"] = bool(raw.get("always_on_top", cfg["always_on_top"]))
        cfg["locked"] = bool(raw.get("locked", cfg["locked"]))
        try:
            op = float(raw.get("opacity", cfg["opacity"]))
            cfg["opacity"] = round(max(0.55, min(1.0, op)), 2)
        except (TypeError, ValueError):
            pass
        try:
            mi = int(raw.get("max_items", cfg["max_items"]))
            cfg["max_items"] = max(3, min(100, mi))
        except (TypeError, ValueError):
            pass
        cfg["show_search_btn"] = bool(raw.get("show_search_btn", cfg["show_search_btn"]))
        cfg["show_progress_bar"] = bool(raw.get("show_progress_bar", cfg["show_progress_bar"]))
        for dim, lo, hi in (("width", 300, 760), ("height", 360, 1080)):
            try:
                v = int(raw.get(dim, cfg[dim]))
                cfg[dim] = max(lo, min(hi, v))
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
            ar = int(raw.get("auto_refresh_sec", cfg["auto_refresh_sec"]))
            cfg["auto_refresh_sec"] = max(0, min(300, ar))
        except (TypeError, ValueError):
            pass
        return cfg

    def handle_get_widget_config(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT value_json, updated_at FROM settings WHERE setting_key = 'widget_config'"
                ).fetchone()
            finally:
                conn.close()
        if not row:
            self.send_json({"config": DEFAULT_WIDGET_CONFIG, "defaults": DEFAULT_WIDGET_CONFIG})
            return
        saved = json.loads(row["value_json"])
        merged = self._sanitize_widget_config(saved)
        self.send_json({"config": merged, "defaults": DEFAULT_WIDGET_CONFIG, "updated_at": row["updated_at"]})

    def handle_save_widget_config(self, body: dict[str, Any]) -> None:
        raw_cfg = body.get("config", body)
        clean = self._sanitize_widget_config(raw_cfg)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('widget_config', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(clean, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "config": clean, "updated_at": ts})

    def handle_launch_widget(self) -> None:
        widget_script = BASE_DIR / "widget.py"
        if not widget_script.is_file():
            raise ValueError("widget.py bulunamadı.")
        exe = sys.executable
        if os.name == "nt":
            pythonw = Path(exe).with_name("pythonw.exe")
            if pythonw.is_file():
                exe = str(pythonw)
        subprocess.Popen(
            [exe, str(widget_script)],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.send_json({"ok": True, "message": "Masaüstü widget başlatılıyor..."})

    def _save_mal_sync_meta(self, username: str = "", source: str = "") -> None:
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT value_json FROM settings WHERE setting_key = 'mal_sync'"
                ).fetchone()
                prev = json.loads(row["value_json"]) if row else {}
                meta = {
                    "username": username or prev.get("username", ""),
                    "last_sync": ts,
                    "last_source": source or prev.get("last_source", ""),
                }
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('mal_sync', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(meta, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()

    def handle_mal_status(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT value_json FROM settings WHERE setting_key = 'mal_sync'"
                ).fetchone()
                meta = json.loads(row["value_json"]) if row else {}
                linked = conn.execute(
                    "SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%'"
                ).fetchone()[0]
                missing_covers = conn.execute(
                    "SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')"
                ).fetchone()[0]
            finally:
                conn.close()
        self.send_json(
            {
                "username": meta.get("username", ""),
                "last_sync": meta.get("last_sync", ""),
                "last_source": meta.get("last_source", ""),
                "linked_count": int(linked),
                "missing_covers": int(missing_covers),
            }
        )

    def handle_mal_sync_username(self, body: dict[str, Any]) -> None:
        username = str(body.get("username") or "").strip()
        if not username:
            raise ValueError("MAL kullanıcı adını gir.")
        include_anime = body.get("include_anime", True) is not False
        include_manga = body.get("include_manga", True) is not False
        mode = str(body.get("mode") or "smart").strip()
        if mode not in ("smart", "add_only"):
            mode = "smart"
        if not include_anime and not include_manga:
            raise ValueError("En az bir liste seçmelisin (Anime veya Manga).")

        all_items: list[dict[str, Any]] = []
        warnings: list[str] = []

        if include_anime:
            try:
                all_items.extend(fetch_mal_public_list(username, "anime"))
            except ValueError as exc:
                if not include_manga:
                    raise
                warnings.append(str(exc))

        if include_manga:
            try:
                all_items.extend(fetch_mal_public_list(username, "manga"))
            except ValueError as exc:
                if not all_items:
                    raise
                warnings.append(str(exc))

        stats = sync_external_items(all_items, mode=mode)
        self._save_mal_sync_meta(username=username, source="username")
        self.send_json({"ok": True, "username": username, "warnings": warnings, **stats})

    def handle_mal_sync_xml(self, body: dict[str, Any]) -> None:
        b64 = str(body.get("content_base64") or "").strip()
        mode = str(body.get("mode") or "smart").strip()
        if mode not in ("smart", "add_only"):
            mode = "smart"
        if not b64:
            raise ValueError("Dosya içeriği boş.")
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(b64)
        except Exception as exc:
            raise ValueError("Dosya çözümlenemedi.") from exc

        media_type, items = parse_mal_xml_bytes(raw_bytes)
        stats = sync_external_items(items, mode=mode)
        self._save_mal_sync_meta(source=f"xml:{media_type}")
        self.send_json({"ok": True, "media_type": media_type, **stats})

    def handle_mal_fill_covers(self, body: dict[str, Any]) -> None:
        """XML ile aktarılan kapaksız MAL kayıtlarının dikey kapaklarını Jikan API ile doldurur (API key gerekmez)."""
        try:
            limit = max(1, min(25, int(body.get("limit", 12))))
        except (TypeError, ValueError):
            limit = 12

        with DB_LOCK:
            conn = get_db()
            try:
                rows = conn.execute(
                    """
                    SELECT id, external_id FROM entries
                    WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')
                    ORDER BY id ASC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            finally:
                conn.close()

        filled = 0
        for row in rows:
            parts = str(row["external_id"]).split(":")
            if len(parts) != 3 or parts[1] not in ("anime", "manga") or not parts[2].isdigit():
                continue
            mtype, mal_id = parts[1], parts[2]
            try:
                raw, _ = fetch_url_bytes(f"https://api.jikan.moe/v4/{mtype}/{mal_id}", timeout=6.0)
                payload = json.loads(raw.decode("utf-8", errors="replace")).get("data") or {}
                imgs = payload.get("images") or {}
                cover = (
                    imgs.get("jpg", {}).get("large_image_url")
                    or imgs.get("webp", {}).get("large_image_url")
                    or imgs.get("jpg", {}).get("image_url")
                    or ""
                )
                if cover:
                    try:
                        cover = cache_remote_cover(cover)
                    except Exception:
                        pass
                    with DB_LOCK:
                        conn = get_db()
                        try:
                            conn.execute(
                                "UPDATE entries SET cover_url = ?, updated_at = ? WHERE id = ?",
                                (cover, now_iso(), row["id"]),
                            )
                            conn.commit()
                        finally:
                            conn.close()
                    filled += 1
            except Exception:
                pass
            time.sleep(0.38)  # Respect Jikan public rate limit politely

        with DB_LOCK:
            conn = get_db()
            try:
                remaining = conn.execute(
                    "SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')"
                ).fetchone()[0]
            finally:
                conn.close()

        self.send_json({"ok": True, "filled": filled, "remaining": int(remaining)})

    def _sanitize_episode_settings(self, raw: Any) -> dict[str, Any]:
        cfg = dict(DEFAULT_EPISODE_SETTINGS)
        if not isinstance(raw, dict):
            return cfg
        cfg["fetch_titles"] = bool(raw.get("fetch_titles", cfg["fetch_titles"]))
        cfg["fetch_dates_runtime"] = bool(raw.get("fetch_dates_runtime", cfg["fetch_dates_runtime"]))
        cfg["fetch_filler"] = bool(raw.get("fetch_filler", cfg["fetch_filler"]))
        cfg["tmdb_api_key"] = str(raw.get("tmdb_api_key") or "").strip()[:400]
        lang = str(raw.get("tmdb_language") or "tr-TR").strip()
        cfg["tmdb_language"] = lang if lang in ("tr-TR", "en-US", "ja-JP") else "tr-TR"
        return cfg

    def _load_episode_settings(self, conn: sqlite3.Connection) -> dict[str, Any]:
        row = conn.execute(
            "SELECT value_json FROM settings WHERE setting_key = 'episode_settings'"
        ).fetchone()
        if not row:
            return dict(DEFAULT_EPISODE_SETTINGS)
        try:
            return self._sanitize_episode_settings(json.loads(row["value_json"]))
        except Exception:
            return dict(DEFAULT_EPISODE_SETTINGS)

    def handle_get_episode_settings(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                cfg = self._load_episode_settings(conn)
            finally:
                conn.close()
        self.send_json(
            {
                "settings": cfg,
                "has_tmdb_key": bool(cfg["tmdb_api_key"]),
            }
        )

    def handle_save_episode_settings(self, body: dict[str, Any]) -> None:
        raw = body.get("settings", body)
        clean = self._sanitize_episode_settings(raw)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('episode_settings', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(clean, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "settings": clean, "has_tmdb_key": bool(clean["tmdb_api_key"]), "updated_at": ts})

    def _episode_row_to_dict(self, r: sqlite3.Row) -> dict[str, Any]:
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

    def _build_episodes_payload(self, conn: sqlite3.Connection, entry_id: int) -> dict[str, Any]:
        entry_row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if not entry_row:
            raise FileNotFoundError()
        ep_rows = conn.execute(
            "SELECT * FROM episodes WHERE entry_id = ? ORDER BY season ASC, episode_number ASC",
            (entry_id,),
        ).fetchall()
        eps = [self._episode_row_to_dict(r) for r in ep_rows]
        rated = [e for e in eps if e["rating"] > 0]
        watched_count = sum(1 for e in eps if e["watched"])
        avg = round(sum(e["rating"] for e in rated) / len(rated), 2) if rated else 0.0
        best = max(rated, key=lambda e: (e["rating"], -e["season"], -e["episode_number"])) if rated else None
        worst = min(rated, key=lambda e: (e["rating"], e["season"], e["episode_number"])) if rated else None
        return {
            "entry": row_to_dict(entry_row),
            "episodes": eps,
            "stats": {
                "total": len(eps),
                "watched": watched_count,
                "rated": len(rated),
                "avg_rating": avg,
                "best_episode": best,
                "worst_episode": worst,
            },
        }

    def _sync_entry_progress_from_episodes(self, conn: sqlite3.Connection, entry_id: int) -> None:
        row = conn.execute(
            "SELECT COUNT(*) AS total, SUM(CASE WHEN watched = 1 THEN 1 ELSE 0 END) AS w FROM episodes WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        ep_total = int(row["total"] or 0)
        ep_watched = int(row["w"] or 0)
        cur_entry = conn.execute("SELECT progress_total FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if not cur_entry:
            return
        new_total = max(float(cur_entry["progress_total"] or 0), float(ep_total))
        conn.execute(
            "UPDATE entries SET progress_current = ?, progress_total = ?, updated_at = ? WHERE id = ?",
            (ep_watched, new_total, now_iso(), entry_id),
        )

    def handle_list_episodes(self, entry_id: int) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                payload = self._build_episodes_payload(conn, entry_id)
            finally:
                conn.close()
        self.send_json(payload)

    def handle_upsert_episode(self, entry_id: int, body: dict[str, Any]) -> None:
        try:
            season = max(1, min(99, int(body.get("season", 1))))
            ep_num = max(1, min(5000, int(body.get("episode_number", 1))))
        except (TypeError, ValueError) as exc:
            raise ValueError("Geçersiz sezon veya bölüm numarası.") from exc

        title = str(body.get("title") or "").strip()[:160]
        try:
            rating = round(max(0.0, min(10.0, float(body.get("rating") or 0))), 1)
        except (TypeError, ValueError):
            rating = 0.0
        watched = 1 if body.get("watched") else 0
        # Giving a rating naturally implies watched unless explicitly forced unwatched
        if rating > 0 and "watched" not in body:
            watched = 1
        note = str(body.get("note") or "").strip()[:1000]
        air_date = _parse_mal_date(body.get("air_date"))
        try:
            runtime = max(0, min(600, int(body.get("runtime") or 0)))
        except (TypeError, ValueError):
            runtime = 0
        is_filler = 1 if body.get("is_filler") else 0
        is_recap = 1 if body.get("is_recap") else 0
        sync_progress = bool(body.get("sync_progress", False))
        ts = now_iso()

        with DB_LOCK:
            conn = get_db()
            try:
                exists = conn.execute("SELECT id FROM entries WHERE id = ?", (entry_id,)).fetchone()
                if not exists:
                    raise FileNotFoundError()
                conn.execute(
                    """
                    INSERT INTO episodes (
                        entry_id, season, episode_number, title, rating, watched, note,
                        air_date, runtime, is_filler, is_recap, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entry_id, season, episode_number) DO UPDATE SET
                        title = excluded.title,
                        rating = excluded.rating,
                        watched = excluded.watched,
                        note = excluded.note,
                        air_date = excluded.air_date,
                        runtime = excluded.runtime,
                        is_filler = excluded.is_filler,
                        is_recap = excluded.is_recap,
                        updated_at = excluded.updated_at
                    """,
                    (entry_id, season, ep_num, title, rating, watched, note, air_date, runtime, is_filler, is_recap, ts),
                )
                if sync_progress:
                    self._sync_entry_progress_from_episodes(conn, entry_id)
                conn.commit()
                payload = self._build_episodes_payload(conn, entry_id)
            finally:
                conn.close()
        self.send_json({"ok": True, **payload})

    def handle_bulk_episodes(self, entry_id: int, body: dict[str, Any]) -> None:
        ts = now_iso()
        added = 0
        to_insert: list[tuple[int, int, str]] = []

        if isinstance(body.get("episodes"), list):
            for item in body["episodes"][:1000]:
                if not isinstance(item, dict):
                    continue
                try:
                    s = max(1, min(99, int(item.get("season", 1))))
                    n = max(1, min(5000, int(item.get("episode_number", 1))))
                except (TypeError, ValueError):
                    continue
                t = str(item.get("title") or "").strip()[:160]
                to_insert.append((s, n, t))
        else:
            try:
                season = max(1, min(99, int(body.get("season", 1))))
                count = max(1, min(500, int(body.get("count", 12))))
                start_num = max(1, min(4500, int(body.get("start_number", 1))))
            except (TypeError, ValueError) as exc:
                raise ValueError("Geçersiz sezon/bölüm sayısı.") from exc
            for n in range(start_num, start_num + count):
                to_insert.append((season, n, ""))

        with DB_LOCK:
            conn = get_db()
            try:
                exists = conn.execute("SELECT id FROM entries WHERE id = ?", (entry_id,)).fetchone()
                if not exists:
                    raise FileNotFoundError()
                for s, n, t in to_insert:
                    cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO episodes (entry_id, season, episode_number, title, rating, watched, note, updated_at)
                        VALUES (?, ?, ?, ?, 0, 0, '', ?)
                        """,
                        (entry_id, s, n, t, ts),
                    )
                    if cur.rowcount > 0:
                        added += 1
                    elif t:
                        conn.execute(
                            "UPDATE episodes SET title = ? WHERE entry_id = ? AND season = ? AND episode_number = ? AND (title IS NULL OR title = '')",
                            (t, entry_id, s, n),
                        )
                conn.commit()
                payload = self._build_episodes_payload(conn, entry_id)
            finally:
                conn.close()
        self.send_json({"ok": True, "added": added, **payload})

    def handle_mark_episodes_up_to(self, entry_id: int, body: dict[str, Any]) -> None:
        try:
            season = max(1, int(body.get("season", 1)))
            ep_num = max(1, int(body.get("episode_number", 1)))
        except (TypeError, ValueError) as exc:
            raise ValueError("Geçersiz sezon veya bölüm numarası.") from exc
        sync_progress = bool(body.get("sync_progress", True))
        ts = now_iso()

        with DB_LOCK:
            conn = get_db()
            try:
                exists = conn.execute("SELECT id FROM entries WHERE id = ?", (entry_id,)).fetchone()
                if not exists:
                    raise FileNotFoundError()
                conn.execute(
                    """
                    UPDATE episodes
                    SET watched = 1, updated_at = ?
                    WHERE entry_id = ? AND (season < ? OR (season = ? AND episode_number <= ?))
                    """,
                    (ts, entry_id, season, season, ep_num),
                )
                if sync_progress:
                    self._sync_entry_progress_from_episodes(conn, entry_id)
                conn.commit()
                payload = self._build_episodes_payload(conn, entry_id)
            finally:
                conn.close()
        self.send_json({"ok": True, **payload})

    def handle_fetch_online_episodes(self, entry_id: int, body: dict[str, Any] | None = None) -> None:
        opts = body if isinstance(body, dict) else {}
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
                saved_cfg = self._load_episode_settings(conn)
            finally:
                conn.close()
        if not row:
            raise FileNotFoundError()
        entry = row_to_dict(row)
        if entry["category"] not in ("series", "anime"):
            raise ValueError("Bölüm çekme sadece Diziler ve Animeler için desteklenir.")

        fetch_titles = bool(opts.get("fetch_titles", saved_cfg["fetch_titles"]))
        fetch_dates = bool(opts.get("fetch_dates_runtime", saved_cfg["fetch_dates_runtime"]))
        fetch_filler = bool(opts.get("fetch_filler", saved_cfg["fetch_filler"]))
        overwrite_titles = bool(opts.get("overwrite_titles", False))
        source = str(opts.get("source") or "auto").strip()
        if source not in ("auto", "free", "tmdb"):
            source = "auto"

        tmdb_key = saved_cfg.get("tmdb_api_key", "")
        tmdb_lang = saved_cfg.get("tmdb_language", "tr-TR")
        if source == "tmdb" and not tmdb_key:
            raise ValueError("TMDB seçili ama Ayarlar'da TMDB API Key girilmemiş.")

        try:
            source_used, fetched = fetch_online_episodes(
                entry["category"],
                entry["title"],
                entry.get("external_id", ""),
                tmdb_api_key=tmdb_key,
                tmdb_language=tmdb_lang,
                source=source,
            )
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ValueError(f"İnternetten bölüm listesi çekilemedi: {exc}") from exc

        if not fetched:
            raise ValueError("Bu yapım için internetten bölüm listesi bulunamadı. Elle '+ Sezon/Bölüm Ekle' kullanabilirsin.")

        ts = now_iso()
        added = 0
        updated_meta = 0
        with DB_LOCK:
            conn = get_db()
            try:
                for ep in fetched:
                    ep_title = ep.get("title", "") if fetch_titles else ""
                    ep_air = ep.get("air_date", "") if fetch_dates else ""
                    ep_rt = int(ep.get("runtime") or 0) if fetch_dates else 0
                    ep_fill = 1 if (fetch_filler and ep.get("is_filler")) else 0
                    ep_recap = 1 if (fetch_filler and ep.get("is_recap")) else 0

                    cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO episodes (
                            entry_id, season, episode_number, title, rating, watched, note,
                            air_date, runtime, is_filler, is_recap, updated_at
                        )
                        VALUES (?, ?, ?, ?, 0, 0, '', ?, ?, ?, ?, ?)
                        """,
                        (entry_id, ep["season"], ep["episode_number"], ep_title, ep_air, ep_rt, ep_fill, ep_recap, ts),
                    )
                    if cur.rowcount > 0:
                        added += 1
                    else:
                        updates = []
                        params: list[Any] = []
                        if fetch_titles and ep_title:
                            if overwrite_titles:
                                updates.append("title = ?")
                                params.append(ep_title)
                            else:
                                updates.append("title = CASE WHEN title IS NULL OR title = '' THEN ? ELSE title END")
                                params.append(ep_title)
                        if fetch_dates:
                            if ep_air:
                                updates.append("air_date = CASE WHEN air_date IS NULL OR air_date = '' THEN ? ELSE air_date END")
                                params.append(ep_air)
                            if ep_rt > 0:
                                updates.append("runtime = CASE WHEN runtime IS NULL OR runtime = 0 THEN ? ELSE runtime END")
                                params.append(ep_rt)
                        if fetch_filler and (ep_fill or ep_recap):
                            updates.append("is_filler = CASE WHEN ? = 1 THEN 1 ELSE is_filler END")
                            params.append(ep_fill)
                            updates.append("is_recap = CASE WHEN ? = 1 THEN 1 ELSE is_recap END")
                            params.append(ep_recap)
                        if updates:
                            params.extend([entry_id, ep["season"], ep["episode_number"]])
                            u = conn.execute(
                                f"UPDATE episodes SET {', '.join(updates)} WHERE entry_id = ? AND season = ? AND episode_number = ?",
                                params,
                            )
                            if u.rowcount > 0:
                                updated_meta += 1
                conn.commit()
                payload = self._build_episodes_payload(conn, entry_id)
            finally:
                conn.close()
        self.send_json(
            {
                "ok": True,
                "source": source_used,
                "added": added,
                "updated_titles": updated_meta,
                "fetched": len(fetched),
                **payload,
            }
        )

    def handle_delete_episodes(self, entry_id: int, qs: dict[str, list[str]]) -> None:
        clear_all = (qs.get("all", [""])[0] or "").strip() == "1"
        season_raw = (qs.get("season", [""])[0] or "").strip()
        ep_raw = (qs.get("episode", [""])[0] or "").strip()

        with DB_LOCK:
            conn = get_db()
            try:
                exists = conn.execute("SELECT id FROM entries WHERE id = ?", (entry_id,)).fetchone()
                if not exists:
                    raise FileNotFoundError()
                if clear_all:
                    conn.execute("DELETE FROM episodes WHERE entry_id = ?", (entry_id,))
                elif season_raw.isdigit() and ep_raw.isdigit():
                    conn.execute(
                        "DELETE FROM episodes WHERE entry_id = ? AND season = ? AND episode_number = ?",
                        (entry_id, int(season_raw), int(ep_raw)),
                    )
                elif season_raw.isdigit():
                    conn.execute(
                        "DELETE FROM episodes WHERE entry_id = ? AND season = ?",
                        (entry_id, int(season_raw)),
                    )
                else:
                    raise ValueError("Silinecek sezon veya bölüm belirtilmedi.")
                conn.commit()
                payload = self._build_episodes_payload(conn, entry_id)
            finally:
                conn.close()
        self.send_json({"ok": True, **payload})

    def handle_youtube_resolve(self, body: dict[str, Any]) -> None:
        url = str(body.get("url") or "").strip()
        if not url:
            raise ValueError("YouTube linki boş bırakılamaz.")
        info = resolve_youtube_video(url)
        self.send_json({"ok": True, **info})

    def _gif_row_to_dict(self, r: sqlite3.Row) -> dict[str, Any]:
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

    def _sanitize_gif_payload(self, data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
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

    def handle_list_gifs(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                rows = conn.execute("SELECT * FROM gifs ORDER BY updated_at DESC, id DESC").fetchall()
            finally:
                conn.close()
        self.send_json({"gifs": [self._gif_row_to_dict(r) for r in rows]})

    def handle_create_gif(self, body: dict[str, Any]) -> None:
        clean = self._sanitize_gif_payload(body, partial=False)
        ts = now_iso()
        with DB_LOCK:
            conn = get_db()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO gifs (title, gif_url, source_url, tags, notes, favorite, width, height, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean["title"],
                        clean["gif_url"],
                        clean["source_url"],
                        clean["tags"],
                        clean["notes"],
                        clean["favorite"],
                        clean.get("width", 0),
                        clean.get("height", 0),
                        ts,
                        ts,
                    ),
                )
                gid = cur.lastrowid
                conn.commit()
                row = conn.execute("SELECT * FROM gifs WHERE id = ?", (gid,)).fetchone()
            finally:
                conn.close()
        self.send_json({"gif": self._gif_row_to_dict(row)}, status=201)

    def handle_update_gif(self, gif_id: int, body: dict[str, Any], partial: bool) -> None:
        clean = self._sanitize_gif_payload(body, partial=partial)
        if not clean:
            raise ValueError("Güncellenecek alan yok.")
        clean["updated_at"] = now_iso()
        cols = ", ".join(f"{k} = ?" for k in clean.keys())
        vals = list(clean.values()) + [gif_id]
        with DB_LOCK:
            conn = get_db()
            try:
                exists = conn.execute("SELECT id FROM gifs WHERE id = ?", (gif_id,)).fetchone()
                if not exists:
                    raise FileNotFoundError()
                conn.execute(f"UPDATE gifs SET {cols} WHERE id = ?", vals)
                conn.commit()
                row = conn.execute("SELECT * FROM gifs WHERE id = ?", (gif_id,)).fetchone()
            finally:
                conn.close()
        self.send_json({"gif": self._gif_row_to_dict(row)})

    def handle_delete_gif(self, gif_id: int) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute("DELETE FROM gifs WHERE id = ?", (gif_id,))
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "deleted_id": gif_id})

    def handle_upload_gif(self, body: dict[str, Any]) -> None:
        data_url = str(body.get("data_url") or "").strip()
        m = re.match(r"^data:image/(gif|webp|png|jpeg|jpg);base64,(.+)$", data_url, re.IGNORECASE | re.DOTALL)
        if not m:
            raise ValueError("Geçerli bir GIF veya WebP görseli seçin.")
        ext_name = m.group(1).lower()
        ext = ".jpg" if ext_name in ("jpg", "jpeg") else f".{ext_name}"
        try:
            raw = base64.b64decode(m.group(2))
        except Exception as exc:
            raise ValueError("GIF çözümlenemedi.") from exc
        gif_url, w, h = save_gif_bytes(raw, ext)
        self.send_json({"gif_url": gif_url, "width": w, "height": h, "cached": True})

    def handle_cache_gif(self, body: dict[str, Any]) -> None:
        url = str(body.get("url") or "").strip()
        if not url:
            raise ValueError("GIF URL'si gerekli.")
        local_url, w, h, resolved = cache_remote_gif(url)
        self.send_json({"gif_url": local_url, "source_url": url, "resolved_url": resolved, "width": w, "height": h, "cached": True})

    def handle_serve_gif(self, filename: str) -> None:
        if not filename or ".." in filename or "/" in filename or "\\" in filename:
            raise FileNotFoundError()
        target = GIFS_DIR / filename
        if not target.is_file():
            raise FileNotFoundError()
        ctype, _ = mimetypes.guess_type(str(target))
        self.send_bytes(target.read_bytes(), ctype or "image/gif", cache_max_age=604800)

    def handle_upload_cover(self, body: dict[str, Any]) -> None:
        data_url = str(body.get("data_url", "")).strip()
        m = re.match(r"^data:image/(png|jpeg|jpg|webp|gif);base64,(.+)$", data_url, re.IGNORECASE | re.DOTALL)
        if not m:
            raise ValueError("Geçerli bir PNG, JPG, WEBP veya GIF görseli seçin.")
        ext_name = m.group(1).lower()
        ext = ".jpg" if ext_name in ("jpg", "jpeg") else f".{ext_name}"
        try:
            raw = base64.b64decode(m.group(2))
        except Exception as exc:
            raise ValueError("Görsel çözümlenemedi.") from exc
        cover_url = save_cover_bytes(raw, ext)
        self.send_json({"cover_url": cover_url})

    def handle_cache_cover(self, body: dict[str, Any]) -> None:
        url = str(body.get("url", "")).strip()
        fallback_url = str(body.get("fallback_url", "")).strip()
        fallback_urls = body.get("fallback_urls") or []
        prefer_vertical = body.get("prefer_vertical", True) is not False
        if not url:
            raise ValueError("URL gerekli.")
        candidates = [url]
        if isinstance(fallback_urls, list):
            for fu in fallback_urls:
                s = str(fu or "").strip()
                if s and s not in candidates:
                    candidates.append(s)
        if fallback_url and fallback_url not in candidates:
            candidates.append(fallback_url)

        best_fallback: dict[str, Any] | None = None
        for cand in candidates:
            try:
                info = fetch_cover_candidate(cand, timeout=6.5)
                if not prefer_vertical or info["orientation"] == "vertical":
                    local_url = save_cover_bytes(info["raw"], info["ext"])
                    self.send_json(
                        {
                            "cover_url": local_url,
                            "cached": True,
                            "width": info["width"],
                            "height": info["height"],
                            "orientation": info["orientation"],
                        }
                    )
                    return
                # Valid non-vertical image: keep highest resolution fallback while checking remaining candidates for vertical
                if best_fallback is None or (info["width"] * info["height"]) > (best_fallback["width"] * best_fallback["height"]):
                    best_fallback = info
            except Exception:
                continue

        if best_fallback is not None:
            local_url = save_cover_bytes(best_fallback["raw"], best_fallback["ext"])
            self.send_json(
                {
                    "cover_url": local_url,
                    "cached": True,
                    "width": best_fallback["width"],
                    "height": best_fallback["height"],
                    "orientation": best_fallback["orientation"],
                }
            )
            return

        # Fallback to original URL if offline/blocked
        self.send_json({"cover_url": fallback_url or url, "cached": False, "orientation": "unknown"})

    def handle_image_proxy(self, target_url: str) -> None:
        if not target_url:
            raise ValueError("URL gerekli.")
        try:
            raw, ctype = fetch_url_bytes(target_url, timeout=8.0)
            if not ctype.lower().startswith("image/"):
                ctype = "image/jpeg"
            self.send_bytes(raw, ctype, status=200, cache_max_age=86400)
        except Exception as exc:
            self.send_json({"error": f"Görsel alınamadı: {exc}"}, status=502)

    def handle_online_search(self, category: str, query: str) -> None:
        if category not in VALID_CATEGORIES:
            raise ValueError("Geçersiz kategori.")
        if not query:
            self.send_json({"results": []})
            return
        try:
            results = search_online_media(category, query)
            self.send_json({"results": results, "online": True})
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self.send_json(
                {
                    "results": [],
                    "online": False,
                    "error": f"İnternet araması yapılamadı (çevrimdışı veya servis yanıt vermedi): {exc}",
                },
                status=200,
            )

    def handle_serve_cover(self, filename: str) -> None:
        if not filename or ".." in filename or "/" in filename or "\\" in filename:
            raise FileNotFoundError()
        target = COVERS_DIR / filename
        if not target.is_file():
            raise FileNotFoundError()
        ctype, _ = mimetypes.guess_type(str(target))
        self.send_bytes(target.read_bytes(), ctype or "image/jpeg", cache_max_age=604800)

    def handle_export_json(self) -> None:
        with DB_LOCK:
            conn = get_db()
            try:
                entries = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM entries ORDER BY id ASC").fetchall()
                ]
                tiers = [
                    {
                        "list_key": r["list_key"],
                        "title": r["title"],
                        "tiers": json.loads(r["tiers_json"]),
                        "placements": json.loads(r["placements_json"]),
                        "updated_at": r["updated_at"],
                    }
                    for r in conn.execute("SELECT * FROM tier_lists").fetchall()
                ]
                award_lists = [
                    {
                        "list_key": r["list_key"],
                        "title": r["title"],
                        "subtitle": r["subtitle"] or "",
                        "awards": json.loads(r["awards_json"]),
                        "updated_at": r["updated_at"],
                    }
                    for r in conn.execute("SELECT * FROM award_lists").fetchall()
                ]
                settings_rows = conn.execute("SELECT setting_key, value_json FROM settings").fetchall()
                settings_map = {}
                for r in settings_rows:
                    val = json.loads(r["value_json"])
                    if r["setting_key"] == "episode_settings" and isinstance(val, dict):
                        # Never leak personal TMDB API key into exported JSON backup files
                        val = dict(val)
                        val["tmdb_api_key"] = ""
                    settings_map[r["setting_key"]] = val
                episodes_out = [
                    self._episode_row_to_dict(r)
                    for r in conn.execute("SELECT * FROM episodes ORDER BY entry_id ASC, season ASC, episode_number ASC").fetchall()
                ]
                gifs_out = [
                    self._gif_row_to_dict(r)
                    for r in conn.execute("SELECT * FROM gifs ORDER BY id ASC").fetchall()
                ]
            finally:
                conn.close()
        payload = {
            "app": APP_NAME,
            "version": 5,
            "exported_at": now_iso(),
            "entries": entries,
            "episodes": episodes_out,
            "gifs": gifs_out,
            "tier_lists": tiers,
            "award_lists": award_lists,
            "settings": settings_map,
        }
        self.send_json(payload)

    def handle_import_json(self, body: dict[str, Any]) -> None:
        mode = str(body.get("mode", "merge")).strip()  # merge or replace
        data = body.get("data")
        if not isinstance(data, dict):
            raise ValueError("Geçersiz yedek dosyası.")
        entries = data.get("entries", [])
        episodes_in = data.get("episodes", [])
        gifs_in = data.get("gifs", [])
        tier_lists = data.get("tier_lists", [])
        award_lists = data.get("award_lists", [])
        settings_map = data.get("settings", {})
        if not isinstance(entries, list):
            raise ValueError("entries listesi bulunamadı.")

        ts = now_iso()
        imported_count = 0
        id_map: dict[int, int] = {}

        with DB_LOCK:
            conn = get_db()
            try:
                if mode == "replace":
                    conn.execute("DELETE FROM episodes")
                    conn.execute("DELETE FROM entries")
                    conn.execute("DELETE FROM gifs")
                    conn.execute("DELETE FROM tier_lists")
                    conn.execute("DELETE FROM award_lists")

                for item in entries:
                    if not isinstance(item, dict):
                        continue
                    try:
                        clean = sanitize_entry_payload(item, partial=False)
                    except ValueError:
                        continue
                    old_id = item.get("id")
                    cur = conn.execute(
                        """
                        INSERT INTO entries (
                            title, category, status, start_date, end_date,
                            progress_current, progress_total, progress_unit,
                            rating, platform_meta, notes, cover_url, favorite,
                            external_id, source_url, tags, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            clean["title"],
                            clean["category"],
                            clean["status"],
                            clean["start_date"],
                            clean["end_date"],
                            clean["progress_current"],
                            clean["progress_total"],
                            clean["progress_unit"],
                            clean["rating"],
                            clean["platform_meta"],
                            clean["notes"],
                            clean["cover_url"],
                            clean["favorite"],
                            clean.get("external_id", ""),
                            clean.get("source_url", ""),
                            clean.get("tags", ""),
                            str(item.get("created_at") or ts),
                            str(item.get("updated_at") or ts),
                        ),
                    )
                    if isinstance(old_id, int):
                        id_map[old_id] = int(cur.lastrowid)
                    imported_count += 1

                if isinstance(episodes_in, list):
                    for ep in episodes_in:
                        if not isinstance(ep, dict):
                            continue
                        orig_eid = ep.get("entry_id")
                        mapped_eid = id_map.get(orig_eid) if isinstance(orig_eid, int) else None
                        if not mapped_eid:
                            continue
                        try:
                            s = max(1, int(ep.get("season", 1)))
                            n = max(1, int(ep.get("episode_number", 1)))
                            r_val = round(max(0.0, min(10.0, float(ep.get("rating") or 0))), 1)
                        except (TypeError, ValueError):
                            continue
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO episodes (
                                entry_id, season, episode_number, title, rating, watched, note,
                                air_date, runtime, is_filler, is_recap, updated_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                mapped_eid,
                                s,
                                n,
                                str(ep.get("title") or "")[:160],
                                r_val,
                                1 if ep.get("watched") else 0,
                                str(ep.get("note") or "")[:1000],
                                _parse_mal_date(ep.get("air_date")),
                                max(0, int(ep.get("runtime") or 0)),
                                1 if ep.get("is_filler") else 0,
                                1 if ep.get("is_recap") else 0,
                                str(ep.get("updated_at") or ts),
                            ),
                        )

                if isinstance(gifs_in, list):
                    for g in gifs_in:
                        if not isinstance(g, dict):
                            continue
                        try:
                            clean_g = self._sanitize_gif_payload(g, partial=False)
                        except ValueError:
                            continue
                        conn.execute(
                            """
                            INSERT INTO gifs (title, gif_url, source_url, tags, notes, favorite, width, height, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                clean_g["title"],
                                clean_g["gif_url"],
                                clean_g["source_url"],
                                clean_g["tags"],
                                clean_g["notes"],
                                clean_g["favorite"],
                                clean_g.get("width", 0),
                                clean_g.get("height", 0),
                                str(g.get("created_at") or ts),
                                str(g.get("updated_at") or ts),
                            ),
                        )

                if isinstance(tier_lists, list):
                    for tl in tier_lists:
                        if not isinstance(tl, dict) or not tl.get("list_key"):
                            continue
                        placements = tl.get("placements") or {}
                        remapped_placements: dict[str, list[int]] = {}
                        for tid, ids in placements.items():
                            if isinstance(ids, list):
                                remapped_placements[str(tid)] = [
                                    id_map.get(i, i) for i in ids if isinstance(i, int)
                                ]
                        conn.execute(
                            """
                            INSERT INTO tier_lists (list_key, title, tiers_json, placements_json, updated_at)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(list_key) DO UPDATE SET
                                title = excluded.title,
                                tiers_json = excluded.tiers_json,
                                placements_json = excluded.placements_json,
                                updated_at = excluded.updated_at
                            """,
                            (
                                str(tl["list_key"]),
                                str(tl.get("title", "")),
                                json.dumps(tl.get("tiers") or DEFAULT_TIERS, ensure_ascii=False),
                                json.dumps(remapped_placements, ensure_ascii=False),
                                str(tl.get("updated_at") or ts),
                            ),
                        )

                if isinstance(award_lists, list):
                    for al in award_lists:
                        if not isinstance(al, dict) or not al.get("list_key"):
                            continue
                        remapped_awards = []
                        for aw in al.get("awards") or []:
                            if not isinstance(aw, dict):
                                continue
                            wid = aw.get("winner_id")
                            new_wid = id_map.get(wid, wid) if isinstance(wid, int) else None
                            nids = aw.get("nominee_ids") or []
                            new_nids = [id_map.get(n, n) for n in nids if isinstance(n, int)]
                            remapped_awards.append(
                                {
                                    "id": str(aw.get("id") or f"aw_{len(remapped_awards)}"),
                                    "title": str(aw.get("title") or ""),
                                    "icon": str(aw.get("icon") or "🏆"),
                                    "winner_id": new_wid,
                                    "nominee_ids": new_nids,
                                    "note": str(aw.get("note") or ""),
                                }
                            )
                        conn.execute(
                            """
                            INSERT INTO award_lists (list_key, title, subtitle, awards_json, updated_at)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(list_key) DO UPDATE SET
                                title = excluded.title,
                                subtitle = excluded.subtitle,
                                awards_json = excluded.awards_json,
                                updated_at = excluded.updated_at
                            """,
                            (
                                str(al["list_key"]),
                                str(al.get("title", "")),
                                str(al.get("subtitle", "")),
                                json.dumps(remapped_awards, ensure_ascii=False),
                                str(al.get("updated_at") or ts),
                            ),
                        )

                if isinstance(settings_map, dict):
                    for skey, sval in settings_map.items():
                        if skey == "search_engines" and isinstance(sval, dict):
                            try:
                                cleaned_se = self._sanitize_search_engines(sval)
                            except ValueError:
                                continue
                            conn.execute(
                                """
                                INSERT INTO settings (setting_key, value_json, updated_at)
                                VALUES ('search_engines', ?, ?)
                                ON CONFLICT(setting_key) DO UPDATE SET
                                    value_json = excluded.value_json,
                                    updated_at = excluded.updated_at
                                """,
                                (json.dumps(cleaned_se, ensure_ascii=False), ts),
                            )
                        elif skey == "widget_config" and isinstance(sval, dict):
                            try:
                                cleaned_wc = self._sanitize_widget_config(sval)
                            except ValueError:
                                continue
                            conn.execute(
                                """
                                INSERT INTO settings (setting_key, value_json, updated_at)
                                VALUES ('widget_config', ?, ?)
                                ON CONFLICT(setting_key) DO UPDATE SET
                                    value_json = excluded.value_json,
                                    updated_at = excluded.updated_at
                                """,
                                (json.dumps(cleaned_wc, ensure_ascii=False), ts),
                            )
                conn.commit()
            finally:
                conn.close()

        self.send_json({"ok": True, "imported_count": imported_count})

    def handle_seed_sample(self) -> None:
        samples = get_sample_entries()
        ts = now_iso()
        added = 0
        with DB_LOCK:
            conn = get_db()
            try:
                for item in samples:
                    clean = sanitize_entry_payload(item, partial=False)
                    conn.execute(
                        """
                        INSERT INTO entries (
                            title, category, status, start_date, end_date,
                            progress_current, progress_total, progress_unit,
                            rating, platform_meta, notes, cover_url, favorite,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            clean["title"],
                            clean["category"],
                            clean["status"],
                            clean["start_date"],
                            clean["end_date"],
                            clean["progress_current"],
                            clean["progress_total"],
                            clean["progress_unit"],
                            clean["rating"],
                            clean["platform_meta"],
                            clean["notes"],
                            clean["cover_url"],
                            clean["favorite"],
                            ts,
                            ts,
                        ),
                    )
                    added += 1
                conn.commit()
            finally:
                conn.close()
        self.send_json({"ok": True, "added": added})

    def handle_static(self, req_path: str) -> None:
        if req_path in ("/", ""):
            rel = "index.html"
        elif req_path in ("/widget", "/widget/"):
            rel = "widget.html"
        else:
            rel = req_path.lstrip("/")
        if ".." in rel:
            raise FileNotFoundError()
        target = (STATIC_DIR / rel).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            raise FileNotFoundError()
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif target.suffix == ".svg":
            ctype = "image/svg+xml"
        self.send_bytes(target.read_bytes(), ctype or "application/octet-stream")


def find_chromium_app_browser() -> str | None:
    """Windows'ta Edge veya Chrome çalıştırılabilir dosyasını bulur (--app masaüstü pencere modu için)."""
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def is_app_already_running(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=0.8) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(data.get("ok") and data.get("app") == APP_NAME)
    except Exception:
        return False
    return False


def pick_available_port(host: str, preferred: int) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 30)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return 0


def launch_window(url: str, mode: str = "app") -> subprocess.Popen | None:
    """Uygulamayı masaüstü penceresi (--app) veya varsayılan tarayıcıda açar."""
    if mode == "app":
        browser = find_chromium_app_browser()
        if browser:
            profile_dir = DATA_DIR / "window_profile"
            profile_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                browser,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1380,880",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
            ]
            try:
                return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
    webbrowser.open(url)
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--mode", choices=["app", "browser", "server"], default="app")
    args = parser.parse_args()

    init_db()

    # Uygulama zaten çalışıyorsa yeni sunucu açmadan sadece pencereyi aç
    if args.mode != "server" and is_app_already_running(args.host, args.port):
        url = f"http://{args.host}:{args.port}/"
        launch_window(url, mode=args.mode)
        return

    port = pick_available_port(args.host, args.port)
    httpd = ThreadingHTTPServer((args.host, port), AppHandler)
    actual_port = httpd.server_address[1]
    SERVER_REF["httpd"] = httpd
    url = f"http://{args.host}:{actual_port}/"

    print(f"{APP_NAME} başlatıldı: {url}", flush=True)

    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    try:
        if args.mode == "server":
            server_thread.join()
        else:
            proc = launch_window(url, mode=args.mode)
            if proc is not None:
                # Masaüstü penceresi kapatıldığında sunucuyu da temizce kapat
                proc.wait()
                httpd.shutdown()
            else:
                server_thread.join()
    except KeyboardInterrupt:
        httpd.shutdown()
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
