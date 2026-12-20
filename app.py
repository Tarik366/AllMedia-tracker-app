#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Medya Günlüğü — Yerel Oyun, Film, Dizi, Anime, Manga ve Kitap Takip Uygulaması
Sıfır dış bağımlılık: Python 3.12 + SQLite3 + Modern Yerel Arayüz
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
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
DB_PATH = DATA_DIR / "media_tracker.db"

VALID_CATEGORIES = {"game", "movie", "series", "anime", "manga", "book"}
VALID_STATUSES = {"in_progress", "completed", "planned", "on_hold", "dropped"}
DEFAULT_TIERS = [
    {"id": "S", "label": "S", "color": "#ff595e"},
    {"id": "A", "label": "A", "color": "#ff924c"},
    {"id": "B", "label": "B", "color": "#ffca3a"},
    {"id": "C", "label": "C", "color": "#8ac926"},
    {"id": "D", "label": "D", "color": "#1982c4"},
    {"id": "F", "label": "F", "color": "#8b5cf6"},
]

DB_LOCK = threading.Lock()
SERVER_REF: dict[str, Any] = {"httpd": None}


def ensure_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COVERS_DIR.mkdir(parents=True, exist_ok=True)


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
                """
            )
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
    }.get(category, "birim")


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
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


def cache_remote_cover(url: str) -> str:
    raw, ctype = fetch_url_bytes(url, timeout=8.0)
    ext = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(ctype.lower(), ".jpg")
    if not ctype.lower().startswith("image/"):
        # Infer from URL path if header is generic
        path_ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if path_ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            ext = path_ext
        else:
            raise ValueError("URL geçerli bir görsel döndürmedi.")
    return save_cover_bytes(raw, ext)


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
                or imgs.get("jpg", {}).get("image_url")
                or ""
            )
            studios = ", ".join(s.get("name", "") for s in item.get("studios", []) if s.get("name"))
            year = item.get("year") or (item.get("aired", {}).get("prop", {}).get("from", {}).get("year"))
            results.append(
                {
                    "title": item.get("title") or item.get("title_english") or "",
                    "subtitle": f"{year or ''}{' · ' if year and studios else ''}{studios}".strip(),
                    "cover_url": cover,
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
                or imgs.get("jpg", {}).get("image_url")
                or ""
            )
            authors = ", ".join(a.get("name", "") for a in item.get("authors", []) if a.get("name"))
            results.append(
                {
                    "title": item.get("title") or item.get("title_english") or "",
                    "subtitle": authors,
                    "cover_url": cover,
                    "progress_total": item.get("chapters") or 0,
                    "progress_unit": "bölüm",
                    "platform_meta": authors,
                }
            )

    elif category == "book":
        raw, _ = fetch_url_bytes(
            f"https://openlibrary.org/search.json?q={encoded}&limit=8&fields=title,author_name,cover_i,first_publish_year,number_of_pages_median",
            timeout=7.0,
        )
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for doc in payload.get("docs", [])[:8]:
            cover_id = doc.get("cover_i")
            cover = f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else ""
            authors = ", ".join(doc.get("author_name", [])[:2])
            year = doc.get("first_publish_year") or ""
            results.append(
                {
                    "title": doc.get("title") or "",
                    "subtitle": f"{year}{' · ' if year and authors else ''}{authors}".strip(),
                    "cover_url": cover,
                    "progress_total": doc.get("number_of_pages_median") or 0,
                    "progress_unit": "sayfa",
                    "platform_meta": authors,
                }
            )

    elif category == "series":
        raw, _ = fetch_url_bytes(f"https://api.tvmaze.com/search/shows?q={encoded}", timeout=7.0)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for entry in payload[:8]:
            show = entry.get("show", {})
            img = show.get("image") or {}
            cover = img.get("original") or img.get("medium") or ""
            network = (show.get("network") or show.get("webChannel") or {}).get("name", "")
            premiered = (show.get("premiered") or "")[:4]
            results.append(
                {
                    "title": show.get("name") or "",
                    "subtitle": f"{premiered}{' · ' if premiered and network else ''}{network}".strip(),
                    "cover_url": cover,
                    "progress_total": 0,
                    "progress_unit": "bölüm",
                    "platform_meta": network,
                }
            )

    elif category == "movie":
        raw, _ = fetch_url_bytes(
            f"https://itunes.apple.com/search?term={encoded}&media=movie&limit=8",
            timeout=7.0,
        )
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for item in payload.get("results", [])[:8]:
            art = item.get("artworkUrl100") or ""
            cover = art.replace("100x100bb", "600x900bb") if art else ""
            director = item.get("artistName") or ""
            year = (item.get("releaseDate") or "")[:4]
            mins = round((item.get("trackTimeMillis") or 0) / 60000) if item.get("trackTimeMillis") else 0
            results.append(
                {
                    "title": item.get("trackName") or "",
                    "subtitle": f"{year}{' · ' if year and director else ''}{director}".strip(),
                    "cover_url": cover,
                    "progress_total": mins,
                    "progress_unit": "dk",
                    "platform_meta": director,
                }
            )

    elif category == "game":
        raw, _ = fetch_url_bytes(
            f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US",
            timeout=7.0,
        )
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        for item in payload.get("items", [])[:8]:
            appid = item.get("id")
            # Steam portrait library cover works for most titles; try 2x portrait, 1x portrait, then sharp header before tiny_image
            if appid:
                cover = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg"
                fallbacks = [
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
                    f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg",
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg",
                    item.get("tiny_image") or "",
                ]
            else:
                cover = item.get("tiny_image") or ""
                fallbacks = []
            fallback = fallbacks[0] if fallbacks else ""
            results.append(
                {
                    "title": item.get("name") or "",
                    "subtitle": "Steam / PC",
                    "cover_url": cover,
                    "fallback_cover_url": fallback,
                    "fallback_cover_urls": [u for u in fallbacks if u],
                    "progress_total": 0,
                    "progress_unit": "saat",
                    "platform_meta": "PC",
                }
            )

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
                entry_id = self._parse_id(path, "/api/entries/")
                self.handle_delete_entry(entry_id)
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
            finally:
                conn.close()
        self.send_json({"entries": [row_to_dict(r) for r in rows]})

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

        for cand in candidates:
            try:
                local_url = cache_remote_cover(cand)
                self.send_json({"cover_url": local_url, "cached": True})
                return
            except Exception:
                continue
        # Fallback to original URL if offline/blocked
        self.send_json({"cover_url": fallback_url or url, "cached": False})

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
            finally:
                conn.close()
        payload = {
            "app": APP_NAME,
            "version": 2,
            "exported_at": now_iso(),
            "entries": entries,
            "tier_lists": tiers,
            "award_lists": award_lists,
        }
        self.send_json(payload)

    def handle_import_json(self, body: dict[str, Any]) -> None:
        mode = str(body.get("mode", "merge")).strip()  # merge or replace
        data = body.get("data")
        if not isinstance(data, dict):
            raise ValueError("Geçersiz yedek dosyası.")
        entries = data.get("entries", [])
        tier_lists = data.get("tier_lists", [])
        award_lists = data.get("award_lists", [])
        if not isinstance(entries, list):
            raise ValueError("entries listesi bulunamadı.")

        ts = now_iso()
        imported_count = 0
        id_map: dict[int, int] = {}

        with DB_LOCK:
            conn = get_db()
            try:
                if mode == "replace":
                    conn.execute("DELETE FROM entries")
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
                            str(item.get("created_at") or ts),
                            str(item.get("updated_at") or ts),
                        ),
                    )
                    if isinstance(old_id, int):
                        id_map[old_id] = int(cur.lastrowid)
                    imported_count += 1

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
        rel = "index.html" if req_path in ("/", "") else req_path.lstrip("/")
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
