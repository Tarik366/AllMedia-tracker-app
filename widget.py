#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Medya Günlüğü — Masaüstü Widget (WebView2 / pywebview)
Ana uygulama açıkken mevcut yerel sunucuya bağlanır; kapalıyken kendi hafif sunucusunu
başlatarak doğrudan aynı SQLite veritabanından bağımsız çalışır.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import app as main_app  # noqa: E402

WIDGET_WINDOW_TITLE = "Medya Günlüğü Widget"
STARTUP_VBS_NAME = "MedyaGunluguWidget.vbs"


def get_startup_vbs_path() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home())
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / STARTUP_VBS_NAME


def is_startup_enabled() -> bool:
    return os.name == "nt" and get_startup_vbs_path().is_file()


def set_startup_enabled(enabled: bool) -> bool:
    if os.name != "nt":
        return False
    target = get_startup_vbs_path()
    if enabled:
        target.parent.mkdir(parents=True, exist_ok=True)
        if getattr(sys, "frozen", False):
            exe_path = str(Path(sys.executable).resolve()).replace('"', '""')
            app_dir = str(Path(sys.executable).resolve().parent).replace('"', '""')
            run_cmd = f'"""{exe_path}"" --widget"'
        else:
            widget_py = str((BASE_DIR / "widget.py").resolve()).replace('"', '""')
            app_dir = str(BASE_DIR.resolve()).replace('"', '""')
            run_cmd = f'"pythonw ""{widget_py}"""'
        vbs = (
            'Set WshShell = CreateObject("WScript.Shell")\n'
            f'WshShell.CurrentDirectory = "{app_dir}"\n'
            f'WshShell.Run {run_cmd}, 0, False\n'
        )
        target.write_text(vbs, encoding="utf-8")
        return True
    else:
        if target.exists():
            target.unlink()
        return False


def load_saved_widget_config() -> dict[str, Any]:
    main_app.init_db()
    with main_app.DB_LOCK:
        conn = main_app.get_db()
        try:
            row = conn.execute(
                "SELECT value_json FROM settings WHERE setting_key = 'widget_config'"
            ).fetchone()
        finally:
            conn.close()
    cfg = dict(main_app.DEFAULT_WIDGET_CONFIG)
    if row:
        try:
            saved = json.loads(row["value_json"])
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    return cfg


def persist_window_geometry(x: int | None, y: int | None, width: int | None, height: int | None) -> None:
    cfg = load_saved_widget_config()
    if isinstance(width, int) and 300 <= width <= 760:
        cfg["width"] = width
    if isinstance(height, int) and 360 <= height <= 1080:
        cfg["height"] = height
    if isinstance(x, int) and -3840 <= x <= 7680:
        cfg["x"] = x
    if isinstance(y, int) and -2160 <= y <= 4320:
        cfg["y"] = y
    ts = main_app.now_iso()
    with main_app.DB_LOCK:
        conn = main_app.get_db()
        try:
            conn.execute(
                """
                INSERT INTO settings (setting_key, value_json, updated_at)
                VALUES ('widget_config', ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (json.dumps(cfg, ensure_ascii=False), ts),
            )
            conn.commit()
        finally:
            conn.close()


def _apply_win11_rounded_corners_on_ui(hwnd: int) -> None:
    if os.name != "nt" or not hwnd:
        return
    try:
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        DWMWCP_ROUND = 2
        val = ctypes.c_int(DWMWCP_ROUND)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(val),
            ctypes.sizeof(val),
        )
    except Exception:
        pass


class WidgetBridge:
    """
    JS <-> Python köprüsü.
    NOT: pywebview tüm '_' ile başlamayan alanları özyinelemeli taradığı için
    iç durum/pencere referanslarının TAMAMI '_' öneki ile saklanmalıdır!
    """

    def __init__(self, initial_cfg: dict[str, Any]) -> None:
        self._window: Any = None
        self._cfg: dict[str, Any] = dict(initial_cfg)
        self._save_timer: threading.Timer | None = None

    def _attach(self, window: Any) -> None:
        self._window = window

    def _run_on_ui(self, fn: Any) -> bool:
        """WinForms Form işlemlerini güvenli şekilde UI thread'inde çalıştırır."""
        win = self._window
        if win is None:
            return False
        form = getattr(win, "native", None)
        if form is None:
            return False
        try:
            if getattr(form, "IsDisposed", False):
                return False
            if getattr(form, "InvokeRequired", False):
                from System import Action  # type: ignore
                form.BeginInvoke(Action(lambda: fn(form)))
            else:
                fn(form)
            return True
        except Exception:
            return False

    def _apply_initial_native_style(self) -> None:
        opacity = max(0.55, min(1.0, float(self._cfg.get("opacity", 0.96))))
        on_top = bool(self._cfg.get("always_on_top", False))

        def _apply(form: Any) -> None:
            try:
                hwnd = int(form.Handle.ToInt64())
                _apply_win11_rounded_corners_on_ui(hwnd)
            except Exception:
                pass
            try:
                form.Opacity = opacity
            except Exception:
                pass
            try:
                form.TopMost = on_top
            except Exception:
                pass

        self._run_on_ui(_apply)

    def _save_geometry_now(self) -> None:
        win = self._window
        if win is None:
            return
        try:
            x = int(win.x)
            y = int(win.y)
            w = int(win.width)
            h = int(win.height)
            persist_window_geometry(x, y, w, h)
        except Exception:
            pass

    def _schedule_geometry_save(self, *_args: Any) -> None:
        if self._save_timer:
            self._save_timer.cancel()
        self._save_timer = threading.Timer(0.6, self._save_geometry_now)
        self._save_timer.daemon = True
        self._save_timer.start()

    # -------------------- Public JS API Methods --------------------

    def get_capabilities(self) -> dict[str, Any]:
        return {
            "native_webview": True,
            "supports_opacity": os.name == "nt",
            "supports_startup": os.name == "nt",
            "startup_enabled": is_startup_enabled(),
        }

    def set_on_top(self, enabled: bool) -> dict[str, Any]:
        flag = bool(enabled)
        self._cfg["always_on_top"] = flag

        def _apply(form: Any) -> None:
            form.TopMost = flag

        if not self._run_on_ui(_apply) and self._window is not None:
            try:
                self._window.on_top = flag
            except Exception:
                pass
        return {"ok": True, "always_on_top": flag}

    def set_opacity(self, opacity: float) -> dict[str, Any]:
        val = max(0.55, min(1.0, float(opacity)))
        self._cfg["opacity"] = val

        def _apply(form: Any) -> None:
            form.Opacity = val

        self._run_on_ui(_apply)
        return {"ok": True, "opacity": val}

    def set_locked(self, locked: bool) -> dict[str, Any]:
        self._cfg["locked"] = bool(locked)
        return {"ok": True, "locked": self._cfg["locked"]}

    def get_startup_enabled(self) -> dict[str, Any]:
        return {"enabled": is_startup_enabled()}

    def set_startup_enabled(self, enabled: bool) -> dict[str, Any]:
        state = set_startup_enabled(bool(enabled))
        return {"ok": True, "enabled": state}

    def minimize_widget(self) -> dict[str, Any]:
        def _apply(form: Any) -> None:
            import System.Windows.Forms as WinForms  # type: ignore
            form.WindowState = WinForms.FormWindowState.Minimized

        if not self._run_on_ui(_apply) and self._window is not None:
            try:
                self._window.minimize()
            except Exception:
                pass
        return {"ok": True}

    def close_widget(self) -> dict[str, Any]:
        self._save_geometry_now()

        def _apply(form: Any) -> None:
            form.Close()

        if not self._run_on_ui(_apply) and self._window is not None:
            threading.Timer(0.05, self._window.destroy).start()
        return {"ok": True}

    def open_main_app(self) -> dict[str, Any]:
        exe = sys.executable
        if os.name == "nt":
            pythonw = Path(exe).with_name("pythonw.exe")
            if pythonw.is_file():
                exe = str(pythonw)
        subprocess.Popen(
            [exe, str(BASE_DIR / "app.py"), "--mode", "app"],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"ok": True}


def is_compatible_server_running(host: str, port: int) -> bool:
    """Portta hem Medya Günlüğü hem de güncel /api/settings/widget uç noktası çalışıyor mu kontrol eder."""
    if not main_app.is_app_already_running(host, port):
        return False
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/settings/widget", timeout=0.8) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_backend_server(host: str, preferred_port: int) -> tuple[str, ThreadingHTTPServer | None]:
    """Güncel ana sunucu açıksa ona bağlanır, değilse gömülü hafif bir yerel sunucu başlatır."""
    if is_compatible_server_running(host, preferred_port):
        return f"http://{host}:{preferred_port}", None

    main_app.init_db()
    port = main_app.pick_available_port(host, preferred_port)
    httpd = ThreadingHTTPServer((host, port), main_app.AppHandler)
    actual_port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return f"http://{host}:{actual_port}", httpd


def launch_edge_fallback(widget_url: str, cfg: dict[str, Any]) -> subprocess.Popen | None:
    browser = main_app.find_chromium_app_browser()
    w = int(cfg.get("width") or 390)
    h = int(cfg.get("height") or 600)
    if browser:
        profile_dir = main_app.DATA_DIR / "widget_window_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            browser,
            f"--app={widget_url}",
            f"--user-data-dir={profile_dir}",
            f"--window-size={w},{h}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=Translate",
        ]
        try:
            return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    import webbrowser
    webbrowser.open(widget_url)
    return None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=WIDGET_WINDOW_TITLE)
    parser.add_argument("--host", default=main_app.DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=main_app.DEFAULT_PORT)
    parser.add_argument("--fallback", action="store_true", help="Edge mini pencere modunu zorla")
    args = parser.parse_args(argv)

    cfg = load_saved_widget_config()
    base_url, own_httpd = ensure_backend_server(args.host, args.port)
    widget_url = f"{base_url}/widget"

    webview_mod = None
    if not args.fallback:
        try:
            import webview as webview_mod  # type: ignore
        except ImportError:
            webview_mod = None

    try:
        if webview_mod is not None:
            bridge = WidgetBridge(cfg)
            kwargs: dict[str, Any] = {
                "title": WIDGET_WINDOW_TITLE,
                "url": widget_url,
                "js_api": bridge,
                "width": int(cfg.get("width") or 390),
                "height": int(cfg.get("height") or 600),
                "min_size": (310, 380),
                "resizable": True,
                "frameless": True,
                "easy_drag": False,
                "on_top": bool(cfg.get("always_on_top", False)),
                "background_color": "#090d16",
            }
            if isinstance(cfg.get("x"), int) and isinstance(cfg.get("y"), int):
                kwargs["x"] = cfg["x"]
                kwargs["y"] = cfg["y"]

            window = webview_mod.create_window(**kwargs)
            bridge._attach(window)
            window.events.moved += bridge._schedule_geometry_save
            window.events.resized += bridge._schedule_geometry_save
            window.events.closing += bridge._save_geometry_now
            window.events.shown += bridge._apply_initial_native_style

            storage_dir = str(main_app.DATA_DIR / "webview2_cache")
            Path(storage_dir).mkdir(parents=True, exist_ok=True)
            webview_mod.start(gui="edgechromium" if os.name == "nt" else None, storage_path=storage_dir)
        else:
            proc = launch_edge_fallback(widget_url, cfg)
            if proc is not None:
                proc.wait()
            elif own_httpd is not None:
                while True:
                    time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        if own_httpd is not None:
            own_httpd.shutdown()
            own_httpd.server_close()


if __name__ == "__main__":
    main()
