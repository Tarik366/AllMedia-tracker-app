# -*- coding: utf-8 -*-
"""Evrensel tarayıcı algılama ve pencere/link başlatıcı (Zen, Firefox, Chromium, WebView2)."""

from __future__ import annotations

import importlib.util
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from . import config

# Desteklenen tüm masaüstü tarayıcı aileleri (Chromium + Gecko/Firefox tabanlı)
BROWSER_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "zen",
        "name": "Zen Browser",
        "family": "gecko",
        "supports_app_mode": False,
        "exe_names": ("zen.exe",),
        "path_bins": ("zen", "zen-browser"),
        "win_rel_paths": (
            ("PROGRAMFILES", r"Zen Browser\zen.exe"),
            ("PROGRAMFILES(X86)", r"Zen Browser\zen.exe"),
            ("LOCALAPPDATA", r"Programs\Zen Browser\zen.exe"),
            ("LOCALAPPDATA", r"Zen Browser\zen.exe"),
            ("USERPROFILE", r"scoop\apps\zen-browser\current\zen.exe"),
        ),
        "match_keywords": ("zen browser", r"\zen.exe", "zen-browser"),
    },
    {
        "id": "firefox",
        "name": "Mozilla Firefox",
        "family": "gecko",
        "supports_app_mode": False,
        "exe_names": ("firefox.exe",),
        "path_bins": ("firefox",),
        "win_rel_paths": (
            ("PROGRAMFILES", r"Mozilla Firefox\firefox.exe"),
            ("PROGRAMFILES(X86)", r"Mozilla Firefox\firefox.exe"),
            ("LOCALAPPDATA", r"Mozilla Firefox\firefox.exe"),
            ("USERPROFILE", r"scoop\apps\firefox\current\firefox.exe"),
        ),
        "match_keywords": ("mozilla firefox", r"\firefox.exe"),
    },
    {
        "id": "librewolf",
        "name": "LibreWolf",
        "family": "gecko",
        "supports_app_mode": False,
        "exe_names": ("librewolf.exe",),
        "path_bins": ("librewolf",),
        "win_rel_paths": (
            ("PROGRAMFILES", r"LibreWolf\librewolf.exe"),
            ("LOCALAPPDATA", r"Programs\LibreWolf\librewolf.exe"),
            ("USERPROFILE", r"scoop\apps\librewolf\current\librewolf.exe"),
        ),
        "match_keywords": ("librewolf",),
    },
    {
        "id": "floorp",
        "name": "Floorp",
        "family": "gecko",
        "supports_app_mode": False,
        "exe_names": ("floorp.exe",),
        "path_bins": ("floorp",),
        "win_rel_paths": (
            ("PROGRAMFILES", r"Ablaze Floorp\floorp.exe"),
            ("LOCALAPPDATA", r"Programs\Ablaze Floorp\floorp.exe"),
        ),
        "match_keywords": ("floorp",),
    },
    {
        "id": "waterfox",
        "name": "Waterfox",
        "family": "gecko",
        "supports_app_mode": False,
        "exe_names": ("waterfox.exe",),
        "path_bins": ("waterfox",),
        "win_rel_paths": (
            ("PROGRAMFILES", r"Waterfox\waterfox.exe"),
            ("LOCALAPPDATA", r"Programs\Waterfox\waterfox.exe"),
        ),
        "match_keywords": ("waterfox",),
    },
    {
        "id": "edge",
        "name": "Microsoft Edge",
        "family": "chromium",
        "supports_app_mode": True,
        "exe_names": ("msedge.exe",),
        "path_bins": ("msedge", "microsoft-edge", "microsoft-edge-stable"),
        "win_rel_paths": (
            ("PROGRAMFILES(X86)", r"Microsoft\Edge\Application\msedge.exe"),
            ("PROGRAMFILES", r"Microsoft\Edge\Application\msedge.exe"),
            ("LOCALAPPDATA", r"Microsoft\Edge\Application\msedge.exe"),
        ),
        "match_keywords": ("msedge.exe", "microsoft edge"),
    },
    {
        "id": "chrome",
        "name": "Google Chrome",
        "family": "chromium",
        "supports_app_mode": True,
        "exe_names": ("chrome.exe",),
        "path_bins": ("chrome", "google-chrome", "google-chrome-stable"),
        "win_rel_paths": (
            ("PROGRAMFILES", r"Google\Chrome\Application\chrome.exe"),
            ("PROGRAMFILES(X86)", r"Google\Chrome\Application\chrome.exe"),
            ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"),
        ),
        "match_keywords": (r"google\chrome", "google-chrome"),
    },
    {
        "id": "brave",
        "name": "Brave",
        "family": "chromium",
        "supports_app_mode": True,
        "exe_names": ("brave.exe",),
        "path_bins": ("brave", "brave-browser"),
        "win_rel_paths": (
            ("PROGRAMFILES", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("PROGRAMFILES(X86)", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("LOCALAPPDATA", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        ),
        "match_keywords": ("brave",),
    },
    {
        "id": "vivaldi",
        "name": "Vivaldi",
        "family": "chromium",
        "supports_app_mode": True,
        "exe_names": ("vivaldi.exe",),
        "path_bins": ("vivaldi", "vivaldi-stable"),
        "win_rel_paths": (
            ("LOCALAPPDATA", r"Vivaldi\Application\vivaldi.exe"),
            ("PROGRAMFILES", r"Vivaldi\Application\vivaldi.exe"),
        ),
        "match_keywords": ("vivaldi",),
    },
    {
        "id": "opera_gx",
        "name": "Opera GX",
        "family": "chromium",
        "supports_app_mode": False,
        "exe_names": (),
        "path_bins": (),
        "win_rel_paths": (
            ("LOCALAPPDATA", r"Programs\Opera GX\opera.exe"),
            ("LOCALAPPDATA", r"Programs\Opera GX\launcher.exe"),
        ),
        "match_keywords": ("opera gx",),
    },
    {
        "id": "opera",
        "name": "Opera",
        "family": "chromium",
        "supports_app_mode": False,
        "exe_names": ("opera.exe",),
        "path_bins": ("opera",),
        "win_rel_paths": (
            ("LOCALAPPDATA", r"Programs\Opera\opera.exe"),
            ("PROGRAMFILES", r"Opera\opera.exe"),
            ("LOCALAPPDATA", r"Programs\Opera\launcher.exe"),
        ),
        "match_keywords": (r"\opera\opera.exe", r"\opera\launcher.exe"),
    },
    {
        "id": "arc",
        "name": "Arc Browser",
        "family": "chromium",
        "supports_app_mode": False,
        "exe_names": ("Arc.exe",),
        "path_bins": ("arc",),
        "win_rel_paths": (
            ("LOCALAPPDATA", r"Microsoft\WindowsApps\Arc.exe"),
        ),
        "match_keywords": (r"\arc.exe", "thebrowsercompany"),
    },
    {
        "id": "chromium",
        "name": "Chromium",
        "family": "chromium",
        "supports_app_mode": True,
        "exe_names": ("chromium.exe",),
        "path_bins": ("chromium", "chromium-browser"),
        "win_rel_paths": (
            ("LOCALAPPDATA", r"Chromium\Application\chrome.exe"),
            ("PROGRAMFILES", r"Chromium\Application\chrome.exe"),
            ("USERPROFILE", r"scoop\apps\chromium\current\chrome.exe"),
        ),
        "match_keywords": ("chromium",),
    },
)

# Chromium --app= öncelik sırası (Opera/Opera GX --app bayrağını yoksayıp sekme açtığı için hariç tutulur)
CHROMIUM_APP_PRIORITY = ("edge", "chrome", "brave", "vivaldi", "chromium")


def has_pywebview() -> bool:
    """pywebview kütüphanesinin kurulu olup olmadığını güvenle kontrol eder."""
    try:
        return importlib.util.find_spec("webview") is not None
    except Exception:
        return False


def _extract_exe_from_command(cmd_str: str) -> str:
    """Windows Kayıt Defteri shell\\open\\command dizesinden yürütülebilir dosya yolunu çıkarır."""
    raw = str(cmd_str or "").strip()
    if not raw:
        return ""
    if raw.startswith('"'):
        end = raw.find('"', 1)
        if end > 1:
            return raw[1:end].strip()
    try:
        parts = shlex.split(raw, posix=False)
        if parts:
            return parts[0].strip().strip('"')
    except Exception:
        pass
    return raw.split()[0].strip().strip('"')


def _query_windows_app_paths(exe_names: tuple[str, ...]) -> list[str]:
    """Windows Kayıt Defteri (App Paths) üzerinden kurulu tarayıcı yollarını bulur."""
    if os.name != "nt" or not exe_names:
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


def _query_windows_startmenu_browsers() -> list[tuple[str, str]]:
    """
    Windows Kayıt Defteri StartMenuInternet altındaki tüm kayıtlı tarayıcıları
    (özel disk / taşınabilir Zen, Firefox, Brave, Chrome vb. dahil) tarar.
    """
    if os.name != "nt":
        return []
    results: list[tuple[str, str]] = []
    try:
        import winreg  # type: ignore
    except Exception:
        return results

    roots = (
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Clients\StartMenuInternet"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Clients\StartMenuInternet"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Clients\StartMenuInternet"),
    )
    seen_paths: set[str] = set()
    for root, base_sub in roots:
        try:
            with winreg.OpenKey(root, base_sub) as parent:
                idx = 0
                while True:
                    try:
                        name = winreg.EnumKey(parent, idx)
                        idx += 1
                    except OSError:
                        break
                    display_name = name
                    try:
                        with winreg.OpenKey(parent, name) as bk:
                            val, _ = winreg.QueryValueEx(bk, "")
                            if val:
                                display_name = str(val).strip()
                    except OSError:
                        pass
                    try:
                        with winreg.OpenKey(parent, rf"{name}\shell\open\command") as ck:
                            cmd_val, _ = winreg.QueryValueEx(ck, "")
                            exe_path = _extract_exe_from_command(str(cmd_val or ""))
                            norm = os.path.normcase(exe_path)
                            if exe_path and os.path.isfile(exe_path) and norm not in seen_paths:
                                seen_paths.add(norm)
                                results.append((display_name, exe_path))
                    except OSError:
                        continue
        except OSError:
            continue
    return results


def detect_default_browser_hint() -> str:
    """Windows'ta sistem varsayılan HTTPS tarayıcısının tahmini ID'sini döndürür (örn: 'zen', 'firefox', 'edge')."""
    if os.name != "nt":
        return ""
    try:
        import winreg  # type: ignore
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"SOFTWARE\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        ) as k:
            prog_id, _ = winreg.QueryValueEx(k, "ProgId")
            low = str(prog_id or "").lower()
            if "zen" in low:
                return "zen"
            if "firefox" in low:
                return "firefox"
            if "librewolf" in low:
                return "librewolf"
            if "floorp" in low:
                return "floorp"
            if "waterfox" in low:
                return "waterfox"
            if "msedge" in low or "edge" in low:
                return "edge"
            if "chrome" in low:
                return "chrome"
            if "brave" in low:
                return "brave"
            if "vivaldi" in low:
                return "vivaldi"
            if "operagx" in low:
                return "opera_gx"
            if "opera" in low:
                return "opera"
            if "arc" in low:
                return "arc"
    except Exception:
        pass
    return ""


def _resolve_env_base(env_key: str) -> str:
    if env_key == "PROGRAMFILES":
        return os.environ.get("PROGRAMFILES", r"C:\Program Files")
    if env_key == "PROGRAMFILES(X86)":
        return os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    return os.environ.get(env_key, "")


def detect_installed_browsers() -> list[dict[str, Any]]:
    """
    Sistemde kurulu tüm tarayıcıları (Zen, Firefox, LibreWolf, Floorp, Waterfox,
    Edge, Chrome, Brave, Vivaldi, Opera, Opera GX, Arc, Chromium) algılar.
    """
    startmenu_entries = _query_windows_startmenu_browsers()
    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()

    for spec in BROWSER_CATALOG:
        bid = spec["id"]
        candidates: list[str] = []

        # 1. StartMenuInternet Registry (özel kurulum dizinlerini yakalar)
        kws = spec.get("match_keywords") or ()
        for disp, exe_p in startmenu_entries:
            hay = f"{disp} {exe_p}".lower()
            if any(kw in hay for kw in kws):
                candidates.append(exe_p)

        # 2. Windows App Paths Registry
        if os.name == "nt":
            for p in _query_windows_app_paths(spec.get("exe_names") or ()):
                # Opera GX ve Opera ayrımını koru
                low_p = p.lower()
                if bid == "opera" and "opera gx" in low_p:
                    continue
                if bid == "chrome" and "chromium" in low_p:
                    continue
                candidates.append(p)

            # 3. Standart Windows dizinleri
            for env_key, rel in spec.get("win_rel_paths") or ():
                base = _resolve_env_base(env_key)
                if base:
                    candidates.append(os.path.join(base, rel))

        # 4. PATH araması (Windows / macOS / Linux)
        for bin_name in spec.get("path_bins") or ():
            hit = shutil.which(bin_name)
            if hit:
                candidates.append(hit)

        for cand in candidates:
            if not cand or not os.path.isfile(cand):
                continue
            norm = os.path.normcase(os.path.abspath(cand))
            if norm in seen_paths or bid in seen_ids:
                continue
            seen_ids.add(bid)
            seen_paths.add(norm)
            found.append(
                {
                    "id": bid,
                    "name": spec["name"],
                    "path": os.path.abspath(cand),
                    "family": spec["family"],
                    "supports_app_mode": bool(spec["supports_app_mode"]),
                }
            )
            break

    return found


def find_browser_by_id(browser_id: str) -> dict[str, Any] | None:
    target = str(browser_id or "").strip().lower()
    if not target or target in ("auto", "system", "webview", "chromium_clean"):
        return None
    for b in detect_installed_browsers():
        if b["id"] == target:
            return b
    return None


def find_chromium_app_browser(preferred_id: str = "") -> str | None:
    """--app= bağımsız masaüstü penceresini destekleyen Chromium tarayıcı yolunu bulur."""
    installed = detect_installed_browsers()
    by_id = {b["id"]: b for b in installed if b["family"] == "chromium" and b["supports_app_mode"]}
    pref = str(preferred_id or "").strip().lower()
    if pref and pref in by_id:
        return str(by_id[pref]["path"])
    for bid in CHROMIUM_APP_PRIORITY:
        if bid in by_id:
            return str(by_id[bid]["path"])
    for b in installed:
        if b["family"] == "chromium" and b["supports_app_mode"]:
            return str(b["path"])
    return None


def find_gecko_browser(preferred_id: str = "") -> dict[str, Any] | None:
    """Kurulu Gecko tabanlı tarayıcıyı (Zen, Firefox, LibreWolf, Floorp, Waterfox) döndürür."""
    installed = detect_installed_browsers()
    geckos = [b for b in installed if b["family"] == "gecko"]
    pref = str(preferred_id or "").strip().lower()
    if pref:
        for b in geckos:
            if b["id"] == pref:
                return b
    return geckos[0] if geckos else None


def build_chromium_app_command(
    browser_path: str,
    url: str,
    profile_name: str = "window_profile",
    size: str = "1380,880",
) -> list[str]:
    """
    Çerçevesiz bağımsız Chromium uygulama penceresi komutu.
    ÖNEMLİ: '--new-window' bayrağı '--app=' ile BİRLİKTE KULLANILMAMALIDIR;
    birlikte verildiğinde Edge/Chrome sekme çubuklu normal tarayıcı penceresi açar!
    """
    profile_dir = config.DATA_DIR / profile_name
    profile_dir.mkdir(parents=True, exist_ok=True)
    return [
        browser_path,
        f"--app={url}",
        f"--user-data-dir={profile_dir}",
        f"--window-size={size}",
        "--class=MedyaGunlugu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-features=Translate",
    ]


def build_clean_oauth_chromium_command(browser_path: str, url: str) -> list[str]:
    """
    OAuth2 girişleri için eklentisiz, çerez/container çakışmasız izole Chromium penceresi komutu.
    Zen Browser / Firefox kullanıcılarının MAL login döngüsünü tamamen çözer.
    """
    return build_chromium_app_command(
        browser_path,
        url,
        profile_name="oauth_profile",
        size="560,760",
    )


def build_gecko_window_command(browser_path: str, url: str, private: bool = False) -> list[str]:
    """Zen Browser, Firefox, LibreWolf, Floorp ve Waterfox için temiz pencere komutu."""
    flag = "--private-window" if private else "--new-window"
    return [browser_path, flag, url]


def launch_pywebview_window(
    url: str,
    *,
    title: str = config.APP_NAME,
    width: int = 1380,
    height: int = 880,
    min_size: tuple[int, int] = (960, 640),
    close_on_url_prefix: str = "",
) -> bool:
    """pywebview (Windows WebView2) ile tarayıcıdan tamamen bağımsız gerçek masaüstü uygulama penceresi açar."""
    try:
        import webview  # type: ignore
    except Exception:
        return False
    try:
        is_oauth_popup = bool(close_on_url_prefix)
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        except Exception:
            pass

        win = webview.create_window(
            title,
            url,
            width=width,
            height=height,
            min_size=min_size,
            resizable=True,
            text_select=True,
            zoomable=True,
            background_color="#090d16",
        )
        if is_oauth_popup and win is not None:
            prefix_low = close_on_url_prefix.lower()

            def _watch_callback() -> None:
                deadline = time.monotonic() + 600.0
                while time.monotonic() < deadline:
                    time.sleep(0.8)
                    try:
                        cur = str(win.get_current_url() or "").lower()
                        if cur.startswith(prefix_low):
                            time.sleep(2.2)
                            win.destroy()
                            return
                    except Exception:
                        return

            threading.Thread(target=_watch_callback, daemon=True).start()

        cache_subdir = "webview2_oauth_cache" if is_oauth_popup else "webview2_app_cache"
        storage_dir = config.DATA_DIR / cache_subdir
        storage_dir.mkdir(parents=True, exist_ok=True)
        webview.start(
            gui="edgechromium" if os.name == "nt" else None,
            private_mode=is_oauth_popup,
            storage_path=str(storage_dir),
        )
        return True
    except Exception:
        return False


def spawn_webview_oauth_popup(url: str, redirect_uri: str = "") -> bool:
    """Ayrı bir süreçte yerel WebView2 OAuth2 penceresi açar (ana HTTP sunucusunu bloklamaz)."""
    if not has_pywebview():
        return False
    if config.IS_FROZEN:
        cmd = [sys.executable, "--oauth-popup", "--url", url]
        run_cwd = str(config.APP_DIR)
    else:
        exe = sys.executable
        if os.name == "nt":
            pythonw = Path(exe).with_name("pythonw.exe")
            if pythonw.is_file():
                exe = str(pythonw)
        cmd = [exe, "-m", "backend.launcher", "--oauth-popup", "--url", url]
        run_cwd = str(config.BASE_DIR)
    if redirect_uri:
        cmd.extend(["--redirect-prefix", redirect_uri])
    try:
        subprocess.Popen(cmd, cwd=run_cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def open_url_in_browser(
    url: str,
    browser_id: str = "system",
    *,
    oauth_clean: bool = False,
    redirect_uri: str = "",
) -> dict[str, Any]:
    """
    Verilen URL'yi istenen tarayıcı veya dahili temiz pencerede açar.
    Tüm tarayıcıları (Zen, Firefox, Chrome, Edge, Brave, Opera, Vivaldi, Arc, WebView2) destekler.
    """
    req = str(browser_id or "system").strip().lower()
    if req.endswith("_private"):
        req = req.removesuffix("_private")
        oauth_clean = True
    if req in ("", "default"):
        req = "auto" if oauth_clean else "system"

    # 1. Dahili WebView2 OAuth2 penceresi
    if req == "webview":
        if spawn_webview_oauth_popup(url, redirect_uri=redirect_uri):
            return {"opened": True, "used": "webview", "label": "Dahili WebView2 Penceresi"}
        # pywebview yoksa temiz Chromium penceresine düş
        req = "chromium_clean"

    # 2. OAuth2 için otomatik en sorunsuz mod (Zen/Firefox çerez döngüsü olmadan!)
    if req == "auto" and oauth_clean:
        cb = find_chromium_app_browser()
        if cb:
            try:
                subprocess.Popen(
                    build_clean_oauth_chromium_command(cb, url),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return {"opened": True, "used": "chromium_clean", "label": "Temiz İzole Pencere (Eklentisiz)"}
            except Exception:
                pass
        if spawn_webview_oauth_popup(url, redirect_uri=redirect_uri):
            return {"opened": True, "used": "webview", "label": "Dahili WebView2 Penceresi"}
        req = "system"

    # 3. Açıkça izole Chromium penceresi istendiyse
    if req in ("chromium", "chromium_clean"):
        cb = find_chromium_app_browser()
        if cb:
            cmd = build_clean_oauth_chromium_command(cb, url) if oauth_clean else [cb, url]
            try:
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {"opened": True, "used": "chromium_clean" if oauth_clean else "chromium", "label": "Temiz Chromium Penceresi"}
            except Exception:
                pass
        if oauth_clean and spawn_webview_oauth_popup(url, redirect_uri=redirect_uri):
            return {"opened": True, "used": "webview", "label": "Dahili WebView2 Penceresi"}
        req = "system"

    # 4. Belirli bir kurulu tarayıcı (zen, firefox, chrome, edge, brave, vivaldi, opera, ...)
    if req not in ("system", "auto"):
        spec = find_browser_by_id(req)
        if spec:
            path = str(spec["path"])
            if oauth_clean and spec["family"] == "chromium" and spec["supports_app_mode"]:
                cmd = build_clean_oauth_chromium_command(path, url)
                label = f"{spec['name']} (Temiz Pencere)"
            elif oauth_clean and spec["family"] == "gecko":
                # Zen / Firefox için gizli pencere: eklenti & container çakışmasını minimize eder
                cmd = build_gecko_window_command(path, url, private=True)
                label = f"{spec['name']} (Gizli Pencere)"
            else:
                cmd = [path, url]
                label = spec["name"]
            try:
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {"opened": True, "used": spec["id"], "label": label}
            except Exception:
                pass

    # 5. Sistem varsayılan tarayıcısı
    try:
        webbrowser.open(url, new=2)
        return {"opened": True, "used": "system", "label": "Sistem Varsayılan Tarayıcısı"}
    except Exception:
        return {"opened": False, "used": "none", "label": "Açılamadı"}
