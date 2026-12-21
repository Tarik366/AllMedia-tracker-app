# -*- coding: utf-8 -*-
"""Masaüstü uygulama penceresi (--mode app) başlatıcı ve yerel port yardımcıları."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import webbrowser
from http.server import ThreadingHTTPServer
from typing import Any

from . import config, db
from .router import SERVER_REF, AppHandler


def _query_windows_app_paths(exe_names: tuple[str, ...]) -> list[str]:
    """Windows Kayıt Defteri (App Paths) üzerinden kurulu Chromium tarayıcılarını bulur."""
    if os.name != "nt":
        return []
    found: list[str] = []
    try:
        import winreg  # type: ignore
    except Exception:
        return found

    roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    for exe in exe_names:
        subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
        for root in roots:
            try:
                with winreg.OpenKey(root, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, "")
                    p = str(val or "").strip().strip('"')
                    if p and os.path.isfile(p) and p not in found:
                        found.append(p)
            except OSError:
                continue
    return found


def find_chromium_app_browser() -> str | None:
    """--app= bağımsız masaüstü penceresini destekleyen Chromium tabanlı tarayıcıyı bulur."""
    candidates: list[str | None] = []

    if os.name == "nt":
        # 1. Windows Registry App Paths (custom drives & standard installs)
        candidates.extend(
            _query_windows_app_paths(
                ("msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe", "chromium.exe", "opera.exe")
            )
        )
        # 2. Standard Windows directories across ProgramFiles / LocalAppData
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        rel_paths = [
            (pf86, r"Microsoft\Edge\Application\msedge.exe"),
            (pf, r"Microsoft\Edge\Application\msedge.exe"),
            (local, r"Microsoft\Edge\Application\msedge.exe"),
            (pf, r"Google\Chrome\Application\chrome.exe"),
            (pf86, r"Google\Chrome\Application\chrome.exe"),
            (local, r"Google\Chrome\Application\chrome.exe"),
            (pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            (pf86, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            (local, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            (local, r"Vivaldi\Application\vivaldi.exe"),
            (pf, r"Vivaldi\Application\vivaldi.exe"),
            (local, r"Chromium\Application\chrome.exe"),
            (local, r"Programs\Opera\opera.exe"),
            (local, r"Programs\Opera GX\opera.exe"),
        ]
        for base, rel in rel_paths:
            if base:
                candidates.append(os.path.join(base, rel))

    # 3. PATH lookup (Windows + Linux + macOS)
    for name in (
        "msedge",
        "microsoft-edge",
        "chrome",
        "google-chrome",
        "brave",
        "brave-browser",
        "vivaldi",
        "chromium",
        "chromium-browser",
    ):
        candidates.append(shutil.which(name))

    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def is_app_already_running(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=0.8) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(data.get("ok") and data.get("app") == config.APP_NAME)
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


def build_chromium_app_command(browser: str, url: str) -> list[str]:
    profile_dir = config.DATA_DIR / "window_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    return [
        browser,
        f"--app={url}",
        "--new-window",
        f"--user-data-dir={profile_dir}",
        "--window-size=1380,880",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]


def launch_pywebview_window(url: str) -> bool:
    """Chromium tarayıcı yoksa (veya --engine webview seçildiyse) pywebview ile yerel pencere açar."""
    try:
        import webview  # type: ignore
    except Exception:
        return False
    try:
        webview.create_window(
            config.APP_NAME,
            url,
            width=1380,
            height=880,
            min_size=(960, 640),
            background_color="#0b1120",
        )
        webview.start(gui="edgechromium" if os.name == "nt" else None)
        return True
    except Exception:
        return False


def launch_window(url: str, mode: str = "app", engine: str = "auto") -> subprocess.Popen[Any] | None:
    """
    mode == "app": Bağımsız masaüstü uygulama penceresi açar (--app= Chromium penceresi).
    mode == "browser": Varsayılan web tarayıcısında yeni sekme açar.
    """
    norm_mode = str(mode or "app").strip().lower()
    norm_engine = str(engine or "auto").strip().lower()

    if norm_mode == "app":
        if norm_engine in ("auto", "chromium"):
            browser = find_chromium_app_browser()
            if browser:
                cmd = build_chromium_app_command(browser, url)
                try:
                    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass
        # If no Chromium browser was launched in app mode, let caller try pywebview before falling back
        return None

    webbrowser.open(url)
    return None


def run_app() -> None:
    parser = argparse.ArgumentParser(description=config.APP_NAME)
    parser.add_argument("--host", default=config.DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    parser.add_argument("--mode", choices=["app", "browser", "server"], default="app")
    parser.add_argument("--engine", choices=["auto", "chromium", "webview"], default="auto")
    args = parser.parse_args()

    mode = str(args.mode or "app").strip().lower()
    engine = str(args.engine or "auto").strip().lower()

    db.init_db()

    if mode != "server" and is_app_already_running(args.host, args.port):
        url = f"http://{args.host}:{args.port}/"
        if mode == "app":
            proc = launch_window(url, mode="app", engine=engine)
            if proc is None:
                if not launch_pywebview_window(url):
                    webbrowser.open(url)
        else:
            launch_window(url, mode="browser")
        return

    port = pick_available_port(args.host, args.port)
    httpd = ThreadingHTTPServer((args.host, port), AppHandler)
    actual_port = httpd.server_address[1]
    SERVER_REF["httpd"] = httpd
    url = f"http://{args.host}:{actual_port}/"

    print(f"{config.APP_NAME} başlatıldı: {url} (mod={mode})", flush=True)

    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    try:
        if mode == "server":
            server_thread.join()
        elif mode == "app":
            if engine == "webview":
                if launch_pywebview_window(url):
                    httpd.shutdown()
                    return
            proc = launch_window(url, mode="app", engine=engine)
            if proc is not None:
                started_at = time.monotonic()
                proc.wait()
                # If Chromium handed off the window to an existing browser process in <2s, keep server alive
                if time.monotonic() - started_at < 2.0:
                    server_thread.join()
                else:
                    httpd.shutdown()
            elif launch_pywebview_window(url):
                httpd.shutdown()
            else:
                print(
                    "Uyarı: Chromium tabanlı tarayıcı veya pywebview bulunamadığı için varsayılan tarayıcıda açılıyor.",
                    flush=True,
                )
                webbrowser.open(url)
                server_thread.join()
        else:
            launch_window(url, mode="browser")
            server_thread.join()
    except KeyboardInterrupt:
        httpd.shutdown()
    finally:
        httpd.server_close()
