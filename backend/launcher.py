# -*- coding: utf-8 -*-
"""Masaüstü uygulama penceresi (--mode app) başlatıcı ve yerel port yardımcıları."""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import threading
import time
import urllib.request
import webbrowser
from http.server import ThreadingHTTPServer
from typing import Any

from . import browsers, config, db
from .browsers import (
    build_chromium_app_command,
    build_clean_oauth_chromium_command,
    build_gecko_window_command,
    detect_default_browser_hint,
    detect_installed_browsers,
    find_browser_by_id,
    find_chromium_app_browser,
    find_gecko_browser,
    has_pywebview,
    launch_pywebview_window,
    open_url_in_browser,
)
from .router import SERVER_REF, AppHTTPServer, AppHandler

__all__ = [
    "build_chromium_app_command",
    "build_clean_oauth_chromium_command",
    "build_gecko_window_command",
    "detect_default_browser_hint",
    "detect_installed_browsers",
    "find_browser_by_id",
    "find_chromium_app_browser",
    "find_gecko_browser",
    "has_pywebview",
    "is_app_already_running",
    "launch_pywebview_window",
    "launch_window",
    "open_url_in_browser",
    "pick_available_port",
    "run_app",
]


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


def _launch_selected_browser(url: str, browser_id: str, as_app: bool = True) -> subprocess.Popen[Any] | None:
    """Seçilen tarayıcıyı (Chromium --app veya Zen/Firefox --new-window) başlatır."""
    spec = find_browser_by_id(browser_id)
    if not spec:
        return None
    path = str(spec["path"])
    if as_app and spec["family"] == "chromium" and spec["supports_app_mode"]:
        cmd = build_chromium_app_command(path, url)
    elif spec["family"] == "gecko":
        cmd = build_gecko_window_command(path, url, private=False)
    else:
        cmd = [path, "--new-window", url] if as_app else [path, url]
    try:
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        return None


def launch_window(
    url: str,
    mode: str = "app",
    engine: str = "auto",
    browser_id: str = "auto",
) -> subprocess.Popen[Any] | None:
    """
    mode == "app": Bağımsız masaüstü uygulama penceresi açar:
      - Chromium tarayıcı seçiliyse / bulunursa `--app=` penceresi
      - Gecko tarayıcı (Zen Browser, Firefox, LibreWolf, Floorp, Waterfox) seçiliyse `--new-window`
      - `engine == "webview"` seçiliyse caller `launch_pywebview_window` ile açar
    mode == "browser": Seçili tarayıcıda veya sistem varsayılan tarayıcısında açar.
    """
    norm_mode = str(mode or "app").strip().lower()
    norm_engine = str(engine or "auto").strip().lower()
    norm_browser = str(browser_id or "auto").strip().lower()

    if norm_mode == "app":
        if norm_engine == "webview":
            return None

        # Kullanıcı özellikle bir tarayıcı seçtiyse (örn: Zen, Firefox, Brave, Chrome, Edge)
        if norm_browser not in ("", "auto", "system"):
            proc = _launch_selected_browser(url, norm_browser, as_app=(norm_engine != "browser"))
            if proc is not None:
                return proc

        if norm_engine == "browser":
            # Kullanıcının varsayılan tarayıcısında (Zen/Firefox dahil) yeni pencere
            default_hint = detect_default_browser_hint()
            if default_hint:
                proc = _launch_selected_browser(url, default_hint, as_app=False)
                if proc is not None:
                    return proc
            webbrowser.open(url, new=1)
            return None

        if norm_engine in ("auto", "chromium"):
            cb = find_chromium_app_browser(preferred_id=norm_browser if norm_browser not in ("auto", "system") else "")
            if cb:
                cmd = build_chromium_app_command(cb, url)
                try:
                    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass
        # Chromium bulunamadıysa caller pywebview veya Gecko (Zen/Firefox) fallback'ine geçer
        return None

    # mode == "browser"
    if norm_browser not in ("", "auto", "system"):
        proc = _launch_selected_browser(url, norm_browser, as_app=False)
        if proc is not None:
            return proc
    webbrowser.open(url)
    return None


def _open_app_fallback_after_chromium(url: str, preferred_browser: str = "auto") -> bool:
    """Chromium --app açılamadığında önce pywebview, yoksa Zen/Firefox, yoksa sistem tarayıcısını açar."""
    if launch_pywebview_window(url):
        return True
    gecko = find_gecko_browser(preferred_id=preferred_browser if preferred_browser not in ("auto", "system") else "")
    if gecko:
        try:
            subprocess.Popen(
                build_gecko_window_command(str(gecko["path"]), url, private=False),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return False
        except Exception:
            pass
    webbrowser.open(url, new=1)
    return False


def run_app() -> None:
    parser = argparse.ArgumentParser(description=config.APP_NAME)
    parser.add_argument("--host", default=config.DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    parser.add_argument("--mode", choices=["app", "browser", "server"], default="app")
    parser.add_argument("--engine", choices=["auto", "chromium", "webview", "browser"], default=None)
    parser.add_argument("--browser", default=None)
    parser.add_argument("--oauth-popup", action="store_true", help="Dahili WebView2 OAuth2 giriş penceresi açar.")
    parser.add_argument("--url", default="")
    parser.add_argument("--redirect-prefix", default="")
    args = parser.parse_args()

    # Dahili OAuth2 WebView2 popup modu (ayrı subprocess olarak çalışır)
    if args.oauth_popup and args.url:
        launch_pywebview_window(
            args.url,
            title="MyAnimeList Giriş — Medya Günlüğü",
            width=560,
            height=760,
            min_size=(420, 560),
            close_on_url_prefix=args.redirect_prefix,
        )
        return

    mode = str(args.mode or "app").strip().lower()
    db.init_db()
    bcfg = db.load_browser_settings()
    engine = str(args.engine or bcfg.get("app_window_engine") or "auto").strip().lower()
    pref_browser = str(args.browser or bcfg.get("app_browser") or "auto").strip().lower()

    if mode != "server" and is_app_already_running(args.host, args.port):
        url = f"http://{args.host}:{args.port}/"
        if mode == "app":
            if engine == "webview" and launch_pywebview_window(url):
                return
            proc = launch_window(url, mode="app", engine=engine, browser_id=pref_browser)
            if proc is None and engine != "browser":
                _open_app_fallback_after_chromium(url, preferred_browser=pref_browser)
        else:
            launch_window(url, mode="browser", browser_id=pref_browser)
        return

    port = pick_available_port(args.host, args.port)
    httpd = AppHTTPServer((args.host, port), AppHandler)
    actual_port = httpd.server_address[1]
    SERVER_REF["httpd"] = httpd
    url = f"http://{args.host}:{actual_port}/"

    print(f"{config.APP_NAME} başlatıldı: {url} (mod={mode}, motor={engine})", flush=True)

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
            proc = launch_window(url, mode="app", engine=engine, browser_id=pref_browser)
            if proc is not None:
                started_at = time.monotonic()
                proc.wait()
                # Tarayıcı pencereyi zaten açık olan bir sürece devrettiyse (Zen/Firefox/Edge <2s), sunucuyu açık tut
                if time.monotonic() - started_at < 2.0:
                    server_thread.join()
                else:
                    httpd.shutdown()
            elif engine == "browser":
                server_thread.join()
            else:
                blocking_webview_closed = _open_app_fallback_after_chromium(url, preferred_browser=pref_browser)
                if blocking_webview_closed:
                    httpd.shutdown()
                else:
                    server_thread.join()
        else:
            launch_window(url, mode="browser", browser_id=pref_browser)
            server_thread.join()
    except KeyboardInterrupt:
        httpd.shutdown()
    finally:
        httpd.server_close()


if __name__ == "__main__":
    run_app()
