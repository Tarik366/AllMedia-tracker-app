# -*- coding: utf-8 -*-
"""MyAnimeList senkronizasyon servisi: Resmi MAL API v2 (Client ID + OAuth2 PKCE 2 yönlü), Public liste ve XML/.xml.gz."""

from __future__ import annotations

import base64
import gzip
import html
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .. import config, db, logger as app_logger, media_utils

MAL_API_BASE = "https://api.myanimelist.net/v2"
MAL_AUTH_URL = "https://myanimelist.net/v1/oauth2/authorize"
MAL_TOKEN_URL = "https://myanimelist.net/v1/oauth2/token"
MAL_LOGIN_URL = "https://myanimelist.net/login.php"
RECAPTCHA_API_JS_URL = "https://www.google.com/recaptcha/api.js"
GSTATIC_PROBE_URL = "https://www.gstatic.com/generate_204"

DEFAULT_MAL_API_SETTINGS: dict[str, Any] = {
    "client_id": "",
    "client_secret": "",
    "redirect_uri": "",
    "access_token": "",
    "refresh_token": "",
    "token_expires_at": 0,
    "oauth_username": "",
    "auto_sync_on_start": False,
    "include_synopsis": True,
    "two_way_push_on_edit": False,
}

# In-memory PKCE state store & diagnostic attempt log for active local OAuth2 sessions
_OAUTH_LOCK = threading.Lock()
_OAUTH_PENDING: dict[str, dict[str, Any]] = {}
_OAUTH_DIAG_HISTORY: list[dict[str, Any]] = []

# Dedicated ephemeral local OAuth2 callback listener (Mihon-style fixed loopback port, e.g. 127.0.0.1:47829/callback)
_CALLBACK_SRV_LOCK = threading.Lock()
_CALLBACK_SRV: ThreadingHTTPServer | None = None
_CALLBACK_SRV_BIND: tuple[str, int] | None = None
_CALLBACK_IDLE_TIMER: threading.Timer | None = None


def get_builtin_mal_client_id() -> str:
    """Uygulamaya gömülü herkese açık MAL Client ID'sini döndürür (App Type: 'other', Client Secret'sız)."""
    val = str(getattr(config, "MAL_DEFAULT_PUBLIC_CLIENT_ID", "") or "").strip()
    if val:
        return val
    return str(os.environ.get("MEDYA_MAL_CLIENT_ID") or "").strip()


def resolve_effective_mal_client(cfg: dict[str, Any] | None = None) -> tuple[str, str, str]:
    """
    Etkin (client_id, client_secret, source) üçlüsünü döndürür.
    Öncelik: Kullanıcının Gelişmiş ayardan girdiği özel Client ID -> Uygulama ortak Public Client ID -> Yok.
    Ortak Public Client ID ('App Type: other') ile asla client_secret gönderilmez.
    """
    c = cfg if isinstance(cfg, dict) else load_mal_api_settings()
    custom_cid = str(c.get("client_id") or "").strip()
    if custom_cid:
        return custom_cid, str(c.get("client_secret") or "").strip(), "custom"
    builtin_cid = get_builtin_mal_client_id()
    if builtin_cid:
        return builtin_cid, "", "builtin"
    return "", "", "none"


def map_mal_status(raw_status: Any) -> str:
    s = str(raw_status or "").strip().lower()
    return {
        "1": "in_progress",
        "watching": "in_progress",
        "reading": "in_progress",
        "2": "completed",
        "completed": "completed",
        "3": "on_hold",
        "on-hold": "on_hold",
        "on_hold": "on_hold",
        "on hold": "on_hold",
        "4": "dropped",
        "dropped": "dropped",
        "6": "planned",
        "plan to watch": "planned",
        "plan_to_watch": "planned",
        "plan to read": "planned",
        "plan_to_read": "planned",
    }.get(s, "planned")


def reverse_mal_status(local_status: str, media_type: str) -> str:
    st = str(local_status or "planned").strip().lower()
    if media_type == "manga":
        return {
            "in_progress": "reading",
            "completed": "completed",
            "on_hold": "on_hold",
            "dropped": "dropped",
            "planned": "plan_to_read",
        }.get(st, "plan_to_read")
    return {
        "in_progress": "watching",
        "completed": "completed",
        "on_hold": "on_hold",
        "dropped": "dropped",
        "planned": "plan_to_watch",
    }.get(st, "plan_to_watch")


# -------------------- MAL API Settings Helpers --------------------

def sanitize_mal_api_settings(raw: Any, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(DEFAULT_MAL_API_SETTINGS)
    if isinstance(existing, dict):
        base.update(existing)
    if not isinstance(raw, dict):
        return base

    if "client_id" in raw:
        cid = str(raw.get("client_id") or "").strip()[:128]
        if not cid.startswith("••••"):
            base["client_id"] = cid
    if "client_secret" in raw:
        cs = str(raw.get("client_secret") or "").strip()[:200]
        if not cs.startswith("••••"):
            base["client_secret"] = cs
    if "redirect_uri" in raw:
        ruri = str(raw.get("redirect_uri") or "").strip()[:300]
        base["redirect_uri"] = ruri
    if raw.get("clear_credentials"):
        base["client_id"] = ""
        base["client_secret"] = ""
        base["access_token"] = ""
        base["refresh_token"] = ""
        base["token_expires_at"] = 0
        base["oauth_username"] = ""
        base["two_way_push_on_edit"] = False
    if raw.get("clear_client_secret"):
        base["client_secret"] = ""
    if "access_token" in raw:
        base["access_token"] = str(raw.get("access_token") or "").strip()[:2500]
    if "refresh_token" in raw:
        base["refresh_token"] = str(raw.get("refresh_token") or "").strip()[:2500]
    if "token_expires_at" in raw:
        try:
            base["token_expires_at"] = max(0, int(raw.get("token_expires_at") or 0))
        except (TypeError, ValueError):
            pass
    if "oauth_username" in raw:
        base["oauth_username"] = str(raw.get("oauth_username") or "").strip()[:64]
    if "auto_sync_on_start" in raw:
        base["auto_sync_on_start"] = bool(raw.get("auto_sync_on_start"))
    if "include_synopsis" in raw:
        base["include_synopsis"] = bool(raw.get("include_synopsis"))
    if "two_way_push_on_edit" in raw:
        base["two_way_push_on_edit"] = bool(raw.get("two_way_push_on_edit"))
    return base


def load_mal_api_settings(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        with db.DB_LOCK:
            c = db.get_db()
            try:
                return load_mal_api_settings(c)
            finally:
                c.close()
    assert conn is not None
    row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'mal_api_settings'").fetchone()
    if not row:
        return dict(DEFAULT_MAL_API_SETTINGS)
    try:
        return sanitize_mal_api_settings(json.loads(row["value_json"]))
    except Exception:
        return dict(DEFAULT_MAL_API_SETTINGS)


def save_mal_api_settings(patch: dict[str, Any]) -> dict[str, Any]:
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            prev = load_mal_api_settings(conn)
            merged = sanitize_mal_api_settings(patch, existing=prev)
            conn.execute(
                """
                INSERT INTO settings (setting_key, value_json, updated_at)
                VALUES ('mal_api_settings', ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (json.dumps(merged, ensure_ascii=False), ts),
            )
            conn.commit()
            return merged
        finally:
            conn.close()


def mask_mal_api_settings_for_ui(cfg: dict[str, Any], server_port: int | None = None) -> dict[str, Any]:
    custom_cid = str(cfg.get("client_id") or "").strip()
    builtin_cid = get_builtin_mal_client_id()
    eff_cid, eff_sec, client_source = resolve_effective_mal_client(cfg)
    has_secret = bool(eff_sec)
    port = int(server_port or config.DEFAULT_PORT)
    default_cb = str(getattr(config, "MAL_DEFAULT_REDIRECT_URI", "") or f"http://{config.DEFAULT_HOST}:{port}/api/sync/mal/oauth/callback")
    legacy_cb = f"http://{config.DEFAULT_HOST}:{port}/api/sync/mal/oauth/callback"
    saved_cb = str(cfg.get("redirect_uri") or "").strip()
    return {
        "has_client_id": bool(eff_cid),
        "has_custom_client_id": bool(custom_cid),
        "has_builtin_client_id": bool(builtin_cid),
        "client_source": client_source,
        "client_id_preview": (f"••••{eff_cid[-4:]}" if len(eff_cid) > 6 else ("••••" if eff_cid else "")),
        "has_client_secret": has_secret,
        "oauth_connected": bool(cfg.get("access_token")),
        "oauth_username": str(cfg.get("oauth_username") or ""),
        "auto_sync_on_start": bool(cfg.get("auto_sync_on_start")),
        "include_synopsis": bool(cfg.get("include_synopsis", True)),
        "two_way_push_on_edit": bool(cfg.get("two_way_push_on_edit")),
        "redirect_uri": saved_cb or default_cb,
        "default_redirect_uri": default_cb,
        "legacy_redirect_uri": legacy_cb,
    }


def _extract_mal_http_error(exc: urllib.error.HTTPError) -> str:
    """MAL API HTTP hata yanıtındaki gerçek error/message detayını çıkarır."""
    try:
        raw = exc.read(4096).decode("utf-8", errors="replace").strip()
    except Exception:
        return f"HTTP {exc.code}"
    if not raw:
        return f"HTTP {exc.code}"
    try:
        j = json.loads(raw)
        err = str(j.get("error") or "").strip()
        msg = str(j.get("message") or "").strip()
        parts = [p for p in (err, msg) if p]
        if parts:
            return f"HTTP {exc.code} ({' - '.join(parts)})"
    except Exception:
        pass
    return f"HTTP {exc.code}: {raw[:180]}"


def test_mal_api_connection(client_id_override: str = "") -> dict[str, Any]:
    """Client ID (özel veya gömülü ortak) ve varsa OAuth2 token'ının gerçek MAL API v2 ile çalıştığını doğrular."""
    cfg = load_mal_api_settings()
    eff_cid, _, _ = resolve_effective_mal_client(cfg)
    cid = (client_id_override or eff_cid).strip()
    token = _get_valid_oauth_access_token(cfg)
    if not cid and not token:
        raise ValueError("Test etmek için önce bir MAL Client ID gir veya ortak Client ID'yi tanımla.")

    # 1. Verify Client ID against public MAL API v2 endpoint (/v2/anime/1)
    client_id_ok = False
    if cid:
        try:
            probe = _mal_http_json(
                f"{MAL_API_BASE}/anime/1?fields=id,title",
                headers={"X-MAL-CLIENT-ID": cid},
                timeout=8.0,
            )
            client_id_ok = bool(probe.get("id"))
        except urllib.error.HTTPError as exc:
            detail = _extract_mal_http_error(exc)
            raise ValueError(f"MAL Client ID reddedildi: {detail}. Lütfen MAL API Konsolundaki Client ID'yi kontrol et.") from exc
        except Exception as exc:
            raise ValueError(f"MyAnimeList sunucusuna ulaşılamadı: {exc}") from exc

    # 2. If OAuth2 connected, verify @me token too
    oauth_ok = False
    oauth_user = str(cfg.get("oauth_username") or "")
    if token:
        try:
            hdrs = {"Authorization": f"Bearer {token}"}
            if cid:
                hdrs["X-MAL-CLIENT-ID"] = cid
            me = _mal_http_json(f"{MAL_API_BASE}/users/@me", headers=hdrs, timeout=8.0)
            oauth_ok = bool(me.get("name"))
            if me.get("name"):
                oauth_user = str(me["name"]).strip()
        except urllib.error.HTTPError as exc:
            detail = _extract_mal_http_error(exc)
            return {
                "ok": True,
                "client_id_ok": client_id_ok,
                "oauth_ok": False,
                "oauth_error": detail,
                "message": f"Client ID geçerli ✓ ancak OAuth2 oturumu geçersiz ({detail}). OAuth2 bağlantısını yenileyebilirsin.",
            }

    if oauth_ok:
        msg = f"✅ Bağlantı başarılı! Resmi MAL API v2 + OAuth2 (@{oauth_user}) aktif."
    else:
        msg = "✅ Client ID geçerli! Resmi MAL API v2 bağlantısı çalışıyor."
    return {
        "ok": True,
        "client_id_ok": client_id_ok,
        "oauth_ok": oauth_ok,
        "oauth_username": oauth_user,
        "message": msg,
    }


# -------------------- Official MAL OAuth2 PKCE --------------------

def _mal_http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    form_data: dict[str, Any] | None = None,
    timeout: float = 12.0,
) -> dict[str, Any]:
    req_headers = {"User-Agent": "MedyaGunlugu/2.0", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data_bytes = None
    if form_data is not None:
        clean_form = {k: str(v) for k, v in form_data.items() if v is not None and v != ""}
        data_bytes = urllib.parse.urlencode(clean_form).encode("utf-8")
        req_headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(8 * 1024 * 1024).decode("utf-8", errors="replace"))


def analyze_redirect_uri(redirect_uri: str, server_port: int | None = None) -> dict[str, Any]:
    """Redirect URI'yi sabit Mihon tarzı OAuth portu, aktif sunucu portu ve MAL kurallarına göre analiz eder."""
    port = int(server_port or config.DEFAULT_PORT)
    fixed_host = str(getattr(config, "MAL_OAUTH_CALLBACK_HOST", config.DEFAULT_HOST) or config.DEFAULT_HOST)
    fixed_port = int(getattr(config, "MAL_OAUTH_CALLBACK_PORT", 47829))
    fixed_path = str(getattr(config, "MAL_OAUTH_CALLBACK_PATH", "/callback") or "/callback")
    expected_fixed = f"http://{fixed_host}:{fixed_port}{fixed_path}"
    expected_main = f"http://{config.DEFAULT_HOST}:{port}/api/sync/mal/oauth/callback"

    uri = (redirect_uri or "").strip() or expected_fixed
    parsed = urllib.parse.urlparse(uri)
    host = (parsed.hostname or "").lower()
    uri_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    norm_path = parsed.path.rstrip("/") or "/"
    is_loopback = host in ("127.0.0.1", "localhost")

    uses_fixed_port = bool(is_loopback and uri_port == fixed_port and norm_path in (fixed_path.rstrip("/"), "/api/sync/mal/oauth/callback"))
    uses_main_port = bool(is_loopback and uri_port == port and norm_path == "/api/sync/mal/oauth/callback")

    port_mismatch = bool(is_loopback and uri_port not in (fixed_port, port))
    has_trailing_slash = parsed.path.endswith("/") and parsed.path != "/"
    wrong_path = bool(
        is_loopback
        and not uses_fixed_port
        and not uses_main_port
        and norm_path not in (fixed_path.rstrip("/"), "/api/sync/mal/oauth/callback")
    )
    uses_localhost = host == "localhost"

    warnings: list[str] = []
    if parsed.scheme not in ("http", "https") or not host:
        warnings.append("Redirect URI geçerli bir http:// adresine sahip değil.")
    if port_mismatch:
        warnings.append(
            f"Port uyuşmazlığı: Redirect URI '{uri_port}' portunu gösteriyor ama uygulama sabit OAuth portu '{fixed_port}' veya aktif port '{port}' üzerinde dinliyor! Callback uygulamaya ulaşamaz."
        )
    if wrong_path:
        warnings.append(f"Redirect URI yolu '{fixed_path}' (önerilen) veya '/api/sync/mal/oauth/callback' olmalı.")
    if has_trailing_slash:
        warnings.append("Redirect URI sonunda '/' var; MAL API Konsolundaki App Redirect URL ile tek karakter bile farklıysa reddedilir.")
    if uses_localhost:
        warnings.append("Adres 'localhost' kullanıyor — MAL API Konsolunda da '127.0.0.1' yerine birebir 'localhost' yazılı olduğundan emin ol.")

    return {
        "redirect_uri": uri,
        "expected_redirect_uri": expected_fixed,
        "expected_main_redirect_uri": expected_main,
        "uses_fixed_port": uses_fixed_port,
        "server_port": port,
        "fixed_oauth_port": fixed_port,
        "uri_port": uri_port,
        "port_mismatch": port_mismatch,
        "has_trailing_slash": has_trailing_slash,
        "wrong_path": wrong_path,
        "uses_localhost": uses_localhost,
        "warnings": warnings,
    }


def _build_oauth_diagnosis_tr(item: dict[str, Any], has_client_secret: bool = False) -> str:
    stage = str(item.get("stage") or "waiting_for_callback")
    err_code = str(item.get("error_code") or "")
    err_detail = str(item.get("error_detail") or "")
    r_uri = str(item.get("redirect_uri") or "")
    srv_port = item.get("server_port") or config.DEFAULT_PORT

    if stage == "connected":
        uname = item.get("oauth_username") or "MyAnimeList"
        return f"✅ Callback uygulamaya ulaştı ve token takası tamamlandı (@{uname})."

    if stage == "waiting_for_callback":
        if item.get("port_mismatch"):
            return (
                f"❌ Uygulamaya henüz callback gelmedi ve PORT UYUŞMAZLIĞI var: Redirect URI farklı bir portu gösteriyor "
                f"(aktif port: {srv_port}). Redirect URI'yi 'http://127.0.0.1:{srv_port}/api/sync/mal/oauth/callback' yapıp MAL API Konsoluyla eşitle."
            )
        if item.get("isolated_mode"):
            return (
                "⏳ Henüz uygulamaya geri dönüş (callback) gelmedi. İzole/çerezsiz pencere seçildiği için MAL'ın görünmez "
                "reCAPTCHA v3 koruması şifre ekranını yenileyip durabilir. Döngü yaşarsan önce '① MAL'da Oturum Aç' ile normal tarayıcında giriş yap."
            )
        return (
            "⏳ Henüz uygulamaya hiçbir geri dönüş (callback) ulaşmadı. Tarayıcıda MAL şifre sayfası yenilenip tekrar şifre istiyorsa "
            "sorun uygulamada değil, MAL giriş sayfasındaki görünmez Google reCAPTCHA v3 engelindedir: "
            "önce '① MAL'da Oturum Aç' butonuyla normal tarayıcında giriş yapıp sonra '② İzin Sayfasını Aç'a tıkla veya '🩺 Giriş & reCAPTCHA Teşhisi'ni çalıştır."
        )

    if stage == "mal_returned_error":
        if err_code == "access_denied":
            return "⚠️ MyAnimeList izin ekranında 'Deny / İptal' tıklandı."
        return (
            f"❌ MAL izin sayfası hata ile geri döndü ({err_code or 'hata'}): {err_detail}. "
            f"MAL API Konsolundaki 'App Redirect URL' alanının '{r_uri}' ile harfi harfine aynı olduğundan emin ol."
        )

    if stage == "state_mismatch_or_expired":
        return (
            "⚠️ Callback uygulamaya ulaştı ancak eski veya süresi dolmuş (15 dk+) bir izin sekmesinden geldi. "
            "Açık kalan eski MAL sekmelerini kapatıp '② İzin Sayfasını Aç'a yeniden tıkla."
        )

    if stage == "token_exchange_failed":
        low = f"{err_code} {err_detail}".lower()
        if "invalid_client" in low:
            if not has_client_secret:
                return (
                    "❌ Callback geldi fakat MAL token takasını 'invalid_client' ile reddetti! "
                    "MAL API Konsolunda App Type 'web' seçiliyse Client Secret girmek ZORUNLUDUR (veya App Type'ı 'other' yapıp Secret'ı boş bırakabilirsin)."
                )
            return (
                "❌ Callback geldi fakat MAL token takasını 'invalid_client' ile reddetti! "
                "Client Secret yanlış olabilir ya da MAL API Konsolunda App Type 'other' seçili olduğu halde Secret gönderiliyor olabilir."
            )
        if "invalid_grant" in low or "redirect" in low or "invalid_request" in low:
            return (
                f"❌ Callback geldi fakat token alınamadı ({err_code}): {err_detail}. "
                f"MAL API Konsolundaki App Redirect URL ile '{r_uri}' birebir aynı olmalı ve aynı kod iki kez kullanılmamalı."
            )
        http_st = item.get("http_status") or "?"
        return f"❌ Callback geldi ancak MAL token sunucusu hata döndürdü (HTTP {http_st}): {err_detail}"

    return "ℹ️ OAuth durumu izleniyor."


def _serialize_diag_entry(entry: dict[str, Any], has_client_secret: bool = False) -> dict[str, Any]:
    out = {k: v for k, v in entry.items() if k != "state_key"}
    now_t = time.time()
    started_ep = float(entry.get("started_epoch") or now_t)
    out["elapsed_sec"] = max(0, int(now_t - started_ep))
    out["diagnosis_tr"] = _build_oauth_diagnosis_tr(entry, has_client_secret=has_client_secret)
    return out


def _find_diag_entry_locked(state: str = "") -> dict[str, Any] | None:
    if state:
        for item in reversed(_OAUTH_DIAG_HISTORY):
            if item.get("state_key") == state:
                return item
    for item in reversed(_OAUTH_DIAG_HISTORY):
        if item.get("stage") == "waiting_for_callback":
            return item
    return _OAUTH_DIAG_HISTORY[-1] if _OAUTH_DIAG_HISTORY else None


def record_mal_oauth_browser_launch(state: str, opened_info: dict[str, Any], clean_mode: bool = False) -> None:
    with _OAUTH_LOCK:
        item = _find_diag_entry_locked(state)
        if item is not None:
            item["browser_used"] = str(opened_info.get("label") or "Tarayıcı")
            item["browser_id"] = str(opened_info.get("used") or "system")
            item["isolated_mode"] = bool(clean_mode)


def record_mal_oauth_callback_error(state: str, error: str, error_description: str = "") -> dict[str, Any]:
    cfg = load_mal_api_settings()
    has_sec = bool(cfg.get("client_secret"))
    detail = f"{error}: {error_description}".strip(": ") if error_description else error
    with _OAUTH_LOCK:
        item = _find_diag_entry_locked(state)
        if item is None:
            item = {
                "state_key": state,
                "state_preview": (state or "none")[:8],
                "started_at": db.now_iso(),
                "started_epoch": time.time(),
                "redirect_uri": str(cfg.get("redirect_uri") or ""),
                "server_port": config.DEFAULT_PORT,
                "port_mismatch": False,
                "redirect_warnings": [],
                "browser_used": "Tarayıcı",
                "browser_id": "system",
                "isolated_mode": False,
            }
            _OAUTH_DIAG_HISTORY.append(item)
        item["stage"] = "mal_returned_error"
        item["callback_received"] = True
        item["callback_at"] = db.now_iso()
        item["http_status"] = 400
        item["error_code"] = error
        item["error_detail"] = detail
        return _serialize_diag_entry(item, has_client_secret=has_sec)


def get_mal_oauth_diagnostics(server_port: int | None = None) -> dict[str, Any]:
    cfg = load_mal_api_settings()
    eff_cid, eff_sec, client_source = resolve_effective_mal_client(cfg)
    has_sec = bool(eff_sec)
    r_info = analyze_redirect_uri(str(cfg.get("redirect_uri") or ""), server_port=server_port)
    with _OAUTH_LOCK:
        serialized = [_serialize_diag_entry(x, has_client_secret=has_sec) for x in _OAUTH_DIAG_HISTORY[-5:]]
    latest = serialized[-1] if serialized else None
    return {
        "ok": True,
        "oauth_connected": bool(cfg.get("access_token")),
        "oauth_username": str(cfg.get("oauth_username") or ""),
        "has_client_id": bool(eff_cid),
        "client_source": client_source,
        "has_client_secret": has_sec,
        "callback_listener_active": is_ephemeral_oauth_listener_running(),
        "redirect_check": r_info,
        "latest_attempt": latest,
        "recent_attempts": list(reversed(serialized)),
    }


def run_mal_oauth_preflight_diagnostics(
    client_id_override: str = "",
    redirect_uri_override: str = "",
    server_port: int | None = None,
) -> dict[str, Any]:
    """
    MAL OAuth2 giriş döngüsüne yol açabilen tüm katmanları (Google reCAPTCHA v3, gstatic CDN,
    MAL login.php & Cloudflare, MAL Client ID ve yerel Redirect URI/port uyumu) canlı test eder.
    """
    cfg = load_mal_api_settings()
    eff_cid, _, _ = resolve_effective_mal_client(cfg)
    cid = (client_id_override or eff_cid).strip()
    r_uri = (redirect_uri_override or str(cfg.get("redirect_uri") or "")).strip()
    r_info = analyze_redirect_uri(r_uri, server_port=server_port)
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

    checks: list[dict[str, Any]] = []
    blockers: list[str] = []

    # 1. Google reCAPTCHA v3 script reachability (google.com/recaptcha/api.js)
    try:
        req = urllib.request.Request(RECAPTCHA_API_JS_URL, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            body = resp.read(32768).decode("utf-8", errors="replace")
            if resp.status == 200 and ("recaptcha" in body.lower() or "gstatic" in body.lower()):
                checks.append({
                    "id": "recaptcha_js",
                    "title": "Google reCAPTCHA v3 Scripti (google.com/recaptcha)",
                    "status": "ok",
                    "detail": "Erişilebilir ✓ (MAL giriş formu reCAPTCHA token üretebilir).",
                })
            else:
                msg = f"Beklenmeyen yanıt (HTTP {resp.status}) — ağ filtresi scripti değiştiriyor olabilir."
                checks.append({"id": "recaptcha_js", "title": "Google reCAPTCHA v3 Scripti", "status": "warn", "detail": msg})
    except Exception as exc:
        msg = (
            f"ERİŞİLEMİYOR ({exc})! DNS reklam engelleyici (AdGuard/NextDNS/Pi-hole), antivirüs web kalkanı, "
            "hosts dosyası veya VPN 'google.com/recaptcha' adresini engelliyor. MAL şifre sayfasının yenilenip durmasının ana sebebi budur!"
        )
        checks.append({"id": "recaptcha_js", "title": "Google reCAPTCHA v3 Scripti (google.com/recaptcha)", "status": "fail", "detail": msg})
        blockers.append("Google reCAPTCHA scripti engelleniyor.")

    # 2. Google Static CDN reachability (www.gstatic.com)
    try:
        req = urllib.request.Request(GSTATIC_PROBE_URL, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            if resp.status in (200, 204):
                checks.append({
                    "id": "gstatic_cdn",
                    "title": "reCAPTCHA Alt Kaynağı (www.gstatic.com)",
                    "status": "ok",
                    "detail": "Erişilebilir ✓",
                })
            else:
                checks.append({
                    "id": "gstatic_cdn",
                    "title": "reCAPTCHA Alt Kaynağı (www.gstatic.com)",
                    "status": "warn",
                    "detail": f"HTTP {resp.status} döndü.",
                })
    except Exception as exc:
        msg = f"ERİŞİLEMİYOR ({exc})! 'www.gstatic.com' engellendiğinde MAL giriş sayfasındaki reCAPTCHA sessizce başarısız olur."
        checks.append({"id": "gstatic_cdn", "title": "reCAPTCHA Alt Kaynağı (www.gstatic.com)", "status": "fail", "detail": msg})
        blockers.append("www.gstatic.com engelleniyor.")

    # 3. MyAnimeList login.php & Cloudflare check
    try:
        req = urllib.request.Request(MAL_LOGIN_URL, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            raw_html = resp.read(120000).decode("utf-8", errors="replace")
            low_html = raw_html.lower()
            set_cookies = " ".join(resp.headers.get_all("Set-Cookie") or [])
            has_cf_challenge = "challenge-platform" in low_html or "just a moment..." in low_html
            has_login_form = "loginform" in low_html or 'name="user_name"' in low_html
            has_session = "malsessionid" in set_cookies.lower()
            if has_cf_challenge and not has_login_form:
                msg = "Cloudflare bot/IP koruması devrede! VPN/Proxy açıksa kapat veya mobil veri (hotspot) ile dene."
                checks.append({"id": "mal_login", "title": "MyAnimeList Giriş Sayfası (myanimelist.net/login.php)", "status": "warn", "detail": msg})
                blockers.append("IP adresin MAL Cloudflare engeline takılıyor.")
            elif resp.status == 200 and has_login_form:
                cookie_note = "MALSESSIONID çerezi aktif ✓" if has_session else "Sayfa açık"
                checks.append({
                    "id": "mal_login",
                    "title": "MyAnimeList Giriş Sayfası (myanimelist.net/login.php)",
                    "status": "ok",
                    "detail": f"Giriş formu sorunsuz açılıyor ({cookie_note}). Tarayıcıda yine de döngü oluyorsa tarayıcı eklentisi (uBlock/Privacy) veya çerez koruması reCAPTCHA'yı engelliyordur.",
                })
            else:
                checks.append({
                    "id": "mal_login",
                    "title": "MyAnimeList Giriş Sayfası",
                    "status": "warn",
                    "detail": f"HTTP {resp.status} döndü ama standart giriş formu algılanamadı.",
                })
    except urllib.error.HTTPError as exc:
        status_kind = "warn" if exc.code in (403, 429, 503) else "fail"
        msg = (
            f"MAL giriş sayfası HTTP {exc.code} döndürdü (Cloudflare / hız sınırı engeli olabilir — VPN kapatıp birkaç dakika bekle)."
            if exc.code in (403, 429, 503)
            else f"MAL giriş sayfası hatası: HTTP {exc.code}"
        )
        checks.append({"id": "mal_login", "title": "MyAnimeList Giriş Sayfası", "status": status_kind, "detail": msg})
        blockers.append(f"MAL giriş sayfası HTTP {exc.code} döndürdü.")
    except Exception as exc:
        checks.append({
            "id": "mal_login",
            "title": "MyAnimeList Giriş Sayfası",
            "status": "fail",
            "detail": f"myanimelist.net adresine ulaşılamadı: {exc}",
        })
        blockers.append("myanimelist.net adresine ulaşılamıyor.")

    # 4. MAL API v2 Client ID check
    if not cid:
        checks.append({
            "id": "mal_client_id",
            "title": "MAL API v2 Client ID",
            "status": "warn",
            "detail": "Henüz Client ID girilmemiş. OAuth2 başlatmak için önce Client ID girip Kaydet'e bas.",
        })
    else:
        try:
            probe = _mal_http_json(
                f"{MAL_API_BASE}/anime/1?fields=id,title",
                headers={"X-MAL-CLIENT-ID": cid},
                timeout=7.0,
            )
            if probe.get("id"):
                checks.append({
                    "id": "mal_client_id",
                    "title": "MAL API v2 Client ID",
                    "status": "ok",
                    "detail": "Client ID geçerli ve MAL API v2 sunucusu doğruladı ✓",
                })
            else:
                checks.append({"id": "mal_client_id", "title": "MAL API v2 Client ID", "status": "warn", "detail": "Beklenmeyen API yanıtı."})
        except urllib.error.HTTPError as exc:
            detail = _extract_mal_http_error(exc)
            checks.append({
                "id": "mal_client_id",
                "title": "MAL API v2 Client ID",
                "status": "fail",
                "detail": f"Client ID reddedildi ({detail}). MAL API Konsolundaki Client ID'yi kontrol et.",
            })
            blockers.append("MAL Client ID geçersiz.")
        except Exception as exc:
            checks.append({"id": "mal_client_id", "title": "MAL API v2 Client ID", "status": "fail", "detail": f"API sunucusuna ulaşılamadı: {exc}"})

    # 5. Local Redirect URI & active server port check
    if r_info["port_mismatch"] or r_info["wrong_path"]:
        checks.append({
            "id": "redirect_uri",
            "title": "Yerel Sunucu Portu & Redirect URI Uyumu",
            "status": "fail",
            "detail": " ".join(r_info["warnings"]) + f" Önerilen: {r_info['expected_redirect_uri']}",
        })
        blockers.append("Redirect URI portu/yolu aktif sunucuyla uyuşmuyor.")
    elif r_info["warnings"]:
        checks.append({
            "id": "redirect_uri",
            "title": "Yerel Sunucu Portu & Redirect URI Uyumu",
            "status": "warn",
            "detail": " ".join(r_info["warnings"]),
        })
    else:
        checks.append({
            "id": "redirect_uri",
            "title": "Yerel Sunucu Portu & Redirect URI Uyumu",
            "status": "ok",
            "detail": f"Aktif port ({r_info['server_port']}) ve Redirect URI uyumlu ✓ MAL API Konsolundaki 'App Redirect URL' kutusunda da birebir '{r_info['redirect_uri']}' yazmalı (App Type: 'other' önerilir).",
        })

    diag_state = get_mal_oauth_diagnostics(server_port=server_port)
    if blockers:
        summary = "🚨 Teşhis tamamlandı — düzeltilmesi gereken engel bulundu: " + " ".join(blockers)
    else:
        summary = (
            "✅ Ağ, Google reCAPTCHA v3, Client ID ve yerel port testlerinin tamamı başarılı! "
            "Tarayıcıda hâlâ şifre döngüsü yaşıyorsan sorun sadece o tarayıcıdaki bir eklenti/çerez ayarındadır: "
            "önce '① MAL'da Oturum Aç' ile normal tarayıcında giriş yap, ardından '② İzin Sayfasını Aç'a tıkla."
        )

    return {
        "ok": True,
        "has_blocker": bool(blockers),
        "summary_tr": summary,
        "checks": checks,
        "redirect_check": r_info,
        "latest_attempt": diag_state.get("latest_attempt"),
    }


def _load_persisted_oauth_pending() -> dict[str, dict[str, Any]]:
    """Yeniden başlatma sonrası PKCE verifier kaybını önlemek için bekleyen OAuth oturumlarını SQLite'tan okur."""
    now_t = time.time()
    try:
        with db.DB_LOCK:
            conn = db.get_db()
            try:
                row = conn.execute(
                    "SELECT value_json FROM settings WHERE setting_key = 'mal_oauth_pending'"
                ).fetchone()
            finally:
                conn.close()
        if not row:
            return {}
        data = json.loads(row["value_json"])
        if not isinstance(data, dict):
            return {}
        return {
            str(k): v
            for k, v in data.items()
            if isinstance(v, dict) and now_t - float(v.get("created", 0)) <= 1800
        }
    except Exception:
        return {}


def _save_persisted_oauth_pending(pending_map: dict[str, dict[str, Any]]) -> None:
    try:
        ts = db.now_iso()
        with db.DB_LOCK:
            conn = db.get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO settings (setting_key, value_json, updated_at)
                    VALUES ('mal_oauth_pending', ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(pending_map, ensure_ascii=False), ts),
                )
                conn.commit()
            finally:
                conn.close()
    except Exception:
        pass


def _post_mal_token_with_fallback(
    form_data: dict[str, Any],
    *,
    client_id: str,
    client_secret: str,
    timeout: float = 12.0,
) -> dict[str, Any]:
    """
    MAL /v1/oauth2/token isteğini form gövdesiyle gönderir; Client Secret varsa ve HTTP 401
    dönerse RFC 6749 HTTP Basic Auth (Authorization: Basic) başlığıyla otomatik tekrar dener.
    """
    try:
        return _mal_http_json(MAL_TOKEN_URL, method="POST", form_data=form_data, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 401 and client_secret and client_id:
            basic_raw = f"{client_id}:{client_secret}".encode("utf-8")
            basic_b64 = base64.b64encode(basic_raw).decode("ascii")
            basic_form = {k: v for k, v in form_data.items() if k not in ("client_id", "client_secret")}
            return _mal_http_json(
                MAL_TOKEN_URL,
                method="POST",
                headers={"Authorization": f"Basic {basic_b64}"},
                form_data=basic_form,
                timeout=timeout,
            )
        raise


def render_mal_oauth_callback_http_response(qs: dict[str, list[str]]) -> tuple[int, bytes]:
    """
    Hem sabit geçici OAuth dinleyicisi (127.0.0.1:47829/callback) hem de ana sunucudaki
    /api/sync/mal/oauth/callback için ortak HTML yanıtını üretir.
    """
    code = (qs.get("code", [""])[0] or "").strip()
    state = (qs.get("state", [""])[0] or "").strip()
    err = (qs.get("error", [""])[0] or "").strip()
    err_desc = (
        qs.get("error_description", [""])[0]
        or qs.get("message", [""])[0]
        or qs.get("hint", [""])[0]
        or ""
    ).strip()

    if err:
        diag_entry = record_mal_oauth_callback_error(state, err, err_desc)
        app_logger.warning("mal_sync", f"OAuth2 callback MAL hatası: {err} ({err_desc[:120]})")
        diag_msg = html.escape(str(diag_entry.get("diagnosis_tr") or err))
        safe_err = html.escape(err)
        html_page = (
            "<!doctype html><html lang='tr'><meta charset='utf-8'>"
            "<body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:10px;padding:20px;text-align:center'>"
            f"<h2>⚠️ MyAnimeList bağlantısı tamamlanamadı ({safe_err})</h2><p style='max-width:560px'>{diag_msg}</p>"
            "<p style='color:#94a3b8'>Bu sekmeyi kapatıp Medya Günlüğü uygulamasına dönebilirsin.</p></body></html>"
        )
        return 400, html_page.encode("utf-8")

    try:
        res = complete_mal_oauth_callback(code, state)
        uname = html.escape(str(res.get("username") or "MyAnimeList"))
        app_logger.info("mal_sync", f"OAuth2 bağlantısı tamamlandı (@{res.get('username') or 'MAL'}, kaynak={res.get('client_source') or '?'})")
        html_page = (
            "<!doctype html><html lang='tr'><meta charset='utf-8'>"
            "<body style='background:#0b1120;color:#e2e8f0;font-family:sans-serif;display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:12px;text-align:center;padding:20px'>"
            "<div style='font-size:48px'>✅</div>"
            f"<h2 style='margin:0;color:#4ade80'>{uname} hesabı bağlandı!</h2>"
            "<p style='color:#94a3b8;max-width:460px'>Resmi MyAnimeList API v2 ve anlık 2 yönlü Anime/Manga eşitlemesi hazır. Bu sekmeyi kapatıp Medya Günlüğü'ne dönebilirsin.</p>"
            "<script>setTimeout(function(){try{window.close();}catch(e){}},1800);</script>"
            "</body></html>"
        )
        return 200, html_page.encode("utf-8")
    except Exception as exc:
        app_logger.error("mal_sync", f"OAuth2 callback başarısız: {exc}")
        safe_exc = html.escape(str(exc))
        html_page = (
            "<!doctype html><html lang='tr'><meta charset='utf-8'>"
            "<body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:10px;text-align:center;padding:20px'>"
            f"<h2>⚠️ Bağlantı tamamlanamadı</h2><p style='max-width:560px'>{safe_exc}</p>"
            "<p style='color:#94a3b8'>Bu sekmeyi kapatıp Medya Günlüğü'nde tekrar deneyebilir veya adres çubuğundaki URL'yi manuel olarak yapıştırabilirsin.</p></body></html>"
        )
        return 400, html_page.encode("utf-8")


class _EphemeralOAuthHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _schedule_ephemeral_listener_shutdown(delay_sec: float) -> None:
    global _CALLBACK_IDLE_TIMER
    with _CALLBACK_SRV_LOCK:
        if _CALLBACK_IDLE_TIMER is not None:
            try:
                _CALLBACK_IDLE_TIMER.cancel()
            except Exception:
                pass
        t = threading.Timer(delay_sec, stop_ephemeral_oauth_listener)
        t.daemon = True
        t.start()
        _CALLBACK_IDLE_TIMER = t


def is_ephemeral_oauth_listener_running() -> bool:
    with _CALLBACK_SRV_LOCK:
        return _CALLBACK_SRV is not None


def stop_ephemeral_oauth_listener() -> None:
    """Sabit geçici OAuth callback portunu temiz şekilde kapatır."""
    global _CALLBACK_SRV, _CALLBACK_SRV_BIND, _CALLBACK_IDLE_TIMER
    srv_to_stop: ThreadingHTTPServer | None = None
    with _CALLBACK_SRV_LOCK:
        if _CALLBACK_IDLE_TIMER is not None:
            try:
                _CALLBACK_IDLE_TIMER.cancel()
            except Exception:
                pass
            _CALLBACK_IDLE_TIMER = None
        srv_to_stop = _CALLBACK_SRV
        _CALLBACK_SRV = None
        _CALLBACK_SRV_BIND = None
    if srv_to_stop is not None:
        try:
            srv_to_stop.shutdown()
        except Exception:
            pass
        try:
            srv_to_stop.server_close()
        except Exception:
            pass


def start_ephemeral_oauth_listener(
    host: str | None = None,
    port: int | None = None,
    idle_timeout: float = 600.0,
) -> dict[str, Any]:
    """
    Mihon'un özel geri dönüş şemasının masaüstü karşılığı:
    Sadece OAuth2 girişi sırasında sabit yerel portta (varsayılan 127.0.0.1:47829/callback)
    hafif bir dinleyici başlatır; başarılı girişten ~1.5 sn sonra veya bekleme süresi dolunca kapanır.
    """
    global _CALLBACK_SRV, _CALLBACK_SRV_BIND
    bind_host = str(host or getattr(config, "MAL_OAUTH_CALLBACK_HOST", config.DEFAULT_HOST) or config.DEFAULT_HOST)
    bind_port = int(getattr(config, "MAL_OAUTH_CALLBACK_PORT", 47829) if port is None else port)
    cb_path = str(getattr(config, "MAL_OAUTH_CALLBACK_PATH", "/callback") or "/callback")

    with _CALLBACK_SRV_LOCK:
        if _CALLBACK_SRV is not None and _CALLBACK_SRV_BIND is not None:
            cur_host, cur_port = _CALLBACK_SRV_BIND
            if cur_host == bind_host and (bind_port == 0 or cur_port == bind_port):
                actual_port = cur_port
                already = True
            else:
                already = False
        else:
            already = False

    if already:
        _schedule_ephemeral_listener_shutdown(idle_timeout)
        return {
            "started": True,
            "already_running": True,
            "host": bind_host,
            "port": actual_port,
            "redirect_uri": f"http://{bind_host}:{actual_port}{cb_path}",
        }

    # Farklı bir port isteniyorsa önce eskisini kapat
    stop_ephemeral_oauth_listener()

    class _MalCallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            norm = parsed.path.rstrip("/") or "/"
            if norm == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if norm not in (cb_path.rstrip("/"), "/api/sync/mal/oauth/callback"):
                body = b"Not Found"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            qs = urllib.parse.parse_qs(parsed.query)
            status, payload = render_mal_oauth_callback_http_response(qs)
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            if status == 200:
                # Tarayıcı başarı sayfasını aldıktan hemen sonra geçici portu serbest bırak
                _schedule_ephemeral_listener_shutdown(1.5)

    try:
        srv = _EphemeralOAuthHTTPServer((bind_host, bind_port), _MalCallbackHandler)
    except OSError as exc:
        return {
            "started": False,
            "error": str(exc),
            "host": bind_host,
            "port": bind_port,
        }

    actual_port = int(srv.server_address[1])
    with _CALLBACK_SRV_LOCK:
        _CALLBACK_SRV = srv
        _CALLBACK_SRV_BIND = (bind_host, actual_port)

    threading.Thread(target=srv.serve_forever, daemon=True, name="mal-oauth-callback-srv").start()
    _schedule_ephemeral_listener_shutdown(idle_timeout)
    return {
        "started": True,
        "already_running": False,
        "host": bind_host,
        "port": actual_port,
        "redirect_uri": f"http://{bind_host}:{actual_port}{cb_path}",
    }


def start_mal_oauth(redirect_uri: str = "", server_port: int | None = None) -> dict[str, Any]:
    cfg = load_mal_api_settings()
    client_id, _, client_source = resolve_effective_mal_client(cfg)
    if not client_id:
        raise ValueError(
            "MAL Client ID tanımlı değil. Ortak tek-tık bağlantı için backend/config.py içindeki "
            "MAL_DEFAULT_PUBLIC_CLIENT_ID alanını doldur veya 'Gelişmiş API Ayarları'ndan kendi App Type: 'other' Client ID'ni gir."
        )

    port = int(server_port or config.DEFAULT_PORT)
    fixed_host = str(getattr(config, "MAL_OAUTH_CALLBACK_HOST", config.DEFAULT_HOST) or config.DEFAULT_HOST)
    fixed_port = int(getattr(config, "MAL_OAUTH_CALLBACK_PORT", 47829))
    fixed_cb = str(getattr(config, "MAL_DEFAULT_REDIRECT_URI", f"http://{fixed_host}:{fixed_port}/callback"))
    main_cb = f"http://{config.DEFAULT_HOST}:{port}/api/sync/mal/oauth/callback"

    explicit_cb = redirect_uri.strip() or str(cfg.get("redirect_uri") or "").strip()
    cb_uri = explicit_cb or fixed_cb

    # Sabit geçici OAuth portu hedefleniyorsa hafif callback sunucusunu otomatik başlat
    parsed_cb = urllib.parse.urlparse(cb_uri)
    cb_host = (parsed_cb.hostname or "").lower()
    cb_port = parsed_cb.port or (443 if parsed_cb.scheme == "https" else 80)
    listener_info: dict[str, Any] = {"started": False}
    if cb_host in ("127.0.0.1", "localhost") and cb_port == fixed_port:
        listener_info = start_ephemeral_oauth_listener(host=fixed_host, port=fixed_port)
        if not listener_info.get("started") and not explicit_cb:
            # 47829 başka bir program tarafından tutuluyorsa ana uygulama portuna sorunsuz düş
            cb_uri = main_cb

    r_info = analyze_redirect_uri(cb_uri, server_port=port)
    state = secrets.token_hex(16)
    # Birebir Mihon (MyAnimeListApi.kt) PKCE standardı: 128 karakter URL-safe verifier + plain
    verifier = secrets.token_hex(64)

    persisted_snapshot: dict[str, dict[str, Any]] = {}
    with _OAUTH_LOCK:
        now_t = time.time()
        persisted = _load_persisted_oauth_pending()
        for k, v in persisted.items():
            _OAUTH_PENDING.setdefault(k, v)
        stale = [k for k, v in _OAUTH_PENDING.items() if now_t - float(v.get("created", 0)) > 1800]
        for k in stale:
            _OAUTH_PENDING.pop(k, None)
        _OAUTH_PENDING[state] = {
            "verifier": verifier,
            "redirect_uri": cb_uri,
            "client_source": client_source,
            "created": now_t,
        }
        persisted_snapshot = dict(_OAUTH_PENDING)
        _OAUTH_DIAG_HISTORY.append(
            {
                "state_key": state,
                "state_preview": state[:8],
                "started_at": db.now_iso(),
                "started_epoch": now_t,
                "redirect_uri": cb_uri,
                "server_port": port,
                "port_mismatch": r_info["port_mismatch"],
                "redirect_warnings": r_info["warnings"],
                "browser_used": "Tarayıcı",
                "browser_id": "system",
                "isolated_mode": False,
                "client_source": client_source,
                "stage": "waiting_for_callback",
                "callback_received": False,
                "callback_at": "",
                "http_status": 0,
                "error_code": "",
                "error_detail": "",
                "oauth_username": "",
            }
        )
        if len(_OAUTH_DIAG_HISTORY) > 10:
            del _OAUTH_DIAG_HISTORY[:-10]
    _save_persisted_oauth_pending(persisted_snapshot)

    qs = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "code_challenge": verifier,
            "code_challenge_method": "plain",
            "state": state,
            "redirect_uri": cb_uri,
        }
    )
    return {
        "auth_url": f"{MAL_AUTH_URL}?{qs}",
        "login_url": MAL_LOGIN_URL,
        "state": state,
        "redirect_uri": cb_uri,
        "client_source": client_source,
        "callback_listener_active": bool(listener_info.get("started")),
        "redirect_check": r_info,
    }


def complete_mal_oauth_callback(code: str, state: str) -> dict[str, Any]:
    if not code or not state:
        with _OAUTH_LOCK:
            item = _find_diag_entry_locked(state)
            if item is not None:
                item["stage"] = "mal_returned_error"
                item["callback_received"] = True
                item["callback_at"] = db.now_iso()
                item["error_code"] = "missing_code_or_state"
                item["error_detail"] = "Callback isteğinde code veya state parametresi eksik."
        raise ValueError("MAL yetkilendirme kodu veya state parametresi eksik.")
    persisted_after: dict[str, dict[str, Any]] | None = None
    with _OAUTH_LOCK:
        pending = _OAUTH_PENDING.pop(state, None)
        if pending is None:
            disk_pending = _load_persisted_oauth_pending()
            pending = disk_pending.pop(state, None)
            if pending is not None:
                persisted_after = disk_pending
        else:
            disk_pending = _load_persisted_oauth_pending()
            disk_pending.pop(state, None)
            persisted_after = disk_pending
        diag_item = _find_diag_entry_locked(state)
        if not pending:
            if diag_item is not None:
                diag_item["stage"] = "state_mismatch_or_expired"
                diag_item["callback_received"] = True
                diag_item["callback_at"] = db.now_iso()
                diag_item["error_code"] = "invalid_or_expired_state"
                diag_item["error_detail"] = "OAuth state eşleşmedi veya 30 dakikalık süre doldu."
        elif diag_item is not None:
            diag_item["callback_received"] = True
            diag_item["callback_at"] = db.now_iso()
    if persisted_after is not None:
        _save_persisted_oauth_pending(persisted_after)
    if not pending:
        raise ValueError("OAuth oturumu zaman aşımına uğradı veya geçersiz. Lütfen eski sekmeleri kapatıp tekrar '② İzin Sayfasını Aç'a tıkla.")

    cfg = load_mal_api_settings()
    client_id, client_secret, client_source = resolve_effective_mal_client(cfg)
    if pending.get("client_source") == "builtin":
        client_secret = ""
    if not client_id:
        raise ValueError("MAL Client ID bulunamadı.")

    form = {
        "client_id": client_id,
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": pending["verifier"],
        "redirect_uri": pending["redirect_uri"],
    }
    if client_secret:
        form["client_secret"] = client_secret

    try:
        tok = _post_mal_token_with_fallback(
            form,
            client_id=client_id,
            client_secret=client_secret,
            timeout=12.0,
        )
    except urllib.error.HTTPError as exc:
        body_err = exc.read(4096).decode("utf-8", errors="replace")
        err_code = f"http_{exc.code}"
        err_msg = body_err[:240]
        try:
            parsed_err = json.loads(body_err)
            err_code = str(parsed_err.get("error") or err_code)
            parts = [str(parsed_err.get(k) or "").strip() for k in ("error", "message", "hint")]
            err_msg = " — ".join(p for p in parts if p) or err_msg
        except Exception:
            pass
        with _OAUTH_LOCK:
            if diag_item is not None:
                diag_item["stage"] = "token_exchange_failed"
                diag_item["http_status"] = exc.code
                diag_item["error_code"] = err_code
                diag_item["error_detail"] = err_msg
        hint_extra = ""
        if "invalid_client" in err_code.lower():
            hint_extra = (
                " (İpucu: MAL API Konsolunda App Type 'web' ise Client Secret zorunludur; 'other' ise Client Secret boş olmalıdır.)"
            )
        raise ValueError(f"MAL token alınamadı (HTTP {exc.code}): {err_msg}{hint_extra}") from exc
    except Exception as exc:
        with _OAUTH_LOCK:
            if diag_item is not None:
                diag_item["stage"] = "token_exchange_failed"
                diag_item["error_code"] = "network_error"
                diag_item["error_detail"] = str(exc)
        raise ValueError(f"MAL token sunucusuna bağlanılamadı: {exc}") from exc

    access_token = str(tok.get("access_token") or "").strip()
    refresh_token = str(tok.get("refresh_token") or "").strip()
    expires_in = int(tok.get("expires_in") or 3600)
    if not access_token:
        with _OAUTH_LOCK:
            if diag_item is not None:
                diag_item["stage"] = "token_exchange_failed"
                diag_item["error_code"] = "empty_access_token"
                diag_item["error_detail"] = "MAL yanıtında access_token yok."
        raise ValueError("MAL geçerli bir access_token döndürmedi.")

    # Fetch @me username
    oauth_user = ""
    try:
        me = _mal_http_json(f"{MAL_API_BASE}/users/@me", headers={"Authorization": f"Bearer {access_token}"})
        oauth_user = str(me.get("name") or "").strip()
    except Exception:
        pass

    save_mal_api_settings(
        {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_expires_at": int(time.time()) + expires_in - 60,
            "oauth_username": oauth_user,
            "two_way_push_on_edit": True,
        }
    )
    if oauth_user:
        save_mal_sync_meta(username=oauth_user, source="api_v2_oauth")

    with _OAUTH_LOCK:
        if diag_item is not None:
            diag_item["stage"] = "connected"
            diag_item["http_status"] = 200
            diag_item["oauth_username"] = oauth_user
            diag_item["error_code"] = ""
            diag_item["error_detail"] = ""

    return {"ok": True, "username": oauth_user, "two_way_push_on_edit": True, "client_source": client_source}


def complete_mal_oauth_from_url(callback_url: str) -> dict[str, Any]:
    raw = str(callback_url or "").strip()
    if not raw:
        raise ValueError("Geri dönüş URL'si veya yetkilendirme kodu boş bırakılamaz.")
    code = ""
    state = ""
    if "code=" in raw:
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.query or raw.lstrip("?"))
        code = (qs.get("code", [""])[0] or "").strip()
        state = (qs.get("state", [""])[0] or "").strip()
    elif "://" not in raw and len(raw) >= 16:
        # Kullanıcı adres çubuğundan sadece code parametresini kopyaladıysa
        code = raw
    if not code:
        raise ValueError("Yapıştırılan metinde geçerli bir 'code' parametresi bulunamadı.")
    if not state:
        with _OAUTH_LOCK:
            combined = _load_persisted_oauth_pending()
            combined.update(_OAUTH_PENDING)
            if combined:
                state = max(combined.items(), key=lambda kv: float(kv[1].get("created", 0)))[0]
    res = complete_mal_oauth_callback(code, state)
    _schedule_ephemeral_listener_shutdown(0.2)
    return res


def disconnect_mal_oauth() -> None:
    _schedule_ephemeral_listener_shutdown(0.1)
    save_mal_api_settings(
        {
            "access_token": "",
            "refresh_token": "",
            "token_expires_at": 0,
            "oauth_username": "",
            "two_way_push_on_edit": False,
        }
    )


def _get_valid_oauth_access_token(cfg: dict[str, Any] | None = None) -> str:
    c = cfg or load_mal_api_settings()
    token = str(c.get("access_token") or "").strip()
    if not token:
        return ""
    exp = int(c.get("token_expires_at") or 0)
    if exp > 0 and time.time() >= exp:
        ref = str(c.get("refresh_token") or "").strip()
        cid, csec, _ = resolve_effective_mal_client(c)
        if ref and cid:
            try:
                form = {"client_id": cid, "grant_type": "refresh_token", "refresh_token": ref}
                if csec:
                    form["client_secret"] = csec
                tok = _post_mal_token_with_fallback(form, client_id=cid, client_secret=csec, timeout=10.0)
                new_at = str(tok.get("access_token") or "").strip()
                new_rt = str(tok.get("refresh_token") or ref).strip()
                exp_in = int(tok.get("expires_in") or 3600)
                if new_at:
                    save_mal_api_settings(
                        {
                            "access_token": new_at,
                            "refresh_token": new_rt,
                            "token_expires_at": int(time.time()) + exp_in - 60,
                        }
                    )
                    return new_at
            except Exception:
                pass
    return token


# -------------------- Official MAL API v2 Fetch & Parse --------------------

def parse_mal_api_v2_node(row: dict[str, Any], media_type: str, include_synopsis: bool = True) -> dict[str, Any] | None:
    """MAL API v2 animelist/mangalist yanıtındaki tek bir node + list_status öğesini yerel kayıt biçimine çevirir."""
    node = row.get("node") or {}
    ls = row.get("list_status") or {}
    title = str(node.get("title") or "").strip()
    if not title:
        return None
    mal_id = str(node.get("id") or "").strip()
    pic = node.get("main_picture") or {}
    cover = str(pic.get("large") or pic.get("medium") or "").strip()
    rel_date = db.parse_flexible_release_date(node.get("start_date") or "")

    synopsis = ""
    if include_synopsis and node.get("synopsis"):
        synopsis = str(node.get("synopsis") or "").strip()[:3000]

    if media_type == "anime":
        studios = ", ".join(
            str(s.get("name") or "").strip()
            for s in (node.get("studios") or [])
            if isinstance(s, dict) and s.get("name")
        )
        return {
            "title": title,
            "category": "anime",
            "status": map_mal_status(ls.get("status")),
            "start_date": db.parse_flexible_date(ls.get("start_date")),
            "end_date": db.parse_flexible_date(ls.get("finish_date")),
            "release_date": rel_date,
            "progress_current": float(ls.get("num_episodes_watched") or 0),
            "progress_total": float(node.get("num_episodes") or 0),
            "progress_unit": "bölüm",
            "rating": min(10.0, float(ls.get("score") or 0)),
            "platform_meta": studios or "MyAnimeList",
            "notes": str(ls.get("comments") or "").strip(),
            "synopsis": synopsis,
            "cover_url": cover,
            "external_id": f"mal:anime:{mal_id}" if mal_id else "",
        }

    authors_list: list[str] = []
    for a in (node.get("authors") or []):
        if not isinstance(a, dict):
            continue
        an = a.get("node") if isinstance(a.get("node"), dict) else a
        full = f"{an.get('first_name') or ''} {an.get('last_name') or ''}".strip()
        if full:
            authors_list.append(full)
    authors = ", ".join(dict.fromkeys(authors_list))

    return {
        "title": title,
        "category": "manga",
        "status": map_mal_status(ls.get("status")),
        "start_date": db.parse_flexible_date(ls.get("start_date")),
        "end_date": db.parse_flexible_date(ls.get("finish_date")),
        "release_date": rel_date,
        "progress_current": float(ls.get("num_chapters_read") or 0),
        "progress_total": float(node.get("num_chapters") or 0),
        "progress_unit": "bölüm",
        "rating": min(10.0, float(ls.get("score") or 0)),
        "platform_meta": authors or "MyAnimeList",
        "notes": str(ls.get("comments") or "").strip(),
        "synopsis": synopsis,
        "cover_url": cover,
        "external_id": f"mal:manga:{mal_id}" if mal_id else "",
    }


def fetch_mal_api_v2_list(
    username: str,
    media_type: str,
    *,
    client_id: str = "",
    access_token: str = "",
    include_synopsis: bool = True,
) -> list[dict[str, Any]]:
    if media_type not in ("anime", "manga"):
        raise ValueError("Geçersiz liste türü.")

    headers: dict[str, str] = {}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
        if client_id:
            headers["X-MAL-CLIENT-ID"] = client_id
        target_user = "@me"
    elif client_id:
        headers["X-MAL-CLIENT-ID"] = client_id
        user = username.strip()
        if not re.match(r"^[A-Za-z0-9_-]{2,32}$", user):
            raise ValueError("Geçersiz MAL kullanıcı adı (sadece harf, rakam, _ ve - kullanılabilir).")
        target_user = urllib.parse.quote(user)
    else:
        raise ValueError("MAL API v2 için Client ID veya OAuth2 bağlantısı gereklidir.")

    list_slug = "animelist" if media_type == "anime" else "mangalist"
    # Official MAL API v2 uses flat comma-separated fields (NO GraphQL-style curly braces like authors{...} or list_status{...}!)
    if media_type == "anime":
        rich_fields = "list_status,num_episodes,main_picture,start_date,studios"
        mid_fields = "list_status,num_episodes,main_picture,start_date"
        min_fields = "list_status,num_episodes,main_picture"
    else:
        rich_fields = "list_status,num_chapters,main_picture,start_date,authors"
        mid_fields = "list_status,num_chapters,main_picture,start_date"
        min_fields = "list_status,num_chapters,main_picture"
    if include_synopsis:
        rich_fields += ",synopsis"
        mid_fields += ",synopsis"

    qs_rich = urllib.parse.urlencode({"fields": rich_fields, "limit": "1000", "nsfw": "true"})
    qs_mid = urllib.parse.urlencode({"fields": mid_fields, "limit": "1000"})
    qs_min = urllib.parse.urlencode({"fields": min_fields, "limit": "1000"})
    next_url: str | None = f"{MAL_API_BASE}/users/{target_user}/{list_slug}?{qs_rich}"
    fallback_urls = [
        f"{MAL_API_BASE}/users/{target_user}/{list_slug}?{qs_mid}",
        f"{MAL_API_BASE}/users/{target_user}/{list_slug}?{qs_min}",
    ]
    used_min_fallback = False
    items: list[dict[str, Any]] = []

    for page_idx in range(10):
        if not next_url:
            break
        try:
            payload = _mal_http_json(next_url, headers=headers, timeout=12.0)
        except urllib.error.HTTPError as exc:
            # If first page failed with 400 on extended fields/nsfw, try mid-tier (preserving dates/synopsis) then minimal fields
            if exc.code == 400 and page_idx == 0 and not used_min_fallback:
                used_min_fallback = True
                payload = None
                last_fb_exc: urllib.error.HTTPError = exc
                for fb_url in fallback_urls:
                    try:
                        payload = _mal_http_json(fb_url, headers=headers, timeout=12.0)
                        break
                    except urllib.error.HTTPError as exc2:
                        last_fb_exc = exc2
                        continue
                if payload is None:
                    detail2 = _extract_mal_http_error(last_fb_exc)
                    raise ValueError(f"MAL API v2 {media_type} listesi çekilemedi: {detail2}") from last_fb_exc
            else:
                detail = _extract_mal_http_error(exc)
                if exc.code == 401:
                    raise ValueError(f"MAL API kimlik doğrulaması başarısız ({detail}) — Client ID geçersiz veya OAuth2 süresi dolmuş.") from exc
                if exc.code in (403, 404):
                    raise ValueError(
                        f"MAL API v2 üzerinden {media_type} listesine erişilemedi ({detail}). "
                        "Liste Gizli (Private) ise OAuth2 ile hesabını bağlayabilir veya .xml.gz yükleyebilirsin."
                    ) from exc
                raise ValueError(f"MAL API v2 hatası ({detail}).") from exc

        for row in (payload.get("data") or []):
            if not isinstance(row, dict):
                continue
            parsed = parse_mal_api_v2_node(row, media_type, include_synopsis=include_synopsis)
            if parsed:
                items.append(parsed)

        next_url = str((payload.get("paging") or {}).get("next") or "").strip() or None
        if next_url and page_idx < 9:
            time.sleep(0.2)

    return items


# -------------------- 2-Way Push (App -> MAL API v2) --------------------

def build_mal_push_form(entry: dict[str, Any], media_type: str) -> dict[str, Any]:
    form: dict[str, Any] = {
        "status": reverse_mal_status(entry.get("status") or "planned", media_type),
        "score": max(0, min(10, int(round(float(entry.get("rating") or 0))))),
    }
    prog = max(0, int(round(float(entry.get("progress_current") or 0))))
    if media_type == "manga":
        form["num_chapters_read"] = prog
    else:
        form["num_watched_episodes"] = prog

    sd = db.parse_flexible_date(entry.get("start_date"))
    ed = db.parse_flexible_date(entry.get("end_date"))
    if sd:
        form["start_date"] = sd
    if ed:
        form["finish_date"] = ed
    notes = str(entry.get("notes") or "").strip()
    if notes:
        form["comments"] = notes[:500]
    return form


def push_entry_to_mal(entry: dict[str, Any], access_token: str = "") -> dict[str, Any]:
    ext = str(entry.get("external_id") or "").strip()
    parts = ext.split(":")
    if len(parts) != 3 or parts[0] != "mal" or parts[1] not in ("anime", "manga") or not parts[2].isdigit():
        return {"pushed": False, "reason": "not_mal_linked"}

    token = access_token or _get_valid_oauth_access_token()
    if not token:
        raise ValueError("MAL'a geri yazmak (2 yönlü senkron) için önce OAuth2 ile MAL hesabını bağlamalısın.")

    media_type, mal_id = parts[1], parts[2]
    form = build_mal_push_form(entry, media_type)
    url = f"{MAL_API_BASE}/{media_type}/{mal_id}/my_list_status"
    cfg = load_mal_api_settings()
    eff_cid, _, _ = resolve_effective_mal_client(cfg)
    hdrs = {"Authorization": f"Bearer {token}"}
    if eff_cid:
        hdrs["X-MAL-CLIENT-ID"] = eff_cid
    try:
        res = _mal_http_json(
            url,
            method="PATCH",
            headers=hdrs,
            form_data=form,
            timeout=10.0,
        )
        return {"pushed": True, "mal_id": mal_id, "media_type": media_type, "response": res}
    except urllib.error.HTTPError as exc:
        detail = _extract_mal_http_error(exc)
        raise ValueError(f"MAL'a gönderilemedi ({detail})") from exc


def push_linked_entries_to_mal(entry_id: int | None = None, limit: int = 50) -> dict[str, Any]:
    token = _get_valid_oauth_access_token()
    if not token:
        raise ValueError("MAL'a değişiklik göndermek için önce OAuth2 ile MAL hesabını bağlamalısın.")

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            if entry_id is not None:
                rows = conn.execute("SELECT * FROM entries WHERE id = ?", (int(entry_id),)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM entries WHERE external_id LIKE 'mal:%' ORDER BY updated_at DESC LIMIT ?",
                    (max(1, min(200, int(limit or 50))),),
                ).fetchall()
        finally:
            conn.close()

    entries = [db.row_to_dict(r) for r in rows]
    pushed = 0
    failed = 0
    errors: list[str] = []
    for ent in entries:
        try:
            r = push_entry_to_mal(ent, access_token=token)
            if r.get("pushed"):
                pushed += 1
        except Exception as exc:
            failed += 1
            errors.append(f"{ent['title']}: {exc}")
        if len(entries) > 1:
            time.sleep(0.25)

    if pushed > 0:
        save_mal_sync_meta(source="api_v2_push")
    return {"ok": True, "pushed": pushed, "failed": failed, "total": len(entries), "errors": errors[:5]}


def maybe_auto_push_entry_async(entry: dict[str, Any]) -> None:
    """2 yönlü otomatik gönderim açıksa güncellenen MAL Anime/Manga kaydını arka planda (engel olmadan) MAL'a yollar."""
    cat = str(entry.get("category") or "").strip().lower()
    if cat not in ("anime", "manga"):
        return
    ext = str(entry.get("external_id") or "")
    if not ext.startswith(f"mal:{cat}:"):
        return
    cfg = load_mal_api_settings()
    if not cfg.get("two_way_push_on_edit") or not cfg.get("access_token"):
        return

    def _worker() -> None:
        try:
            r = push_entry_to_mal(entry)
            if r.get("pushed"):
                save_mal_sync_meta(source="api_v2_auto_push")
        except Exception as exc:
            app_logger.warning("mal_sync", f"Otomatik MAL gönderimi başarısız ({entry.get('title', '')}): {exc}")

    threading.Thread(target=_worker, daemon=True).start()


# -------------------- Legacy Zero-API-Key XML & Public Fetchers --------------------

def parse_mal_xml_bytes(raw_bytes: bytes) -> tuple[str, list[dict[str, Any]]]:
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

    def _txt(node: ET.Element, tag: str) -> str:
        el = node.find(tag)
        return (el.text or "").strip() if el is not None else ""

    def _num(node: ET.Element, tag: str) -> float:
        try:
            return max(0.0, float(_txt(node, tag)))
        except ValueError:
            return 0.0

    anime_nodes = root.findall(".//anime")
    manga_nodes = root.findall(".//manga")
    items: list[dict[str, Any]] = []

    if anime_nodes:
        for node in anime_nodes:
            title = _txt(node, "series_title")
            if not title:
                continue
            mal_id = _txt(node, "series_animedb_id")
            items.append(
                {
                    "title": title,
                    "category": "anime",
                    "status": map_mal_status(_txt(node, "my_status")),
                    "start_date": db.parse_flexible_date(_txt(node, "my_start_date")),
                    "end_date": db.parse_flexible_date(_txt(node, "my_finish_date")),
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
        return "anime", items

    if manga_nodes:
        for node in manga_nodes:
            title = _txt(node, "manga_title")
            if not title:
                continue
            mal_id = _txt(node, "manga_mangadb_id")
            items.append(
                {
                    "title": title,
                    "category": "manga",
                    "status": map_mal_status(_txt(node, "my_status")),
                    "start_date": db.parse_flexible_date(_txt(node, "my_start_date")),
                    "end_date": db.parse_flexible_date(_txt(node, "my_finish_date")),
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
        return "manga", items

    raise ValueError("XML içinde <anime> veya <manga> kaydı bulunamadı.")


def fetch_mal_public_list(username: str, media_type: str) -> list[dict[str, Any]]:
    user = username.strip()
    if not re.match(r"^[A-Za-z0-9_-]{2,32}$", user):
        raise ValueError("Geçersiz MAL kullanıcı adı (sadece harf, rakam, _ ve - kullanılabilir).")
    if media_type not in ("anime", "manga"):
        raise ValueError("Geçersiz liste türü.")

    list_slug = "animelist" if media_type == "anime" else "mangalist"
    items: list[dict[str, Any]] = []
    offset = 0

    for page_idx in range(20):
        url = f"https://myanimelist.net/{list_slug}/{urllib.parse.quote(user)}/load.json?offset={offset}&status=7"
        try:
            raw, _ = media_utils.fetch_url_bytes(url, timeout=10.0)
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 403, 404):
                raise ValueError(
                    f"'{user}' için {media_type} listesine erişilemedi (kullanıcı bulunamadı veya liste Gizli/Private). "
                    "Resmi MAL API v2 (OAuth2) veya MAL Export (.xml.gz) yüklemeyi kullanabilirsin."
                ) from exc
            raise ValueError(f"MyAnimeList geçici hata verdi (HTTP {exc.code}).") from exc

        try:
            batch = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise ValueError("MyAnimeList beklenmeyen bir yanıt döndürdü.") from exc

        if not isinstance(batch, list):
            if isinstance(batch, dict) and batch.get("errors"):
                raise ValueError("MAL listesi gizli (Private) veya erişilemiyor. OAuth2 bağlantısını veya .xml.gz aktarımını deneyebilirsin.")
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
                items.append(
                    {
                        "title": title,
                        "category": "anime",
                        "status": map_mal_status(row.get("status")),
                        "start_date": db.parse_flexible_date(row.get("start_date_string")),
                        "end_date": db.parse_flexible_date(row.get("finish_date_string")),
                        "progress_current": float(row.get("num_watched_episodes") or 0),
                        "progress_total": float(row.get("anime_num_episodes") or 0),
                        "progress_unit": "bölüm",
                        "rating": min(10.0, float(row.get("score") or 0)),
                        "platform_meta": str(row.get("anime_media_type_string") or "MyAnimeList").strip(),
                        "notes": "",
                        "cover_url": str(row.get("anime_image_path") or "").strip(),
                        "external_id": f"mal:anime:{mal_id}" if mal_id else "",
                    }
                )
            else:
                mal_id = str(row.get("manga_id") or "").strip()
                title = str(row.get("manga_title") or row.get("manga_english") or "").strip()
                if not title:
                    continue
                items.append(
                    {
                        "title": title,
                        "category": "manga",
                        "status": map_mal_status(row.get("status")),
                        "start_date": db.parse_flexible_date(row.get("start_date_string")),
                        "end_date": db.parse_flexible_date(row.get("finish_date_string")),
                        "progress_current": float(row.get("num_read_chapters") or 0),
                        "progress_total": float(row.get("manga_num_chapters") or 0),
                        "progress_unit": "bölüm",
                        "rating": min(10.0, float(row.get("score") or 0)),
                        "platform_meta": str(row.get("manga_media_type_string") or "MyAnimeList").strip(),
                        "notes": "",
                        "cover_url": str(row.get("manga_image_path") or "").strip(),
                        "external_id": f"mal:manga:{mal_id}" if mal_id else "",
                    }
                )

        if len(batch) < 300:
            break
        offset += len(batch)
        if page_idx < 19:
            time.sleep(0.35)

    return items


def sync_mal_smart_pull(
    username: str = "",
    *,
    include_anime: bool = True,
    include_manga: bool = True,
    mode: str = "smart",
    protect_newer_than: str = "",
    protect_unlinked_newer_than: str = "",
) -> dict[str, Any]:
    """OAuth2 veya Client ID varsa resmi MAL API v2'yi, yoksa API'siz public yöntemi kullanarak senkronize eder."""
    if not include_anime and not include_manga:
        raise ValueError("En az Anime veya Manga seçili olmalı.")
    if mode not in ("smart", "add_only"):
        mode = "smart"

    sync_started_at = protect_newer_than or db.now_iso()
    cfg = load_mal_api_settings()
    access_token = _get_valid_oauth_access_token(cfg)
    client_id, _, _ = resolve_effective_mal_client(cfg)
    include_synopsis = bool(cfg.get("include_synopsis", True))

    effective_user = username.strip() or str(cfg.get("oauth_username") or "").strip()
    if not access_token and not effective_user:
        raise ValueError("MAL kullanıcı adını gir veya OAuth2 ile hesabını bağla.")

    if access_token:
        method_used = "api_v2_oauth"
        method_label = "Resmi MAL API v2 (OAuth2)"
    elif client_id:
        method_used = "api_v2_client_id"
        method_label = "Resmi MAL API v2 (Client ID)"
    else:
        method_used = "public_no_api"
        method_label = "Public Liste (API'siz)"

    all_items: list[dict[str, Any]] = []
    warnings: list[str] = []
    for mtype, enabled in (("anime", include_anime), ("manga", include_manga)):
        if not enabled:
            continue
        try:
            if access_token or client_id:
                all_items.extend(
                    fetch_mal_api_v2_list(
                        effective_user,
                        mtype,
                        client_id=client_id,
                        access_token=access_token,
                        include_synopsis=include_synopsis,
                    )
                )
            else:
                all_items.extend(fetch_mal_public_list(effective_user, mtype))
        except ValueError as exc:
            warnings.append(str(exc))

    if not all_items and warnings:
        raise ValueError(" | ".join(warnings))

    stats = sync_external_items(
        all_items,
        mode=mode,
        protect_newer_than=sync_started_at,
        protect_unlinked_newer_than=protect_unlinked_newer_than,
    )
    save_mal_sync_meta(username=effective_user, source=method_used)
    return {
        "ok": True,
        "username": effective_user,
        "method": method_used,
        "method_label": method_label,
        "warnings": warnings,
        **stats,
    }


def sync_mal_bidirectional(
    *,
    include_anime: bool = True,
    include_manga: bool = True,
    mode: str = "smart",
    push_limit: int = 50,
) -> dict[str, Any]:
    """
    Mihon tarzı tek tık 2 yönlü MAL eşitleme (YALNIZCA Anime ve Manga kayıtları):
    1) Önceki eşitlemeden sonra yerelde değiştirilmiş bağlı Anime/Manga kayıtlarını MAL'a gönderir.
    2) Ardından güncel MAL Anime/Manga listesini çekip yerel kütüphaneyle birleştirir (yeni eklenen yerel kayıtları ezmez ve değişmemiş kayıtların updated_at zamanına dokunmaz).
    3) İsimle yeni eşleşip MAL kimliği kazanan taze yerel kayıtları da MAL'a gönderir.
    (Bölüm Isı Haritası kesinlikle MAL'a gönderilmez.)
    """
    if not include_anime and not include_manga:
        raise ValueError("En az Anime veya Manga seçili olmalı.")

    cfg = load_mal_api_settings()
    token = _get_valid_oauth_access_token(cfg)
    if not token:
        raise ValueError("Tek tık 2 yönlü eşitleme için önce 'MyAnimeList ile Bağlan' üzerinden hesabını bağla.")

    sync_started_at = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            meta_row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'mal_sync'").fetchone()
            meta = json.loads(meta_row["value_json"]) if meta_row else {}
            last_sync = str(meta.get("last_sync") or "").strip()

            allowed_cats: list[str] = []
            if include_anime:
                allowed_cats.append("anime")
            if include_manga:
                allowed_cats.append("manga")
            placeholders = ", ".join("?" for _ in allowed_cats)

            # İlk eşitleme değilse, son eşitlemeden beri yerelde değiştirilmiş MAL kayıtlarını bul
            modified_rows: list[sqlite3.Row] = []
            if last_sync:
                modified_rows = conn.execute(
                    f"""
                    SELECT * FROM entries
                    WHERE category IN ({placeholders})
                      AND external_id LIKE 'mal:%'
                      AND updated_at > ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (*allowed_cats, last_sync, max(1, min(200, int(push_limit or 50)))),
                ).fetchall()
        finally:
            conn.close()

    pushed = 0
    push_failed = 0
    push_errors: list[str] = []
    for row in modified_rows:
        ent = db.row_to_dict(row)
        try:
            r = push_entry_to_mal(ent, access_token=token)
            if r.get("pushed"):
                pushed += 1
        except Exception as exc:
            push_failed += 1
            push_errors.append(f"{ent['title']}: {exc}")
        if len(modified_rows) > 1:
            time.sleep(0.2)

    pull_res = sync_mal_smart_pull(
        username="",
        include_anime=include_anime,
        include_manga=include_manga,
        mode=mode,
        protect_newer_than=sync_started_at,
        protect_unlinked_newer_than=last_sync,
    )

    # Çekim sırasında başlık eşleşmesiyle yeni MAL ID kazanan taze yerel kayıtları MAL'a gönder
    newly_linked_ids = [int(i) for i in (pull_res.get("newly_linked_ids") or []) if isinstance(i, int)]
    if newly_linked_ids:
        with db.DB_LOCK:
            conn = db.get_db()
            try:
                id_ph = ", ".join("?" for _ in newly_linked_ids)
                fresh_rows = conn.execute(f"SELECT * FROM entries WHERE id IN ({id_ph})", newly_linked_ids).fetchall()
            finally:
                conn.close()
        for frow in fresh_rows:
            ent = db.row_to_dict(frow)
            try:
                r = push_entry_to_mal(ent, access_token=token)
                if r.get("pushed"):
                    pushed += 1
            except Exception as exc:
                push_failed += 1
                push_errors.append(f"{ent['title']}: {exc}")
        if pushed > 0:
            save_mal_sync_meta(username=str(pull_res.get("username") or ""), source="api_v2_oauth")

    app_logger.info(
        "mal_sync",
        f"2 yönlü eşitleme tamamlandı: +{pull_res.get('added', 0)} yeni, ~{pull_res.get('updated', 0)} güncel, ⬆️{pushed} gönderildi (hata={push_failed}).",
    )
    return {
        **pull_res,
        "pushed": pushed,
        "push_failed": push_failed,
        "push_errors": push_errors[:5],
        "bidirectional": True,
    }


def sync_external_items(
    items: list[dict[str, Any]],
    mode: str = "smart",
    *,
    protect_newer_than: str = "",
    protect_unlinked_newer_than: str = "",
) -> dict[str, Any]:
    ts = db.now_iso()
    added = updated = skipped = 0
    newly_linked_protected_ids: list[int] = []

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            existing_rows = conn.execute(
                """
                SELECT id, title, category, status, start_date, end_date,
                       progress_current, progress_total, rating, platform_meta,
                       notes, cover_url, external_id, release_date, synopsis, updated_at
                FROM entries
                """
            ).fetchall()

            by_ext_id: dict[str, sqlite3.Row] = {}
            by_cat_title: dict[tuple[str, str], sqlite3.Row] = {}
            for r in existing_rows:
                ext = (r["external_id"] or "").strip()
                if ext:
                    by_ext_id[ext] = r
                tkey = db.norm_title_key(r["title"])
                if tkey:
                    by_cat_title[(r["category"], tkey)] = r

            for raw_item in items:
                try:
                    clean = db.sanitize_entry_payload(raw_item, partial=False)
                except ValueError:
                    skipped += 1
                    continue
                ext_id = clean.get("external_id", "")
                tkey = db.norm_title_key(clean["title"])
                match = by_ext_id.get(ext_id) if ext_id else None
                if match is None and tkey:
                    match = by_cat_title.get((clean["category"], tkey))

                if match is None:
                    cur = conn.execute(
                        """
                        INSERT INTO entries (
                            title, category, status, start_date, end_date,
                            progress_current, progress_total, progress_unit,
                            rating, platform_meta, notes, cover_url, favorite,
                            external_id, source_url, tags, priority, synopsis, release_date,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                            clean.get("source_url", ""),
                            clean.get("tags", ""),
                            clean.get("priority", "medium"),
                            clean.get("synopsis", ""),
                            clean.get("release_date", ""),
                            ts,
                            ts,
                        ),
                    )
                    new_row = conn.execute(
                        """
                        SELECT id, title, category, status, start_date, end_date,
                               progress_current, progress_total, rating, platform_meta,
                               notes, cover_url, external_id, release_date, synopsis, updated_at
                        FROM entries WHERE id = ?
                        """,
                        (cur.lastrowid,),
                    ).fetchone()
                    if ext_id:
                        by_ext_id[ext_id] = new_row
                    if tkey:
                        by_cat_title[(clean["category"], tkey)] = new_row
                    added += 1
                else:
                    if mode == "add_only":
                        skipped += 1
                        continue

                    old_status = str(match["status"] or "planned")
                    old_start = str(match["start_date"] or "")
                    old_end = str(match["end_date"] or "")
                    old_prog_cur = float(match["progress_current"] or 0.0)
                    old_prog_tot = float(match["progress_total"] or 0.0)
                    old_rating = float(match["rating"] or 0.0)
                    old_meta = str(match["platform_meta"] or "")
                    old_notes = str(match["notes"] or "")
                    old_cover = str(match["cover_url"] or "")
                    old_ext = str(match["external_id"] or "").strip()
                    old_rel = str(match["release_date"] or "")
                    old_syn = str(match["synopsis"] or "")
                    old_upd = str(match["updated_at"] or "")

                    # Eşitleme esnasında veya son eşitlemeden sonra yerelde yeni eklenmiş/düzenlenmiş kaydı koru
                    is_protected_local = bool(
                        (protect_newer_than and old_upd > protect_newer_than)
                        or (protect_unlinked_newer_than and not old_ext and old_upd > protect_unlinked_newer_than)
                    )

                    if is_protected_local:
                        new_status = old_status
                        new_start = old_start
                        new_end = old_end
                        new_prog_cur = old_prog_cur
                        new_rating = old_rating
                    else:
                        new_status = clean["status"]
                        new_start = clean["start_date"] or old_start
                        new_end = clean["end_date"] or old_end
                        new_prog_cur = float(clean["progress_current"] or 0.0)
                        new_rating = float(clean["rating"]) if float(clean["rating"] or 0.0) > 0 else old_rating

                    new_prog_tot = float(clean["progress_total"]) if float(clean["progress_total"] or 0.0) > 0 else old_prog_tot
                    new_meta = old_meta or clean["platform_meta"]
                    new_notes = old_notes or clean["notes"]
                    new_cover = old_cover or clean["cover_url"]
                    new_ext = ext_id or old_ext
                    new_rel = old_rel or clean.get("release_date", "")
                    new_syn = old_syn or clean.get("synopsis", "")

                    core_changed = (
                        new_status != old_status
                        or new_start != old_start
                        or new_end != old_end
                        or abs(new_prog_cur - old_prog_cur) > 1e-6
                        or abs(new_rating - old_rating) > 1e-6
                    )
                    meta_changed = (
                        abs(new_prog_tot - old_prog_tot) > 1e-6
                        or new_meta != old_meta
                        or new_notes != old_notes
                        or new_cover != old_cover
                        or new_ext != old_ext
                        or new_rel != old_rel
                        or new_syn != old_syn
                    )

                    # Hiçbir alan değişmediyse satıra ve updated_at zamanına DOKUNMA (yeni eklenen kayıtlar en alta gömülmesin!)
                    if not core_changed and not meta_changed:
                        skipped += 1
                        continue

                    next_updated_at = ts if core_changed else old_upd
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
                            release_date = ?,
                            synopsis = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            new_status,
                            new_start,
                            new_end,
                            new_prog_cur,
                            new_prog_tot,
                            new_rating,
                            new_meta,
                            new_notes,
                            new_cover,
                            new_ext,
                            new_rel,
                            new_syn,
                            next_updated_at,
                            match["id"],
                        ),
                    )
                    if is_protected_local and not old_ext and new_ext:
                        newly_linked_protected_ids.append(int(match["id"]))
                    updated += 1

            conn.commit()
        finally:
            conn.close()

    return {
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "total": len(items),
        "newly_linked_ids": newly_linked_protected_ids,
    }


def save_mal_sync_meta(username: str = "", source: str = "") -> None:
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'mal_sync'").fetchone()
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


def get_mal_status(server_port: int | None = None) -> dict[str, Any]:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'mal_sync'").fetchone()
            meta = json.loads(row["value_json"]) if row else {}
            api_cfg = load_mal_api_settings(conn)
            linked = conn.execute("SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%'").fetchone()[0]
            missing_covers = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')"
            ).fetchone()[0]
        finally:
            conn.close()
    masked = mask_mal_api_settings_for_ui(api_cfg, server_port=server_port)
    return {
        "username": meta.get("username") or masked["oauth_username"],
        "last_sync": meta.get("last_sync", ""),
        "last_source": meta.get("last_source", ""),
        "linked_count": int(linked),
        "missing_covers": int(missing_covers),
        "api": masked,
    }


def fill_mal_covers(limit: int = 12) -> dict[str, Any]:
    lim = max(1, min(25, limit))
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            rows = conn.execute(
                """
                SELECT id, external_id FROM entries
                WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')
                ORDER BY id ASC LIMIT ?
                """,
                (lim,),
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
            raw, _ = media_utils.fetch_url_bytes(f"https://api.jikan.moe/v4/{mtype}/{mal_id}", timeout=6.0)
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
                    cached = media_utils.cache_remote_cover_detailed(cover, prefer_vertical=True)
                    cover = cached.get("cover_url") or cover
                except Exception:
                    pass
                with db.DB_LOCK:
                    conn = db.get_db()
                    try:
                        conn.execute(
                            "UPDATE entries SET cover_url = ?, updated_at = ? WHERE id = ?",
                            (cover, db.now_iso(), row["id"]),
                        )
                        conn.commit()
                    finally:
                        conn.close()
                filled += 1
        except Exception:
            pass
        time.sleep(0.38)

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            remaining = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')"
            ).fetchone()[0]
        finally:
            conn.close()

    return {"ok": True, "filled": filled, "remaining": int(remaining)}


# -------------------- Phase 4: Official MAL Import XML Export (OAuth-Free 2-Way Fallback) --------------------

def _xml_cdata(text: str) -> str:
    safe = str(text or "").replace("]]>", "]]]]><![CDATA[>")
    return f"<![CDATA[{safe}]]>"


def _mal_xml_status(local_status: str, media_type: str) -> str:
    st = str(local_status or "planned").strip().lower()
    if media_type == "manga":
        return {
            "in_progress": "Reading",
            "completed": "Completed",
            "on_hold": "On-Hold",
            "dropped": "Dropped",
            "planned": "Plan to Read",
        }.get(st, "Plan to Read")
    return {
        "in_progress": "Watching",
        "completed": "Completed",
        "on_hold": "On-Hold",
        "dropped": "Dropped",
        "planned": "Plan to Watch",
    }.get(st, "Plan to Watch")


def build_mal_export_xml(media_type: str = "anime") -> dict[str, Any]:
    """
    Uygulamadaki MAL bağlı Anime veya Manga kayıtlarını doğrudan https://myanimelist.net/import.php
    sayfasına yüklenebilen resmi MyAnimeList XML formatında dışa aktarır (OAuth2 gerektirmez!).
    """
    mtype = str(media_type or "anime").strip().lower()
    if mtype not in ("anime", "manga"):
        raise ValueError("MAL XML dışa aktarma sadece 'anime' veya 'manga' için desteklenir.")

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            rows = conn.execute(
                "SELECT * FROM entries WHERE category = ? ORDER BY title COLLATE NOCASE ASC",
                (mtype,),
            ).fetchall()
            meta_row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'mal_sync'").fetchone()
            api_cfg = load_mal_api_settings(conn)
        finally:
            conn.close()

    meta = json.loads(meta_row["value_json"]) if meta_row else {}
    username = str(meta.get("username") or api_cfg.get("oauth_username") or "MedyaGunlugu").strip()

    prefix = f"mal:{mtype}:"
    linked_entries: list[tuple[str, dict[str, Any]]] = []
    skipped_unlinked = 0
    for r in rows:
        d = db.row_to_dict(r)
        ext = str(d.get("external_id") or "").strip()
        if ext.startswith(prefix):
            mal_id = ext.removeprefix(prefix).strip()
            if mal_id.isdigit():
                linked_entries.append((mal_id, d))
                continue
        skipped_unlinked += 1

    if not linked_entries:
        raise ValueError(
            f"MAL kimliğine bağlı (mal:{mtype}:ID) {mtype} kaydı bulunamadı. "
            "Önce MAL listenizi bir kez içe aktarın (API, kullanıcı adı veya .xml.gz ile)."
        )

    export_type = "1" if mtype == "anime" else "2"
    counts = {"in_progress": 0, "completed": 0, "on_hold": 0, "dropped": 0, "planned": 0}
    for _, ent in linked_entries:
        st_k = ent.get("status") or "planned"
        if st_k in counts:
            counts[st_k] += 1

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8" ?>',
        "<!-- Generated by Medya Gunlugu — Ready for https://myanimelist.net/import.php -->",
        "<myanimelist>",
        "  <myinfo>",
        "    <user_id>0</user_id>",
        f"    <user_name>{html.escape(username)}</user_name>",
        f"    <user_export_type>{export_type}</user_export_type>",
    ]
    if mtype == "anime":
        lines.extend([
            f"    <user_total_anime>{len(linked_entries)}</user_total_anime>",
            f"    <user_total_watching>{counts['in_progress']}</user_total_watching>",
            f"    <user_total_completed>{counts['completed']}</user_total_completed>",
            f"    <user_total_onhold>{counts['on_hold']}</user_total_onhold>",
            f"    <user_total_dropped>{counts['dropped']}</user_total_dropped>",
            f"    <user_total_plantowatch>{counts['planned']}</user_total_plantowatch>",
        ])
    else:
        lines.extend([
            f"    <user_total_manga>{len(linked_entries)}</user_total_manga>",
            f"    <user_total_reading>{counts['in_progress']}</user_total_reading>",
            f"    <user_total_completed>{counts['completed']}</user_total_completed>",
            f"    <user_total_onhold>{counts['on_hold']}</user_total_onhold>",
            f"    <user_total_dropped>{counts['dropped']}</user_total_dropped>",
            f"    <user_total_plantoread>{counts['planned']}</user_total_plantoread>",
        ])
    lines.append("  </myinfo>")

    for mal_id, ent in linked_entries:
        score = max(0, min(10, int(round(float(ent.get("rating") or 0)))))
        prog = max(0, int(round(float(ent.get("progress_current") or 0))))
        total = max(0, int(round(float(ent.get("progress_total") or 0))))
        sd = db.parse_flexible_date(ent.get("start_date")) or "0000-00-00"
        ed = db.parse_flexible_date(ent.get("end_date")) or "0000-00-00"
        status_str = _mal_xml_status(ent.get("status") or "planned", mtype)
        notes = str(ent.get("notes") or "").strip()[:500]

        if mtype == "anime":
            lines.extend([
                "  <anime>",
                f"    <series_animedb_id>{mal_id}</series_animedb_id>",
                f"    <series_title>{_xml_cdata(ent.get('title') or '')}</series_title>",
                f"    <series_episodes>{total}</series_episodes>",
                f"    <my_watched_episodes>{prog}</my_watched_episodes>",
                f"    <my_start_date>{sd}</my_start_date>",
                f"    <my_finish_date>{ed}</my_finish_date>",
                f"    <my_score>{score}</my_score>",
                f"    <my_status>{status_str}</my_status>",
                f"    <my_comments>{_xml_cdata(notes)}</my_comments>",
                "    <update_on_import>1</update_on_import>",
                "  </anime>",
            ])
        else:
            lines.extend([
                "  <manga>",
                f"    <manga_mangadb_id>{mal_id}</manga_mangadb_id>",
                f"    <manga_title>{_xml_cdata(ent.get('title') or '')}</manga_title>",
                f"    <manga_chapters>{total}</manga_chapters>",
                f"    <my_read_chapters>{prog}</my_read_chapters>",
                f"    <my_start_date>{sd}</my_start_date>",
                f"    <my_finish_date>{ed}</my_finish_date>",
                f"    <my_score>{score}</my_score>",
                f"    <my_status>{status_str}</my_status>",
                f"    <my_comments>{_xml_cdata(notes)}</my_comments>",
                "    <update_on_import>1</update_on_import>",
                "  </manga>",
            ])

    lines.append("</myanimelist>")
    xml_text = "\n".join(lines) + "\n"
    safe_user = re.sub(r"[^A-Za-z0-9_-]", "_", username) or "list"
    return {
        "ok": True,
        "media_type": mtype,
        "exported_count": len(linked_entries),
        "skipped_unlinked": skipped_unlinked,
        "filename": f"mal_{mtype}_{safe_user}.xml",
        "xml": xml_text,
    }
