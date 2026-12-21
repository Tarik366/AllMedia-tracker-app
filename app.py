#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Medya Günlüğü — Yerel Oyun, Film, Dizi, Anime, Manga, Kitap, YouTube & GIF Takip Uygulaması
Sıfır dış bağımlılık (çekirdek): Python 3.10+ + SQLite3 + Modüler Yerel Arayüz
"""

from __future__ import annotations

from backend.config import (
    APP_NAME,
    BASE_DIR,
    COVERS_DIR,
    DATA_DIR,
    DB_PATH,
    DEFAULT_EPISODE_SETTINGS,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_SEARCH_ENGINES,
    DEFAULT_TIERS,
    DEFAULT_WIDGET_CONFIG,
    GIFS_DIR,
    STATIC_DIR,
)
from backend.db import DB_LOCK, get_db, init_db, now_iso
from backend.launcher import (
    find_chromium_app_browser,
    is_app_already_running,
    launch_window,
    pick_available_port,
    run_app,
)
from backend.media_utils import classify_orientation, extract_youtube_id, get_image_dimensions
from backend.router import SERVER_REF, AppHandler

__all__ = [
    "APP_NAME",
    "BASE_DIR",
    "COVERS_DIR",
    "DATA_DIR",
    "DB_LOCK",
    "DB_PATH",
    "DEFAULT_EPISODE_SETTINGS",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "DEFAULT_SEARCH_ENGINES",
    "DEFAULT_TIERS",
    "DEFAULT_WIDGET_CONFIG",
    "GIFS_DIR",
    "SERVER_REF",
    "STATIC_DIR",
    "AppHandler",
    "classify_orientation",
    "extract_youtube_id",
    "find_chromium_app_browser",
    "get_db",
    "get_image_dimensions",
    "init_db",
    "is_app_already_running",
    "launch_window",
    "now_iso",
    "pick_available_port",
    "run_app",
]


if __name__ == "__main__":
    run_app()
