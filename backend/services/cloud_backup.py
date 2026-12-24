# -*- coding: utf-8 -*-
"""
Opsiyonel Bulut & Harici Sunucu Yedekleme Servisi (Varsayılan KAPALI).
Desteklenen hedefler (sıfır dış paket, saf Python stdlib):
  1. local_folder : Google Drive Desktop / OneDrive / Dropbox / Syncthing / NAS klasörü
  2. gdrive       : Google Drive API v3 (OAuth2 PKCE, dar drive.file izni)
  3. webdav       : Nextcloud / ownCloud / Synology NAS / Koofr / pCloud (HTTP PUT/GET)
  4. github_gist  : GitHub Gizli Gist (ücretsiz, sürüm geçmişli bulut yedeği)
  5. custom_http  : Kullanıcının kendi HTTP PUT/POST sunucusu (+ opsiyonel GET geri yükleme)
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import config, db, logger as app_logger
from . import backup

VALID_CLOUD_PROVIDERS = ("local_folder", "gdrive", "webdav", "github_gist", "custom_http")
VALID_SCHEDULES = ("manual", "daily", "on_start")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_DRIVE_API = "https://www.googleapis.com/drive/v3"
GOOGLE_DRIVE_UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
GOOGLE_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
GITHUB_API_BASE = "https://api.github.com"

DEFAULT_CLOUD_BACKUP_SETTINGS: dict[str, Any] = {
    "enabled": False,          # VARSAYILAN KESİNLİKLE KAPALI
    "risk_accepted": False,    # Kullanıcı açıkça onaylamadan açılmaz
    "provider": "local_folder",
    "schedule": "manual",
    "keep_last": 5,
    "last_backup_at": "",
    "last_backup_status": "",
    "last_backup_target": "",
    # local_folder
    "folder_path": "",
    # gdrive
    "gdrive_client_id": "",
    "gdrive_client_secret": "",
    "gdrive_access_token": "",
    "gdrive_refresh_token": "",
    "gdrive_token_expires_at": 0,
    "gdrive_account_email": "",
    "gdrive_folder_id": "",
    # webdav
    "webdav_url": "",
    "webdav_username": "",
    "webdav_password": "",
    # github_gist
    "gist_token": "",
    "gist_id": "",
    # custom_http
    "custom_url": "",
    "custom_method": "PUT",
    "custom_auth_header": "",
    "custom_restore_url": "",
}

SECRET_CLOUD_FIELDS = (
    "gdrive_client_id",
    "gdrive_client_secret",
    "gdrive_access_token",
    "gdrive_refresh_token",
    "webdav_password",
    "gist_token",
    "custom_auth_header",
)

_GDRIVE_OAUTH_LOCK = threading.Lock()
_GDRIVE_OAUTH_PENDING: dict[str, dict[str, Any]] = {}


# -------------------- Settings Load / Save / Mask --------------------

def sanitize_cloud_backup_settings(raw: Any, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(DEFAULT_CLOUD_BACKUP_SETTINGS)
    if isinstance(existing, dict):
        base.update(existing)
    if not isinstance(raw, dict):
        return base

    if "risk_accepted" in raw:
        base["risk_accepted"] = bool(raw.get("risk_accepted"))
    if "enabled" in raw:
        want_enable = bool(raw.get("enabled"))
        if want_enable and not base["risk_accepted"]:
            raise ValueError(
                "Bulut / harici sunucu yedeklemeyi açmak için önce güvenlik ve gizlilik bilgilendirmesini onaylamalısın."
            )
        base["enabled"] = want_enable

    if "provider" in raw:
        p = str(raw.get("provider") or "local_folder").strip().lower()
        base["provider"] = p if p in VALID_CLOUD_PROVIDERS else "local_folder"

    if "schedule" in raw:
        sc = str(raw.get("schedule") or "manual").strip().lower()
        base["schedule"] = sc if sc in VALID_SCHEDULES else "manual"

    if "keep_last" in raw:
        try:
            base["keep_last"] = max(1, min(30, int(raw.get("keep_last") or 5)))
        except (TypeError, ValueError):
            base["keep_last"] = 5

    plain_fields = {
        "folder_path": 500,
        "gdrive_account_email": 120,
        "gdrive_folder_id": 120,
        "webdav_url": 600,
        "webdav_username": 120,
        "gist_id": 120,
        "custom_url": 600,
        "custom_restore_url": 600,
        "last_backup_at": 40,
        "last_backup_status": 240,
        "last_backup_target": 240,
    }
    for k, max_len in plain_fields.items():
        if k in raw:
            base[k] = str(raw.get(k) or "").strip()[:max_len]

    if "custom_method" in raw:
        m = str(raw.get("custom_method") or "PUT").strip().upper()
        base["custom_method"] = m if m in ("PUT", "POST") else "PUT"

    if "gdrive_token_expires_at" in raw:
        try:
            base["gdrive_token_expires_at"] = max(0, int(raw.get("gdrive_token_expires_at") or 0))
        except (TypeError, ValueError):
            pass

    for sk in SECRET_CLOUD_FIELDS:
        if sk in raw:
            val = str(raw.get(sk) or "").strip()[:2500]
            if not val.startswith("••••"):
                base[sk] = val

    if raw.get("clear_secrets"):
        for sk in SECRET_CLOUD_FIELDS:
            base[sk] = ""
        base["gdrive_token_expires_at"] = 0
        base["gdrive_account_email"] = ""
        base["enabled"] = False

    return base


def load_cloud_backup_settings() -> dict[str, Any]:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute(
                "SELECT value_json FROM settings WHERE setting_key = 'cloud_backup_settings'"
            ).fetchone()
        finally:
            conn.close()
    if not row:
        return dict(DEFAULT_CLOUD_BACKUP_SETTINGS)
    try:
        return sanitize_cloud_backup_settings(json.loads(row["value_json"]))
    except Exception:
        return dict(DEFAULT_CLOUD_BACKUP_SETTINGS)


def save_cloud_backup_settings(patch: dict[str, Any]) -> dict[str, Any]:
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute(
                "SELECT value_json FROM settings WHERE setting_key = 'cloud_backup_settings'"
            ).fetchone()
            prev = sanitize_cloud_backup_settings(json.loads(row["value_json"])) if row else dict(DEFAULT_CLOUD_BACKUP_SETTINGS)
            merged = sanitize_cloud_backup_settings(patch, existing=prev)
            conn.execute(
                """
                INSERT INTO settings (setting_key, value_json, updated_at)
                VALUES ('cloud_backup_settings', ?, ?)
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


def mask_cloud_settings_for_ui(cfg: dict[str, Any], server_port: int | None = None) -> dict[str, Any]:
    port = int(server_port or config.DEFAULT_PORT)
    gdrive_cb = f"http://{config.DEFAULT_HOST}:{port}/api/backup/cloud/gdrive/callback"
    return {
        "enabled": bool(cfg.get("enabled")),
        "risk_accepted": bool(cfg.get("risk_accepted")),
        "provider": str(cfg.get("provider") or "local_folder"),
        "schedule": str(cfg.get("schedule") or "manual"),
        "keep_last": int(cfg.get("keep_last") or 5),
        "last_backup_at": str(cfg.get("last_backup_at") or ""),
        "last_backup_status": str(cfg.get("last_backup_status") or ""),
        "last_backup_target": str(cfg.get("last_backup_target") or ""),
        "folder_path": str(cfg.get("folder_path") or ""),
        "has_gdrive_client_id": bool(cfg.get("gdrive_client_id")),
        "has_gdrive_client_secret": bool(cfg.get("gdrive_client_secret")),
        "gdrive_connected": bool(cfg.get("gdrive_access_token")),
        "gdrive_account_email": str(cfg.get("gdrive_account_email") or ""),
        "gdrive_redirect_uri": gdrive_cb,
        "webdav_url": str(cfg.get("webdav_url") or ""),
        "webdav_username": str(cfg.get("webdav_username") or ""),
        "has_webdav_password": bool(cfg.get("webdav_password")),
        "gist_id": str(cfg.get("gist_id") or ""),
        "has_gist_token": bool(cfg.get("gist_token")),
        "custom_url": str(cfg.get("custom_url") or ""),
        "custom_method": str(cfg.get("custom_method") or "PUT"),
        "custom_restore_url": str(cfg.get("custom_restore_url") or ""),
        "has_custom_auth": bool(cfg.get("custom_auth_header")),
    }


def _validate_http_url(url: str, label: str = "Sunucu URL") -> str:
    u = str(url or "").strip()
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{label} geçerli bir http:// veya https:// adresi olmalıdır.")
    return u


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: float = 15.0,
) -> tuple[int, bytes, dict[str, str]]:
    req_hdrs = {"User-Agent": f"MedyaGunlugu/{config.APP_VERSION}"}
    if headers:
        req_hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status), resp.read(25 * 1024 * 1024), dict(resp.headers.items())


def _extract_http_err(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read(1024).decode("utf-8", errors="replace").strip()
    except Exception:
        raw = ""
    return f"HTTP {exc.code}{(': ' + raw[:180]) if raw else ''}"


def _build_backup_json_bytes() -> tuple[str, bytes, int]:
    payload = backup.export_full_backup()
    ts_slug = datetime.now().strftime("%Y%m%d-%H%M%S")
    fname = f"medya-gunlugu-yedek-{ts_slug}.json"
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return fname, raw, len(payload.get("entries") or [])


# -------------------- Provider 1: Synced Local / Cloud Folder --------------------

def _local_folder_test(cfg: dict[str, Any]) -> dict[str, Any]:
    fp = str(cfg.get("folder_path") or "").strip()
    if not fp:
        raise ValueError("Önce yedeklenecek klasör yolunu gir (örn. Google Drive veya OneDrive klasörün).")
    target = Path(fp).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    probe = target / ".medya_gunlugu_write_test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink(missing_ok=True)
    return {"ok": True, "message": f"✅ Klasör erişilebilir ve yazılabilir: {target}"}


def _local_folder_upload(cfg: dict[str, Any], fname: str, raw: bytes) -> dict[str, Any]:
    fp = str(cfg.get("folder_path") or "").strip()
    if not fp:
        raise ValueError("Yedekleme klasör yolu boş.")
    target = Path(fp).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    dated_file = target / fname
    latest_file = target / "medya-gunlugu-latest.json"
    dated_file.write_bytes(raw)
    latest_file.write_bytes(raw)

    # Rotation: keep latest N timestamped backups
    keep = max(1, min(30, int(cfg.get("keep_last") or 5)))
    dated_list = sorted(target.glob("medya-gunlugu-yedek-*.json"), key=lambda p: p.name, reverse=True)
    for old_f in dated_list[keep:]:
        try:
            old_f.unlink(missing_ok=True)
        except Exception:
            pass
    return {"target": str(dated_file), "size_bytes": len(raw)}


def _local_folder_download(cfg: dict[str, Any]) -> tuple[str, bytes]:
    fp = str(cfg.get("folder_path") or "").strip()
    if not fp:
        raise ValueError("Yedekleme klasör yolu boş.")
    target = Path(fp).expanduser()
    if not target.is_dir():
        raise ValueError(f"Klasör bulunamadı: {target}")
    latest = target / "medya-gunlugu-latest.json"
    if latest.is_file():
        return latest.name, latest.read_bytes()
    dated = sorted(target.glob("medya-gunlugu-yedek-*.json"), key=lambda p: p.name, reverse=True)
    if not dated:
        raise ValueError("Bu klasörde geri yüklenecek Medya Günlüğü yedeği bulunamadı.")
    return dated[0].name, dated[0].read_bytes()


# -------------------- Provider 2: Google Drive API v3 (OAuth2 PKCE) --------------------

def start_gdrive_oauth(server_port: int | None = None) -> dict[str, Any]:
    cfg = load_cloud_backup_settings()
    cid = str(cfg.get("gdrive_client_id") or "").strip()
    if not cid:
        raise ValueError("Google Drive bağlantısı için önce Google Cloud Console'dan aldığın OAuth Client ID'yi girip kaydet.")
    port = int(server_port or config.DEFAULT_PORT)
    cb_uri = f"http://{config.DEFAULT_HOST}:{port}/api/backup/cloud/gdrive/callback"
    state = secrets.token_hex(16)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")

    with _GDRIVE_OAUTH_LOCK:
        _GDRIVE_OAUTH_PENDING[state] = {"verifier": verifier, "redirect_uri": cb_uri, "created": time.time()}
        if len(_GDRIVE_OAUTH_PENDING) > 10:
            oldest = min(_GDRIVE_OAUTH_PENDING.items(), key=lambda kv: kv[1]["created"])[0]
            _GDRIVE_OAUTH_PENDING.pop(oldest, None)

    qs = urllib.parse.urlencode(
        {
            "client_id": cid,
            "redirect_uri": cb_uri,
            "response_type": "code",
            "scope": GOOGLE_DRIVE_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
    )
    return {"auth_url": f"{GOOGLE_AUTH_URL}?{qs}", "state": state, "redirect_uri": cb_uri}


def complete_gdrive_oauth_callback(code: str, state: str) -> dict[str, Any]:
    if not code or not state:
        raise ValueError("Google Drive yetkilendirme kodu veya state eksik.")
    with _GDRIVE_OAUTH_LOCK:
        pending = _GDRIVE_OAUTH_PENDING.pop(state, None)
    if not pending:
        raise ValueError("Google Drive OAuth oturumu geçersiz veya zaman aşımına uğradı.")

    cfg = load_cloud_backup_settings()
    cid = str(cfg.get("gdrive_client_id") or "").strip()
    csec = str(cfg.get("gdrive_client_secret") or "").strip()
    form = {
        "client_id": cid,
        "code": code,
        "code_verifier": pending["verifier"],
        "grant_type": "authorization_code",
        "redirect_uri": pending["redirect_uri"],
    }
    if csec:
        form["client_secret"] = csec

    try:
        _, raw, _ = _http_request(
            GOOGLE_TOKEN_URL,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=urllib.parse.urlencode(form).encode("utf-8"),
        )
        tok = json.loads(raw.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Google token alınamadı ({_extract_http_err(exc)})") from exc

    access_token = str(tok.get("access_token") or "").strip()
    refresh_token = str(tok.get("refresh_token") or cfg.get("gdrive_refresh_token") or "").strip()
    expires_in = int(tok.get("expires_in") or 3600)
    if not access_token:
        raise ValueError("Google geçerli bir access_token döndürmedi.")

    email = ""
    try:
        _, about_raw, _ = _http_request(
            f"{GOOGLE_DRIVE_API}/about?fields=user(emailAddress,displayName)",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        u = (json.loads(about_raw.decode("utf-8", errors="replace")).get("user") or {})
        email = str(u.get("emailAddress") or u.get("displayName") or "").strip()
    except Exception:
        pass

    save_cloud_backup_settings(
        {
            "gdrive_access_token": access_token,
            "gdrive_refresh_token": refresh_token,
            "gdrive_token_expires_at": int(time.time()) + expires_in - 60,
            "gdrive_account_email": email,
        }
    )
    app_logger.info("cloud_backup", f"Google Drive OAuth2 bağlandı ({email or 'hesap'}).")
    return {"ok": True, "email": email}


def disconnect_gdrive_oauth() -> None:
    save_cloud_backup_settings(
        {
            "gdrive_access_token": "",
            "gdrive_refresh_token": "",
            "gdrive_token_expires_at": 0,
            "gdrive_account_email": "",
            "gdrive_folder_id": "",
        }
    )


def _get_valid_gdrive_token(cfg: dict[str, Any]) -> str:
    tok = str(cfg.get("gdrive_access_token") or "").strip()
    if not tok:
        raise ValueError("Önce 'Google Drive ile Bağlan' üzerinden hesabını yetkilendirmelisin.")
    exp = int(cfg.get("gdrive_token_expires_at") or 0)
    if exp > 0 and time.time() >= exp:
        ref = str(cfg.get("gdrive_refresh_token") or "").strip()
        cid = str(cfg.get("gdrive_client_id") or "").strip()
        csec = str(cfg.get("gdrive_client_secret") or "").strip()
        if ref and cid:
            form = {"client_id": cid, "grant_type": "refresh_token", "refresh_token": ref}
            if csec:
                form["client_secret"] = csec
            try:
                _, raw, _ = _http_request(
                    GOOGLE_TOKEN_URL,
                    method="POST",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    data=urllib.parse.urlencode(form).encode("utf-8"),
                )
                j = json.loads(raw.decode("utf-8", errors="replace"))
                new_at = str(j.get("access_token") or "").strip()
                if new_at:
                    save_cloud_backup_settings(
                        {
                            "gdrive_access_token": new_at,
                            "gdrive_token_expires_at": int(time.time()) + int(j.get("expires_in") or 3600) - 60,
                        }
                    )
                    return new_at
            except Exception as exc:
                app_logger.warning("cloud_backup", f"Google Drive token yenileme başarısız: {exc}")
    return tok


def _gdrive_ensure_folder(token: str, cfg: dict[str, Any]) -> str:
    hdrs = {"Authorization": f"Bearer {token}"}
    folder_id = str(cfg.get("gdrive_folder_id") or "").strip()
    if folder_id:
        try:
            _, raw, _ = _http_request(f"{GOOGLE_DRIVE_API}/files/{urllib.parse.quote(folder_id)}?fields=id,trashed", headers=hdrs)
            info = json.loads(raw.decode("utf-8", errors="replace"))
            if info.get("id") and not info.get("trashed"):
                return folder_id
        except Exception:
            pass

    q = "mimeType='application/vnd.google-apps.folder' and name='Medya Gunlugu Yedekleri' and trashed=false"
    _, raw_list, _ = _http_request(
        f"{GOOGLE_DRIVE_API}/files?{urllib.parse.urlencode({'q': q, 'fields': 'files(id,name)', 'pageSize': '5'})}",
        headers=hdrs,
    )
    files = json.loads(raw_list.decode("utf-8", errors="replace")).get("files") or []
    if files:
        fid = str(files[0]["id"])
    else:
        meta = json.dumps({"name": "Medya Gunlugu Yedekleri", "mimeType": "application/vnd.google-apps.folder"}).encode("utf-8")
        _, raw_mk, _ = _http_request(
            f"{GOOGLE_DRIVE_API}/files",
            method="POST",
            headers={**hdrs, "Content-Type": "application/json; charset=utf-8"},
            data=meta,
        )
        fid = str(json.loads(raw_mk.decode("utf-8", errors="replace"))["id"])
    save_cloud_backup_settings({"gdrive_folder_id": fid})
    return fid


def _gdrive_test(cfg: dict[str, Any]) -> dict[str, Any]:
    token = _get_valid_gdrive_token(cfg)
    try:
        _, raw, _ = _http_request(
            f"{GOOGLE_DRIVE_API}/about?fields=user(emailAddress,displayName)",
            headers={"Authorization": f"Bearer {token}"},
        )
        u = (json.loads(raw.decode("utf-8", errors="replace")).get("user") or {})
        label = u.get("emailAddress") or u.get("displayName") or "Google Drive"
        return {"ok": True, "message": f"✅ Google Drive bağlantısı aktif ({label})."}
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Google Drive testi başarısız ({_extract_http_err(exc)})") from exc


def _gdrive_upload(cfg: dict[str, Any], fname: str, raw: bytes) -> dict[str, Any]:
    token = _get_valid_gdrive_token(cfg)
    folder_id = _gdrive_ensure_folder(token, cfg)
    boundary = f"medya_{secrets.token_hex(12)}"
    meta_json = json.dumps({"name": fname, "parents": [folder_id], "mimeType": "application/json"}).encode("utf-8")
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode("utf-8")
        + meta_json
        + f"\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n".encode("utf-8")
        + raw
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    try:
        _, resp_raw, _ = _http_request(
            f"{GOOGLE_DRIVE_UPLOAD_API}/files?uploadType=multipart&fields=id,name",
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": f"multipart/related; boundary={boundary}",
            },
            data=body,
        )
        created = json.loads(resp_raw.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Google Drive yüklemesi başarısız ({_extract_http_err(exc)})") from exc

    # Rotate older backups in folder
    keep = max(1, min(30, int(cfg.get("keep_last") or 5)))
    try:
        q = f"'{folder_id}' in parents and trashed=false"
        _, lraw, _ = _http_request(
            f"{GOOGLE_DRIVE_API}/files?{urllib.parse.urlencode({'q': q, 'orderBy': 'createdTime desc', 'fields': 'files(id,name)', 'pageSize': '50'})}",
            headers={"Authorization": f"Bearer {token}"},
        )
        old_files = (json.loads(lraw.decode("utf-8", errors="replace")).get("files") or [])[keep:]
        for of in old_files:
            try:
                _http_request(
                    f"{GOOGLE_DRIVE_API}/files/{urllib.parse.quote(str(of['id']))}",
                    method="DELETE",
                    headers={"Authorization": f"Bearer {token}"},
                )
            except Exception:
                pass
    except Exception:
        pass

    return {"target": f"Google Drive / Medya Gunlugu Yedekleri / {created.get('name', fname)}", "size_bytes": len(raw)}


def _gdrive_download(cfg: dict[str, Any]) -> tuple[str, bytes]:
    token = _get_valid_gdrive_token(cfg)
    folder_id = _gdrive_ensure_folder(token, cfg)
    q = f"'{folder_id}' in parents and trashed=false"
    _, lraw, _ = _http_request(
        f"{GOOGLE_DRIVE_API}/files?{urllib.parse.urlencode({'q': q, 'orderBy': 'createdTime desc', 'fields': 'files(id,name)', 'pageSize': '10'})}",
        headers={"Authorization": f"Bearer {token}"},
    )
    files = json.loads(lraw.decode("utf-8", errors="replace")).get("files") or []
    if not files:
        raise ValueError("Google Drive'da geri yüklenecek Medya Günlüğü yedeği bulunamadı.")
    newest = files[0]
    _, content, _ = _http_request(
        f"{GOOGLE_DRIVE_API}/files/{urllib.parse.quote(str(newest['id']))}?alt=media",
        headers={"Authorization": f"Bearer {token}"},
    )
    return str(newest.get("name") or "gdrive-backup.json"), content


# -------------------- Provider 3: WebDAV (Nextcloud / ownCloud / NAS) --------------------

def _webdav_headers(cfg: dict[str, Any]) -> dict[str, str]:
    user = str(cfg.get("webdav_username") or "").strip()
    pw = str(cfg.get("webdav_password") or "")
    hdrs: dict[str, str] = {}
    if user or pw:
        tok = base64.b64encode(f"{user}:{pw}".encode("utf-8")).decode("ascii")
        hdrs["Authorization"] = f"Basic {tok}"
    return hdrs


def _webdav_base(cfg: dict[str, Any]) -> str:
    return _validate_http_url(cfg.get("webdav_url") or "", "WebDAV URL").rstrip("/")


def _webdav_test(cfg: dict[str, Any]) -> dict[str, Any]:
    base_url = _webdav_base(cfg)
    hdrs = _webdav_headers(cfg)
    for method in ("PROPFIND", "OPTIONS", "HEAD"):
        try:
            extra = {"Depth": "0"} if method == "PROPFIND" else {}
            st, _, _ = _http_request(base_url + "/", method=method, headers={**hdrs, **extra}, timeout=10.0)
            if 200 <= st < 400:
                return {"ok": True, "message": f"✅ WebDAV sunucusu doğrulandı (HTTP {st})."}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise ValueError(f"WebDAV kimlik doğrulaması reddedildi ({_extract_http_err(exc)})") from exc
            if method == "HEAD":
                raise ValueError(f"WebDAV sunucusuna erişilemedi ({_extract_http_err(exc)})") from exc
        except Exception as exc:
            raise ValueError(f"WebDAV bağlantı hatası: {exc}") from exc
    return {"ok": True, "message": "✅ WebDAV sunucusu erişilebilir."}


def _webdav_upload(cfg: dict[str, Any], fname: str, raw: bytes) -> dict[str, Any]:
    base_url = _webdav_base(cfg)
    hdrs = {**_webdav_headers(cfg), "Content-Type": "application/json; charset=utf-8"}
    latest_url = f"{base_url}/medya-gunlugu-latest.json"
    try:
        _http_request(latest_url, method="PUT", headers=hdrs, data=raw)
        if int(cfg.get("keep_last") or 5) > 1:
            _http_request(f"{base_url}/{fname}", method="PUT", headers=hdrs, data=raw)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"WebDAV yüklemesi başarısız ({_extract_http_err(exc)})") from exc
    return {"target": latest_url, "size_bytes": len(raw)}


def _webdav_download(cfg: dict[str, Any]) -> tuple[str, bytes]:
    base_url = _webdav_base(cfg)
    latest_url = f"{base_url}/medya-gunlugu-latest.json"
    try:
        _, raw, _ = _http_request(latest_url, method="GET", headers=_webdav_headers(cfg))
        return "medya-gunlugu-latest.json", raw
    except urllib.error.HTTPError as exc:
        raise ValueError(f"WebDAV yedeği indirilemedi ({_extract_http_err(exc)})") from exc


# -------------------- Provider 4: GitHub Secret Gist --------------------

def _gist_headers(cfg: dict[str, Any]) -> dict[str, str]:
    tok = str(cfg.get("gist_token") or "").strip()
    if not tok:
        raise ValueError("GitHub Gist için Personal Access Token (gist yetkili) girmelisin.")
    return {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _gist_test(cfg: dict[str, Any]) -> dict[str, Any]:
    hdrs = _gist_headers(cfg)
    try:
        _, raw, _ = _http_request(f"{GITHUB_API_BASE}/user", headers=hdrs, timeout=10.0)
        login = json.loads(raw.decode("utf-8", errors="replace")).get("login") or "GitHub"
        return {"ok": True, "message": f"✅ GitHub Gist bağlantısı başarılı (@{login})."}
    except urllib.error.HTTPError as exc:
        raise ValueError(f"GitHub token reddedildi ({_extract_http_err(exc)})") from exc


def _gist_upload(cfg: dict[str, Any], fname: str, raw: bytes) -> dict[str, Any]:
    hdrs = {**_gist_headers(cfg), "Content-Type": "application/json; charset=utf-8"}
    gist_id = str(cfg.get("gist_id") or "").strip()
    payload = {
        "description": f"Medya Günlüğü Bulut Yedeği ({db.now_iso()})",
        "files": {"medya-gunlugu-yedek.json": {"content": raw.decode("utf-8")}},
    }
    try:
        if gist_id:
            url = f"{GITHUB_API_BASE}/gists/{urllib.parse.quote(gist_id)}"
            _, rraw, _ = _http_request(url, method="PATCH", headers=hdrs, data=json.dumps(payload).encode("utf-8"))
        else:
            payload["public"] = False
            _, rraw, _ = _http_request(f"{GITHUB_API_BASE}/gists", method="POST", headers=hdrs, data=json.dumps(payload).encode("utf-8"))
        res = json.loads(rraw.decode("utf-8", errors="replace"))
        new_id = str(res.get("id") or gist_id)
        if new_id and new_id != gist_id:
            save_cloud_backup_settings({"gist_id": new_id})
        return {"target": f"GitHub Secret Gist ({new_id})", "gist_id": new_id, "size_bytes": len(raw)}
    except urllib.error.HTTPError as exc:
        raise ValueError(f"GitHub Gist yüklemesi başarısız ({_extract_http_err(exc)})") from exc


def _gist_download(cfg: dict[str, Any]) -> tuple[str, bytes]:
    hdrs = _gist_headers(cfg)
    gist_id = str(cfg.get("gist_id") or "").strip()
    if not gist_id:
        raise ValueError("Geri yüklemek için önce geçerli bir GitHub Gist ID olmalı (ilk yedeklemede otomatik oluşur).")
    try:
        _, raw, _ = _http_request(f"{GITHUB_API_BASE}/gists/{urllib.parse.quote(gist_id)}", headers=hdrs)
        j = json.loads(raw.decode("utf-8", errors="replace"))
        files = j.get("files") or {}
        fobj = files.get("medya-gunlugu-yedek.json") or next(iter(files.values()), None)
        if not fobj:
            raise ValueError("Gist içinde yedek dosyası bulunamadı.")
        if fobj.get("truncated") and fobj.get("raw_url"):
            _, content, _ = _http_request(str(fobj["raw_url"]), headers=hdrs)
            return "medya-gunlugu-yedek.json", content
        return "medya-gunlugu-yedek.json", str(fobj.get("content") or "").encode("utf-8")
    except urllib.error.HTTPError as exc:
        raise ValueError(f"GitHub Gist indirilemedi ({_extract_http_err(exc)})") from exc


# -------------------- Provider 5: Custom HTTP Server --------------------

def _custom_headers(cfg: dict[str, Any]) -> dict[str, str]:
    hdrs: dict[str, str] = {"X-App": "MedyaGunlugu"}
    auth = str(cfg.get("custom_auth_header") or "").strip()
    if auth:
        hdrs["Authorization"] = auth
    return hdrs


def _custom_http_test(cfg: dict[str, Any]) -> dict[str, Any]:
    url = _validate_http_url(cfg.get("custom_url") or "", "Özel Sunucu URL")
    hdrs = _custom_headers(cfg)
    for method in ("HEAD", "OPTIONS", "GET"):
        try:
            st, _, _ = _http_request(url, method=method, headers=hdrs, timeout=10.0)
            if 200 <= st < 400:
                return {"ok": True, "message": f"✅ Özel sunucu erişilebilir (HTTP {st})."}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise ValueError(f"Sunucu yetkilendirme hatası ({_extract_http_err(exc)})") from exc
            if exc.code in (404, 405) and method != "GET":
                continue
            if exc.code == 405:
                return {"ok": True, "message": "✅ Özel sunucu erişilebilir (PUT/POST kabul ediyor)."}
            raise ValueError(f"Özel sunucu hatası ({_extract_http_err(exc)})") from exc
        except Exception as exc:
            raise ValueError(f"Özel sunucuya bağlanılamadı: {exc}") from exc
    return {"ok": True, "message": "✅ Özel sunucu erişilebilir."}


def _custom_http_upload(cfg: dict[str, Any], fname: str, raw: bytes) -> dict[str, Any]:
    url = _validate_http_url(cfg.get("custom_url") or "", "Özel Sunucu URL")
    method = str(cfg.get("custom_method") or "PUT").upper()
    hdrs = {**_custom_headers(cfg), "Content-Type": "application/json; charset=utf-8", "X-Backup-Filename": fname}
    try:
        st, _, _ = _http_request(url, method=method, headers=hdrs, data=raw)
        return {"target": f"{method} {url} (HTTP {st})", "size_bytes": len(raw)}
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Özel sunucuya yüklenemedi ({_extract_http_err(exc)})") from exc


def _custom_http_download(cfg: dict[str, Any]) -> tuple[str, bytes]:
    url = _validate_http_url(cfg.get("custom_restore_url") or cfg.get("custom_url") or "", "Geri Yükleme URL")
    try:
        _, raw, _ = _http_request(url, method="GET", headers=_custom_headers(cfg))
        return "custom-server-backup.json", raw
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Özel sunucudan yedek indirilemedi ({_extract_http_err(exc)})") from exc


# -------------------- Public Orchestration API --------------------

def _require_enabled(cfg: dict[str, Any]) -> None:
    if not cfg.get("enabled") or not cfg.get("risk_accepted"):
        raise ValueError("Bulut / harici sunucu yedekleme şu an kapalı. Önce güvenlik uyarısını onaylayıp etkinleştir.")


def test_cloud_connection() -> dict[str, Any]:
    cfg = load_cloud_backup_settings()
    _require_enabled(cfg)
    provider = cfg["provider"]
    if provider == "local_folder":
        return _local_folder_test(cfg)
    if provider == "gdrive":
        return _gdrive_test(cfg)
    if provider == "webdav":
        return _webdav_test(cfg)
    if provider == "github_gist":
        return _gist_test(cfg)
    if provider == "custom_http":
        return _custom_http_test(cfg)
    raise ValueError(f"Desteklenmeyen bulut sağlayıcı: {provider}")


def run_cloud_backup_upload() -> dict[str, Any]:
    cfg = load_cloud_backup_settings()
    _require_enabled(cfg)
    provider = cfg["provider"]
    fname, raw, entry_count = _build_backup_json_bytes()
    try:
        if provider == "local_folder":
            res = _local_folder_upload(cfg, fname, raw)
        elif provider == "gdrive":
            res = _gdrive_upload(cfg, fname, raw)
        elif provider == "webdav":
            res = _webdav_upload(cfg, fname, raw)
        elif provider == "github_gist":
            res = _gist_upload(cfg, fname, raw)
        elif provider == "custom_http":
            res = _custom_http_upload(cfg, fname, raw)
        else:
            raise ValueError(f"Desteklenmeyen sağlayıcı: {provider}")

        ts = db.now_iso()
        target_str = str(res.get("target") or provider)
        save_cloud_backup_settings(
            {
                "last_backup_at": ts,
                "last_backup_status": f"Başarılı ({entry_count} kayıt, {round(len(raw)/1024, 1)} KB)",
                "last_backup_target": target_str,
            }
        )
        app_logger.info("cloud_backup", f"Bulut yedeği tamamlandı ({provider}): {entry_count} kayıt -> {target_str}")
        return {
            "ok": True,
            "provider": provider,
            "entries_count": entry_count,
            "last_backup_at": ts,
            **res,
        }
    except Exception as exc:
        save_cloud_backup_settings({"last_backup_status": f"Hata: {str(exc)[:180]}"})
        app_logger.error("cloud_backup", f"Bulut yedeği başarısız ({provider}): {exc}")
        raise


def run_cloud_backup_restore(mode: str = "merge") -> dict[str, Any]:
    cfg = load_cloud_backup_settings()
    _require_enabled(cfg)
    clean_mode = "replace" if str(mode).strip().lower() == "replace" else "merge"
    provider = cfg["provider"]
    if provider == "local_folder":
        src_name, raw = _local_folder_download(cfg)
    elif provider == "gdrive":
        src_name, raw = _gdrive_download(cfg)
    elif provider == "webdav":
        src_name, raw = _webdav_download(cfg)
    elif provider == "github_gist":
        src_name, raw = _gist_download(cfg)
    elif provider == "custom_http":
        src_name, raw = _custom_http_download(cfg)
    else:
        raise ValueError(f"Desteklenmeyen sağlayıcı: {provider}")

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"İndirilen yedek geçerli JSON değil ({src_name}).") from exc

    imp = backup.import_full_backup(parsed, mode=clean_mode)
    cnt = int(imp.get("imported_count") or 0)
    app_logger.info("cloud_backup", f"Buluttan geri yüklendi ({provider}, mod={clean_mode}): {cnt} kayıt")
    return {"ok": True, "provider": provider, "source_file": src_name, "mode": clean_mode, "imported": cnt, **imp}


def maybe_run_auto_cloud_backup() -> dict[str, Any]:
    """Uygulama açılışında çağrılır; yalnızca kullanıcı açıkça açtıysa ve zamanı geldiyse yedekler."""
    cfg = load_cloud_backup_settings()
    if not cfg.get("enabled") or not cfg.get("risk_accepted"):
        return {"ok": True, "ran": False, "reason": "disabled"}
    sched = str(cfg.get("schedule") or "manual")
    if sched == "manual":
        return {"ok": True, "ran": False, "reason": "manual_only"}
    if sched == "daily" and cfg.get("last_backup_at"):
        try:
            prev_dt = datetime.strptime(str(cfg["last_backup_at"])[:19], "%Y-%m-%d %H:%M:%S")
            if (datetime.now() - prev_dt).total_seconds() < 86400:
                return {"ok": True, "ran": False, "reason": "not_due_yet"}
        except Exception:
            pass
    res = run_cloud_backup_upload()
    return {**res, "ran": True}


def render_gdrive_callback_html(qs: dict[str, list[str]]) -> tuple[int, bytes]:
    code = (qs.get("code", [""])[0] or "").strip()
    state = (qs.get("state", [""])[0] or "").strip()
    err = (qs.get("error", [""])[0] or "").strip()
    if err:
        safe = html.escape(err)
        page = (
            "<!doctype html><html lang='tr'><meta charset='utf-8'>"
            "<body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:10px;text-align:center'>"
            f"<h2>⚠️ Google Drive bağlantısı iptal edildi ({safe})</h2><p style='color:#94a3b8'>Bu sekmeyi kapatıp Medya Günlüğü'ne dönebilirsin.</p></body></html>"
        )
        return 400, page.encode("utf-8")
    try:
        res = complete_gdrive_oauth_callback(code, state)
        email = html.escape(str(res.get("email") or "Google Drive"))
        page = (
            "<!doctype html><html lang='tr'><meta charset='utf-8'>"
            "<body style='background:#0b1120;color:#e2e8f0;font-family:sans-serif;display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:12px;text-align:center'>"
            "<div style='font-size:48px'>☁️</div>"
            f"<h2 style='margin:0;color:#4ade80'>{email} bağlandı!</h2>"
            "<p style='color:#94a3b8'>Artık Medya Günlüğü üzerinden Google Drive yedekleme &amp; geri yükleme yapabilirsin. Bu sekmeyi kapatabilirsin.</p>"
            "<script>setTimeout(function(){try{window.close();}catch(e){}},1800);</script></body></html>"
        )
        return 200, page.encode("utf-8")
    except Exception as exc:
        safe = html.escape(str(exc))
        page = (
            "<!doctype html><html lang='tr'><meta charset='utf-8'>"
            "<body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:10px;text-align:center'>"
            f"<h2>⚠️ Google Drive bağlantısı tamamlanamadı</h2><p>{safe}</p></body></html>"
        )
        return 400, page.encode("utf-8")
