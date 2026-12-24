# -*- coding: utf-8 -*-
"""2 Katmanlı Eklenti Sistemi: JSON (Kozmetik/Tema) ve Python (Özellik/Kanca/API) eklentileri."""

from __future__ import annotations

import importlib.util
import io
import json
import mimetypes
import re
import shutil
import sys
import threading
import traceback
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .. import config, db, logger as app_logger

VALID_PLUGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")
VALID_CSS_VAR_RE = re.compile(r"^--[a-z0-9-]{2,40}$")
VALID_HOOK_EVENTS = {
    "entry_created",
    "entry_updated",
    "entry_deleted",
    "sync_completed",
    "search_results",
}
ALLOWED_ASSET_EXTS = {
    ".js", ".css", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".woff", ".woff2", ".json",
}
RESERVED_IDS = {"_storage", "bundle", "reload", "install", "create-cosmetic"}

_PLUGIN_LOCK = threading.RLock()


@dataclass
class _LoadedPythonRuntime:
    plugin_id: str
    module_name: str
    module: Any
    ctx: "PluginContext"
    hooks: dict[str, list[Callable[..., Any]]] = field(default_factory=dict)
    routes: dict[tuple[str, str], Callable[..., Any]] = field(default_factory=dict)
    actions: list[dict[str, Any]] = field(default_factory=list)


_LOADED_PY: dict[str, _LoadedPythonRuntime] = {}
_PLUGIN_ERRORS: dict[str, str] = {}
_PLUGIN_LOGS: dict[str, list[str]] = {}


def _append_log(plugin_id: str, message: str) -> None:
    line = f"[{db.now_iso()[11:]}] {str(message or '').strip()[:300]}"
    with _PLUGIN_LOCK:
        buf = _PLUGIN_LOGS.setdefault(plugin_id, [])
        buf.append(line)
        if len(buf) > 40:
            del buf[:-40]


class PluginContext:
    """Python eklentilerine sunulan güvenli ve izole uygulama arayüzü (SDK)."""

    def __init__(self, plugin_id: str, plugin_dir: Path, runtime: _LoadedPythonRuntime) -> None:
        self.plugin_id = plugin_id
        self.plugin_dir = plugin_dir
        self._runtime = runtime
        self.data_dir = config.PLUGINS_USER_DIR / "_storage" / plugin_id
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def log(self, message: str) -> None:
        _append_log(self.plugin_id, message)

    def get_config(self) -> dict[str, Any]:
        return load_plugin_config(self.plugin_id)

    def set_config(self, data: dict[str, Any]) -> dict[str, Any]:
        return save_plugin_config(self.plugin_id, data)

    def register_hook(self, event_name: str, callback: Callable[..., Any]) -> None:
        ev = str(event_name or "").strip().lower()
        if ev not in VALID_HOOK_EVENTS:
            raise ValueError(f"Desteklenmeyen eklenti kancası: {ev}")
        if not callable(callback):
            raise ValueError("Kanca callback çağrılabilir (callable) olmalıdır.")
        self._runtime.hooks.setdefault(ev, []).append(callback)

    def register_route(self, method: str, subpath: str, handler: Callable[..., Any]) -> None:
        m = str(method or "GET").strip().upper()
        if m not in ("GET", "POST", "PUT", "DELETE"):
            raise ValueError(f"Geçersiz HTTP metodu: {m}")
        clean_sub = "/" + str(subpath or "").strip().lstrip("/")
        if not callable(handler):
            raise ValueError("Route handler çağrılabilir olmalıdır.")
        self._runtime.routes[(m, clean_sub)] = handler

    def add_action(
        self,
        action_id: str,
        label: str,
        *,
        icon: str = "⚡",
        method: str = "POST",
        endpoint: str = "/run",
        description: str = "",
    ) -> None:
        clean_ep = "/" + str(endpoint or "").strip().lstrip("/")
        self._runtime.actions.append(
            {
                "id": str(action_id or "action")[:40],
                "label": str(label or "Çalıştır")[:60],
                "icon": str(icon or "⚡")[:8],
                "method": str(method or "POST").strip().upper(),
                "endpoint": clean_ep,
                "description": str(description or "")[:160],
            }
        )

    def list_entries(self, category: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        """Eklentinin kütüphane kayıtlarını salt-okunur olarak sorgulamasına izin verir."""
        sql = "SELECT * FROM entries"
        clauses: list[str] = []
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(str(category).strip().lower())
        if status:
            clauses.append("status = ?")
            params.append(str(status).strip().lower())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY updated_at DESC, id DESC"
        with db.DB_LOCK:
            conn = db.get_db()
            try:
                rows = conn.execute(sql, params).fetchall()
            finally:
                conn.close()
        return [db.row_to_dict(r) for r in rows]


# -------------------- State & Config Persistence --------------------

def load_plugins_state() -> dict[str, list[str]]:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'plugins_state'").fetchone()
        finally:
            conn.close()
    if not row:
        return {"enabled": [], "trusted_python": []}
    try:
        raw = json.loads(row["value_json"])
        enabled = [str(x).strip() for x in (raw.get("enabled") or []) if isinstance(x, str) and x.strip()]
        trusted = [str(x).strip() for x in (raw.get("trusted_python") or []) if isinstance(x, str) and x.strip()]
        return {"enabled": list(dict.fromkeys(enabled)), "trusted_python": list(dict.fromkeys(trusted))}
    except Exception:
        return {"enabled": [], "trusted_python": []}


def save_plugins_state(state_obj: dict[str, list[str]]) -> dict[str, list[str]]:
    clean = {
        "enabled": list(dict.fromkeys(str(x).strip() for x in (state_obj.get("enabled") or []) if str(x).strip())),
        "trusted_python": list(dict.fromkeys(str(x).strip() for x in (state_obj.get("trusted_python") or []) if str(x).strip())),
    }
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            conn.execute(
                """
                INSERT INTO settings (setting_key, value_json, updated_at)
                VALUES ('plugins_state', ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (json.dumps(clean, ensure_ascii=False), ts),
            )
            conn.commit()
        finally:
            conn.close()
    return clean


def load_plugin_config(plugin_id: str) -> dict[str, Any]:
    key = f"plugin_cfg:{plugin_id}"
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute("SELECT value_json FROM settings WHERE setting_key = ?", (key,)).fetchone()
        finally:
            conn.close()
    if not row:
        return {}
    try:
        parsed = json.loads(row["value_json"])
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def save_plugin_config(plugin_id: str, data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Eklenti yapılandırması geçerli bir JSON nesnesi olmalıdır.")
    clean = json.loads(json.dumps(data, ensure_ascii=False))
    key = f"plugin_cfg:{plugin_id}"
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            conn.execute(
                """
                INSERT INTO settings (setting_key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(clean, ensure_ascii=False), ts),
            )
            conn.commit()
        finally:
            conn.close()
    return clean


# -------------------- Manifest Sanitization & Discovery --------------------

def _sanitize_css_value(raw: Any) -> str:
    s = str(raw or "").strip()[:160]
    if not s or any(bad in s for bad in ("{", "}", ";", "<", ">", "javascript:", "expression(")):
        return ""
    return s


def _sanitize_cosmetic_payload(raw_manifest: dict[str, Any], plugin_id: str, plugin_dir: Path) -> dict[str, Any]:
    theme_raw = raw_manifest.get("theme") if isinstance(raw_manifest.get("theme"), dict) else {}
    vars_in = theme_raw.get("variables") if isinstance(theme_raw.get("variables"), dict) else {}
    clean_vars: dict[str, str] = {}
    for k, v in vars_in.items():
        ks = str(k or "").strip().lower()
        if not VALID_CSS_VAR_RE.match(ks):
            continue
        vs = _sanitize_css_value(v)
        if vs:
            clean_vars[ks] = vs

    font_family = _sanitize_css_value(theme_raw.get("font_family") or "")
    bg_gradient = _sanitize_css_value(theme_raw.get("background_gradient") or "")
    wp_raw = str(theme_raw.get("wallpaper_url") or "").strip()[:600]
    wallpaper_url = ""
    if wp_raw:
        if wp_raw.startswith(("http://", "https://", "/api/")):
            wallpaper_url = wp_raw
        elif not wp_raw.startswith(("/", "\\")) and ".." not in wp_raw:
            candidate = (plugin_dir / wp_raw).resolve()
            if str(candidate).startswith(str(plugin_dir.resolve())) and candidate.is_file():
                wallpaper_url = f"/api/plugins/{plugin_id}/assets/{wp_raw.replace(chr(92), '/')}"

    try:
        wp_opacity = max(0.0, min(1.0, float(theme_raw.get("wallpaper_opacity", 0.22))))
    except (TypeError, ValueError):
        wp_opacity = 0.22

    # Category icon/color cosmetic overrides
    cats_raw = raw_manifest.get("categories") if isinstance(raw_manifest.get("categories"), dict) else {}
    clean_cats: dict[str, dict[str, str]] = {}
    for cat_key, cval in cats_raw.items():
        ck = str(cat_key or "").strip().lower()
        if ck not in config.VALID_CATEGORIES or not isinstance(cval, dict):
            continue
        item: dict[str, str] = {}
        if cval.get("icon"):
            item["icon"] = str(cval["icon"]).strip()[:8]
        if cval.get("color"):
            col = _sanitize_css_value(cval["color"])
            if col:
                item["color"] = col
        if item:
            clean_cats[ck] = item

    # Presets: extra award templates, tier presets, search engines
    presets_raw = raw_manifest.get("presets") if isinstance(raw_manifest.get("presets"), dict) else {}
    award_templates: dict[str, dict[str, Any]] = {}
    raw_awards = presets_raw.get("award_templates") if isinstance(presets_raw.get("award_templates"), dict) else {}
    for tpl_key, tpl_val in list(raw_awards.items())[:8]:
        tk = re.sub(r"[^a-z0-9_-]", "", str(tpl_key or "").lower())[:32]
        if not tk or not isinstance(tpl_val, dict):
            continue
        t_items = []
        for a in (tpl_val.get("items") or [])[:16]:
            if isinstance(a, dict) and str(a.get("title") or "").strip():
                t_items.append({"icon": str(a.get("icon") or "🏆")[:8], "title": str(a["title"]).strip()[:80]})
        if t_items:
            award_templates[f"{plugin_id}:{tk}"] = {
                "label": str(tpl_val.get("label") or tk).strip()[:60],
                "items": t_items,
            }

    search_engines: dict[str, list[dict[str, str]]] = {}
    raw_se = presets_raw.get("search_engines") if isinstance(presets_raw.get("search_engines"), dict) else {}
    for cat_k, engs in raw_se.items():
        ck = str(cat_k or "").strip().lower()
        if ck not in config.VALID_CATEGORIES or not isinstance(engs, list):
            continue
        clean_list: list[dict[str, str]] = []
        for idx, eng in enumerate(engs[:6]):
            if not isinstance(eng, dict):
                continue
            name = str(eng.get("name") or "").strip()[:50]
            url = str(eng.get("url") or "").strip()[:400]
            if name and url.startswith(("http://", "https://")) and "%s" in url:
                clean_list.append({"id": f"pl_{plugin_id}_{ck}_{idx}", "name": name, "url": url})
        if clean_list:
            search_engines[ck] = clean_list

    raw_css = str(raw_manifest.get("custom_css") or "").strip()[:60000]
    safe_css = re.sub(r"</\s*style", "", raw_css, flags=re.IGNORECASE)

    preview_colors = []
    if isinstance(raw_manifest.get("preview_colors"), list):
        preview_colors = [_sanitize_css_value(c) for c in raw_manifest["preview_colors"][:6] if _sanitize_css_value(c)]
    if not preview_colors:
        for vk in ("--bg-base", "--bg-card", "--accent", "--accent-2"):
            if clean_vars.get(vk):
                preview_colors.append(clean_vars[vk])

    exclusive_theme = bool(raw_manifest.get("exclusive_theme", bool(clean_vars)))

    return {
        "exclusive_theme": exclusive_theme,
        "preview_colors": preview_colors,
        "theme": {
            "variables": clean_vars,
            "font_family": font_family,
            "background_gradient": bg_gradient,
            "wallpaper_url": wallpaper_url,
            "wallpaper_opacity": wp_opacity,
        },
        "categories": clean_cats,
        "presets": {
            "award_templates": award_templates,
            "search_engines": search_engines,
        },
        "custom_css": safe_css,
    }


def _parse_manifest_file(manifest_path: Path, source: str, is_single_file: bool) -> dict[str, Any] | None:
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None

    pid = str(raw.get("id") or manifest_path.stem).strip().lower()
    if not VALID_PLUGIN_ID_RE.match(pid) or pid in RESERVED_IDS:
        return None

    ptype = str(raw.get("type") or "cosmetic").strip().lower()
    if ptype == "theme":
        ptype = "cosmetic"
    if ptype not in ("cosmetic", "python"):
        return None

    plugin_dir = manifest_path.parent
    entry_py = ""
    ui_js = ""
    style_css = ""
    css_files: list[str] = []

    if not is_single_file:
        if ptype == "python":
            ep = str(raw.get("entry") or "main.py").strip()
            if ep and ".." not in ep and (plugin_dir / ep).is_file():
                entry_py = ep
        fe = str(raw.get("frontend_entry") or "").strip()
        if fe and ".." not in fe and (plugin_dir / fe).is_file():
            ui_js = fe
        elif (plugin_dir / "ui.js").is_file():
            ui_js = "ui.js"

        sc = str(raw.get("style") or "").strip()
        if sc and ".." not in sc and (plugin_dir / sc).is_file():
            style_css = sc
        elif (plugin_dir / "style.css").is_file():
            style_css = "style.css"

        raw_css_files = raw.get("css_files") if isinstance(raw.get("css_files"), list) else []
        for cf in raw_css_files[:8]:
            cf_str = str(cf or "").strip().replace("\\", "/").lstrip("/")
            if not cf_str or ".." in cf_str or not cf_str.lower().endswith(".css"):
                continue
            cand = (plugin_dir / cf_str).resolve()
            if str(cand).startswith(str(plugin_dir.resolve())) and cand.is_file() and cf_str not in css_files:
                css_files.append(cf_str)
        if style_css and style_css not in css_files:
            css_files.insert(0, style_css)

    cfg_schema = []
    if isinstance(raw.get("config_schema"), list):
        for field_def in raw["config_schema"][:20]:
            if not isinstance(field_def, dict):
                continue
            fk = str(field_def.get("key") or "").strip()[:48]
            if not fk:
                continue
            ft = str(field_def.get("type") or "text").strip().lower()
            if ft not in ("text", "password", "number", "boolean", "select"):
                ft = "text"
            cfg_schema.append(
                {
                    "key": fk,
                    "label": str(field_def.get("label") or fk).strip()[:80],
                    "type": ft,
                    "default": field_def.get("default", False if ft == "boolean" else (0 if ft == "number" else "")),
                    "description": str(field_def.get("description") or "").strip()[:160],
                    "options": field_def.get("options") if isinstance(field_def.get("options"), list) else [],
                }
            )

    cosmetic = _sanitize_cosmetic_payload(raw, pid, plugin_dir) if ptype == "cosmetic" else None

    return {
        "id": pid,
        "name": str(raw.get("name") or pid).strip()[:80],
        "version": str(raw.get("version") or "1.0.0").strip()[:24],
        "author": str(raw.get("author") or "Topluluk").strip()[:60],
        "description": str(raw.get("description") or "").strip()[:260],
        "icon": str(raw.get("icon") or ("🎨" if ptype == "cosmetic" else "🐍")).strip()[:8],
        "type": ptype,
        "source": source,
        "is_single_file": is_single_file,
        "manifest_path": str(manifest_path),
        "plugin_dir": str(plugin_dir),
        "entry_py": entry_py,
        "ui_js": ui_js,
        "style_css": style_css,
        "css_files": css_files,
        "showcase": bool(raw.get("showcase", False)),
        "config_schema": cfg_schema,
        "cosmetic": cosmetic,
    }


def discover_plugins() -> dict[str, dict[str, Any]]:
    """Hem dahili (plugins/) hem kullanıcı (data/plugins/) eklentilerini tarar."""
    found: dict[str, dict[str, Any]] = {}
    roots = [
        ("builtin", config.PLUGINS_BUILTIN_DIR),
        ("user", config.PLUGINS_USER_DIR),
    ]
    for source, root in roots:
        if not root.exists():
            continue
        for item in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if item.name.startswith("_") or item.name.startswith("."):
                continue
            if item.is_file() and item.suffix.lower() == ".json":
                meta = _parse_manifest_file(item, source=source, is_single_file=True)
                if meta:
                    found[meta["id"]] = meta
            elif item.is_dir():
                mf = item / "plugin.json"
                if mf.is_file():
                    meta = _parse_manifest_file(mf, source=source, is_single_file=False)
                    if meta:
                        found[meta["id"]] = meta
    return found


# -------------------- Python Runtime Loading & Unloading --------------------

def _unload_python_plugin_locked(plugin_id: str) -> None:
    rt = _LOADED_PY.pop(plugin_id, None)
    if rt is None:
        return
    try:
        fn = getattr(rt.module, "on_unload", None)
        if callable(fn):
            fn(rt.ctx)
    except Exception as exc:
        _append_log(plugin_id, f"on_unload hatası: {exc}")
    sys.modules.pop(rt.module_name, None)


def _load_python_plugin_locked(meta: dict[str, Any]) -> bool:
    pid = meta["id"]
    _unload_python_plugin_locked(pid)
    _PLUGIN_ERRORS.pop(pid, None)

    entry_rel = str(meta.get("entry_py") or "").strip()
    if not entry_rel:
        _PLUGIN_ERRORS[pid] = "Python giriş dosyası (main.py) bulunamadı."
        return False

    plugin_dir = Path(meta["plugin_dir"])
    entry_path = (plugin_dir / entry_rel).resolve()
    if not str(entry_path).startswith(str(plugin_dir.resolve())) or not entry_path.is_file():
        _PLUGIN_ERRORS[pid] = f"Geçersiz Python giriş dosyası: {entry_rel}"
        return False

    mod_name = f"medya_plugin_{re.sub(r'[^a-z0-9_]', '_', pid)}"
    try:
        spec = importlib.util.spec_from_file_location(mod_name, str(entry_path))
        if spec is None or spec.loader is None:
            raise RuntimeError("Python modül spec oluşturulamadı.")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)

        # Varsayılan config_schema değerlerini ilk yüklemede hazırla
        if meta.get("config_schema"):
            cur_cfg = load_plugin_config(pid)
            changed = False
            for fdef in meta["config_schema"]:
                if fdef["key"] not in cur_cfg:
                    cur_cfg[fdef["key"]] = fdef["default"]
                    changed = True
            if changed:
                save_plugin_config(pid, cur_cfg)

        rt = _LoadedPythonRuntime(plugin_id=pid, module_name=mod_name, module=mod, ctx=None)  # type: ignore[arg-type]
        ctx = PluginContext(pid, plugin_dir, rt)
        rt.ctx = ctx

        setup_fn = getattr(mod, "on_load", None) or getattr(mod, "setup", None)
        if callable(setup_fn):
            setup_fn(ctx)

        _LOADED_PY[pid] = rt
        _append_log(pid, f"Yüklendi (v{meta['version']})")
        app_logger.info("plugins", f"Python eklentisi yüklendi: {pid} v{meta['version']}")
        return True
    except Exception as exc:
        sys.modules.pop(mod_name, None)
        tb = traceback.format_exc(limit=3).strip()
        _PLUGIN_ERRORS[pid] = f"{exc}\n{tb}"
        _append_log(pid, f"Yükleme hatası: {exc}")
        app_logger.error("plugins", f"Python eklentisi yüklenemedi ({pid}): {exc}", detail=tb)
        return False


def load_enabled_plugins() -> dict[str, Any]:
    """Uygulama açılışında veya yenilemede etkin (ve Python için güvenilmiş) eklentileri yükler."""
    with _PLUGIN_LOCK:
        discovered = discover_plugins()
        st = load_plugins_state()
        enabled_set = set(st["enabled"])
        trusted_set = set(st["trusted_python"])

        # Kaldırılmış veya kapatılmış Python eklentilerini boşalt
        for loaded_id in list(_LOADED_PY.keys()):
            if loaded_id not in discovered or loaded_id not in enabled_set or loaded_id not in trusted_set:
                _unload_python_plugin_locked(loaded_id)

        loaded_count = 0
        for pid, meta in discovered.items():
            if pid not in enabled_set:
                _PLUGIN_ERRORS.pop(pid, None)
                continue
            if meta["type"] == "python":
                if pid not in trusted_set:
                    continue
                if _load_python_plugin_locked(meta):
                    loaded_count += 1
        return {"ok": True, "discovered": len(discovered), "loaded_python": loaded_count}


def unload_all_plugins() -> None:
    with _PLUGIN_LOCK:
        for pid in list(_LOADED_PY.keys()):
            _unload_python_plugin_locked(pid)


# -------------------- Hook Dispatch & Custom Routes --------------------

def emit_hook(event_name: str, *args: Any) -> None:
    """Aktif Python eklentilerinin kayıtlı olay kancalarını hata izolasyonuyla çalıştırır."""
    ev = str(event_name or "").strip().lower()
    with _PLUGIN_LOCK:
        targets = [
            (rt.plugin_id, fn, rt.ctx)
            for rt in _LOADED_PY.values()
            for fn in rt.hooks.get(ev, [])
        ]
    for pid, fn, ctx in targets:
        try:
            fn(*args, ctx)
        except Exception as exc:
            _PLUGIN_ERRORS[pid] = f"Kanca hatası ({ev}): {exc}"
            _append_log(pid, f"Kanca hatası ({ev}): {exc}")
            app_logger.error("plugins", f"Eklenti kanca hatası ({pid} / {ev}): {exc}")


def apply_search_hook(category: str, query: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """search_results kancasını çalıştırır; eklenti yeni sonuçlar ekleyebilir veya listeyi zenginleştirebilir."""
    cur = list(results)
    with _PLUGIN_LOCK:
        targets = [
            (rt.plugin_id, fn, rt.ctx)
            for rt in _LOADED_PY.values()
            for fn in rt.hooks.get("search_results", [])
        ]
    for pid, fn, ctx in targets:
        try:
            out = fn(category, query, cur, ctx)
            if isinstance(out, list):
                cur = out
        except Exception as exc:
            _PLUGIN_ERRORS[pid] = f"Arama kancası hatası: {exc}"
            _append_log(pid, f"Arama kancası hatası: {exc}")
    return cur


def dispatch_plugin_route(
    plugin_id: str,
    method: str,
    subpath: str,
    query_params: dict[str, list[str]],
    body: dict[str, Any] | None,
) -> tuple[int, dict[str, Any]]:
    pid = str(plugin_id or "").strip().lower()
    m = str(method or "GET").strip().upper()
    clean_sub = "/" + str(subpath or "").strip().lstrip("/")
    with _PLUGIN_LOCK:
        rt = _LOADED_PY.get(pid)
        if rt is None:
            raise FileNotFoundError("Eklenti aktif veya yüklü değil.")
        handler = rt.routes.get((m, clean_sub))
        if handler is None:
            raise FileNotFoundError(f"Eklenti uç noktası bulunamadı: {m} {clean_sub}")
        ctx = rt.ctx
    try:
        res = handler(query_params, body if isinstance(body, dict) else {}, ctx)
        if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], int) and isinstance(res[1], dict):
            return res[0], res[1]
        if isinstance(res, dict):
            return 200, res
        return 200, {"ok": True, "result": res}
    except ValueError as exc:
        return 400, {"error": str(exc)}
    except Exception as exc:
        _PLUGIN_ERRORS[pid] = f"Route hatası ({m} {clean_sub}): {exc}"
        _append_log(pid, f"Route hatası ({m} {clean_sub}): {exc}")
        app_logger.error("plugins", f"Eklenti route hatası ({pid} {m} {clean_sub}): {exc}")
        return 500, {"error": f"Eklenti hatası: {exc}"}


# -------------------- Management APIs (List, Toggle, Install, Create, Delete, Bundle) --------------------

def set_plugin_enabled(plugin_id: str, enabled: bool, trust: bool = False) -> dict[str, Any]:
    pid = str(plugin_id or "").strip().lower()
    with _PLUGIN_LOCK:
        discovered = discover_plugins()
        meta = discovered.get(pid)
        if not meta:
            raise FileNotFoundError(f"Eklenti bulunamadı: {pid}")

        st = load_plugins_state()
        enabled_list = list(st["enabled"])
        trusted_list = list(st["trusted_python"])

        if enabled:
            if meta["type"] == "python":
                if pid not in trusted_list:
                    if not trust:
                        raise ValueError(
                            "Python eklentileri bilgisayarında kod çalıştırır. Etkinleştirmek için güvenlik onayını vermelisin."
                        )
                    trusted_list.append(pid)
            elif meta["type"] == "cosmetic" and (meta.get("cosmetic") or {}).get("exclusive_theme"):
                # Yeni bir tam renk teması açılınca diğer tam renk temalarını kapat (temiz geçiş!)
                enabled_list = [
                    other_id
                    for other_id in enabled_list
                    if other_id == pid
                    or discovered.get(other_id, {}).get("type") != "cosmetic"
                    or not (discovered.get(other_id, {}).get("cosmetic") or {}).get("exclusive_theme")
                ]

            if pid not in enabled_list:
                enabled_list.append(pid)
            save_plugins_state({"enabled": enabled_list, "trusted_python": trusted_list})

            if meta["type"] == "python":
                ok = _load_python_plugin_locked(meta)
                if not ok:
                    return {
                        "ok": False,
                        "plugin_id": pid,
                        "enabled": True,
                        "error": _PLUGIN_ERRORS.get(pid, "Eklenti yüklenemedi."),
                        "bundle": get_active_frontend_bundle(),
                    }
        else:
            enabled_list = [x for x in enabled_list if x != pid]
            save_plugins_state({"enabled": enabled_list, "trusted_python": trusted_list})
            _PLUGIN_ERRORS.pop(pid, None)
            if meta["type"] == "python":
                _unload_python_plugin_locked(pid)

        return {
            "ok": True,
            "plugin_id": pid,
            "enabled": bool(enabled),
            "bundle": get_active_frontend_bundle(),
        }


def get_active_frontend_bundle() -> dict[str, Any]:
    """Frontend'in açılışta veya eklenti değişiminde uygulayacağı tüm kozmetik + UI paketini üretir."""
    with _PLUGIN_LOCK:
        discovered = discover_plugins()
        st = load_plugins_state()
        enabled_ids = [pid for pid in st["enabled"] if pid in discovered]
        trusted_set = set(st["trusted_python"])

        merged_vars: dict[str, str] = {}
        font_family = ""
        bg_gradient = ""
        wallpaper_url = ""
        wallpaper_opacity = 0.22
        merged_cats: dict[str, dict[str, str]] = {}
        merged_awards: dict[str, dict[str, Any]] = {}
        merged_search: dict[str, list[dict[str, str]]] = {}
        custom_css_parts: list[str] = []
        active_themes: list[str] = []
        active_theme_ids: list[str] = []
        ui_scripts: list[dict[str, str]] = []
        ui_styles: list[dict[str, str]] = []

        for pid in enabled_ids:
            meta = discovered[pid]
            if meta["type"] == "python" and pid not in trusted_set:
                continue

            if meta["type"] == "cosmetic" and meta.get("cosmetic"):
                c = meta["cosmetic"]
                t = c["theme"]
                if t["variables"] or c["custom_css"] or meta.get("css_files"):
                    merged_vars.update(t["variables"])
                    active_themes.append(meta["name"])
                    active_theme_ids.append(pid)
                if t["font_family"]:
                    font_family = t["font_family"]
                if t["background_gradient"]:
                    bg_gradient = t["background_gradient"]
                if t["wallpaper_url"]:
                    wallpaper_url = t["wallpaper_url"]
                    wallpaper_opacity = t["wallpaper_opacity"]
                for ck, cv in c["categories"].items():
                    merged_cats.setdefault(ck, {}).update(cv)
                merged_awards.update(c["presets"]["award_templates"])
                for ck, engs in c["presets"]["search_engines"].items():
                    merged_search.setdefault(ck, []).extend(engs)
                if c["custom_css"]:
                    custom_css_parts.append(f"/* Plugin: {pid} */\n{c['custom_css']}")

            for cf in (meta.get("css_files") or ([meta["style_css"]] if meta.get("style_css") else [])):
                ui_styles.append({"plugin_id": pid, "file": cf, "url": f"/api/plugins/{pid}/assets/{cf}"})
            if meta.get("ui_js") and (meta["type"] != "python" or pid in _LOADED_PY):
                ui_scripts.append({"plugin_id": pid, "url": f"/api/plugins/{pid}/assets/{meta['ui_js']}"})

        return {
            "active_themes": active_themes,
            "active_theme_ids": active_theme_ids,
            "theme": {
                "variables": merged_vars,
                "font_family": font_family,
                "background_gradient": bg_gradient,
                "wallpaper_url": wallpaper_url,
                "wallpaper_opacity": wallpaper_opacity,
            },
            "categories": merged_cats,
            "presets": {
                "award_templates": merged_awards,
                "search_engines": merged_search,
            },
            "custom_css": "\n\n".join(custom_css_parts),
            "ui_styles": ui_styles,
            "ui_scripts": ui_scripts,
        }


def list_plugins_payload() -> dict[str, Any]:
    with _PLUGIN_LOCK:
        discovered = discover_plugins()
        st = load_plugins_state()
        enabled_set = set(st["enabled"])
        trusted_set = set(st["trusted_python"])

        out: list[dict[str, Any]] = []
        for pid, meta in discovered.items():
            rt = _LOADED_PY.get(pid)
            cfg = load_plugin_config(pid) if meta.get("config_schema") else {}
            out.append(
                {
                    "id": pid,
                    "name": meta["name"],
                    "version": meta["version"],
                    "author": meta["author"],
                    "description": meta["description"],
                    "icon": meta["icon"],
                    "type": meta["type"],
                    "source": meta["source"],
                    "enabled": pid in enabled_set,
                    "trusted": (meta["type"] != "python") or (pid in trusted_set),
                    "loaded": (rt is not None) if meta["type"] == "python" else (pid in enabled_set),
                    "error": _PLUGIN_ERRORS.get(pid, ""),
                    "logs": list(_PLUGIN_LOGS.get(pid, []))[-15:],
                    "actions": list(rt.actions) if rt else [],
                    "has_ui_js": bool(meta.get("ui_js")),
                    "has_style_css": bool(meta.get("style_css") or meta.get("css_files")),
                    "showcase": bool(meta.get("showcase")),
                    "config_schema": meta.get("config_schema") or [],
                    "config": cfg,
                    "cosmetic": meta.get("cosmetic"),
                }
            )

        out.sort(key=lambda p: (0 if p["enabled"] else 1, 0 if p.get("showcase") else 1, 0 if p["type"] == "cosmetic" else 1, p["name"].lower()))
        return {
            "ok": True,
            "plugins": out,
            "user_dir": str(config.PLUGINS_USER_DIR),
            "builtin_dir": str(config.PLUGINS_BUILTIN_DIR),
            "bundle": get_active_frontend_bundle(),
        }


def save_cosmetic_plugin(payload: dict[str, Any], enable_after: bool = True) -> dict[str, Any]:
    """Görsel Tema Oluşturucu'dan gelen kozmetik JSON eklentisini data/plugins/ altına kaydeder."""
    if not isinstance(payload, dict):
        raise ValueError("Geçersiz eklenti verisi.")
    name = str(payload.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("Tema / eklenti adı boş bırakılamaz.")

    raw_id = str(payload.get("id") or "").strip().lower()
    if not raw_id:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
        raw_id = f"custom-{slug}" if slug else "custom-theme"
    if not VALID_PLUGIN_ID_RE.match(raw_id) or raw_id in RESERVED_IDS:
        raise ValueError("Geçersiz eklenti ID'si (küçük harf, rakam, '-' ve '_' kullan, en az 2 karakter).")

    config.PLUGINS_USER_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "id": raw_id,
        "name": name,
        "version": str(payload.get("version") or "1.0.0").strip()[:24],
        "author": str(payload.get("author") or "Kişisel Tema").strip()[:60],
        "description": str(payload.get("description") or "Görsel Tema Oluşturucu ile oluşturulan özel kozmetik eklenti.").strip()[:260],
        "icon": str(payload.get("icon") or "🎨").strip()[:8],
        "type": "cosmetic",
        "exclusive_theme": bool(payload.get("exclusive_theme", True)),
        "theme": payload.get("theme") if isinstance(payload.get("theme"), dict) else {},
        "categories": payload.get("categories") if isinstance(payload.get("categories"), dict) else {},
        "presets": payload.get("presets") if isinstance(payload.get("presets"), dict) else {},
        "custom_css": str(payload.get("custom_css") or "").strip()[:60000],
    }
    # Sanitize before writing to verify cleanliness
    clean_cos = _sanitize_cosmetic_payload(manifest, raw_id, config.PLUGINS_USER_DIR)
    manifest["theme"] = clean_cos["theme"]
    manifest["categories"] = clean_cos["categories"]
    manifest["presets"] = clean_cos["presets"]
    manifest["custom_css"] = clean_cos["custom_css"]
    manifest["preview_colors"] = clean_cos["preview_colors"]

    target = config.PLUGINS_USER_DIR / f"{raw_id}.json"
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if enable_after:
        set_plugin_enabled(raw_id, True)
    return {"ok": True, "plugin_id": raw_id, "manifest": manifest, "bundle": get_active_frontend_bundle()}


def install_uploaded_plugin(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Kullanıcının yüklediği .json (kozmetik) veya .zip (klasörlü JSON/Python) eklentisini güvenle kurar."""
    fname = str(filename or "").strip()
    low = fname.lower()
    if len(raw_bytes) > 8 * 1024 * 1024:
        raise ValueError("Eklenti dosyası 8 MB'tan büyük olamaz.")
    config.PLUGINS_USER_DIR.mkdir(parents=True, exist_ok=True)

    if low.endswith(".json"):
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise ValueError("Geçerli bir UTF-8 JSON dosyası değil.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON kök nesnesi geçersiz.")
        ptype = str(parsed.get("type") or "cosmetic").strip().lower()
        if ptype == "python":
            raise ValueError("Python eklentileri main.py + plugin.json içeren .zip paketi olarak yüklenmelidir.")
        pid = str(parsed.get("id") or Path(fname).stem).strip().lower()
        pid = re.sub(r"[^a-z0-9_-]", "-", pid).strip("-")[:48]
        if not VALID_PLUGIN_ID_RE.match(pid) or pid in RESERVED_IDS:
            raise ValueError("JSON içindeki 'id' alanı geçersiz (küçük harf, rakam, '-' veya '_').")
        parsed["id"] = pid
        parsed["type"] = "cosmetic"
        dest = config.PLUGINS_USER_DIR / f"{pid}.json"
        dest.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "plugin_id": pid, "type": "cosmetic", "message": f"'{parsed.get('name') or pid}' kozmetik eklentisi yüklendi ✓"}

    if low.endswith(".zip"):
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
        except zipfile.BadZipFile as exc:
            raise ValueError("Geçerli bir .zip eklenti paketi değil.") from exc
        with zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if not infos or len(infos) > 100:
                raise ValueError("Zip paketi boş veya çok fazla dosya içeriyor (en fazla 100).")
            total_uncompressed = sum(i.file_size for i in infos)
            if total_uncompressed > 15 * 1024 * 1024:
                raise ValueError("Açılmış eklenti boyutu 15 MB sınırını aşıyor.")

            # Validate paths & locate plugin.json (root or single top-level folder)
            rel_entries: list[tuple[zipfile.ZipInfo, list[str]]] = []
            for info in infos:
                norm_p = info.filename.replace("\\", "/").lstrip("/")
                parts = [p for p in norm_p.split("/") if p and p != "."]
                if not parts or any(p == ".." or ":" in p for p in parts):
                    raise ValueError("Zip paketinde güvensiz dosya yolu tespit edildi.")
                rel_entries.append((info, parts))

            strip_prefix = ""
            top_names = {parts[0] for _, parts in rel_entries}
            if len(top_names) == 1 and any(len(parts) == 2 and parts[1] == "plugin.json" for _, parts in rel_entries):
                strip_prefix = next(iter(top_names))

            manifest_bytes: bytes | None = None
            normalized_files: list[tuple[zipfile.ZipInfo, Path]] = []
            for info, parts in rel_entries:
                rel_parts = parts[1:] if strip_prefix and parts[0] == strip_prefix else parts
                if not rel_parts:
                    continue
                rel_path = Path(*rel_parts)
                if rel_path.as_posix() == "plugin.json":
                    manifest_bytes = zf.read(info)
                normalized_files.append((info, rel_path))

            if manifest_bytes is None:
                raise ValueError("Zip paketinin kökünde 'plugin.json' bulunamadı.")
            try:
                manifest = json.loads(manifest_bytes.decode("utf-8"))
            except Exception as exc:
                raise ValueError("plugin.json okunamadı veya bozuk.") from exc
            if not isinstance(manifest, dict):
                raise ValueError("plugin.json geçersiz.")

            pid = str(manifest.get("id") or "").strip().lower()
            if not VALID_PLUGIN_ID_RE.match(pid) or pid in RESERVED_IDS:
                raise ValueError("plugin.json içindeki 'id' alanı geçersiz (küçük harf, rakam, '-' veya '_').")
            ptype = str(manifest.get("type") or "cosmetic").strip().lower()
            if ptype == "theme":
                ptype = "cosmetic"
            if ptype not in ("cosmetic", "python"):
                raise ValueError("plugin.json 'type' alanı 'cosmetic' veya 'python' olmalıdır.")

            target_dir = (config.PLUGINS_USER_DIR / pid).resolve()
            if not str(target_dir).startswith(str(config.PLUGINS_USER_DIR.resolve())):
                raise ValueError("Geçersiz hedef eklenti dizini.")
            with _PLUGIN_LOCK:
                if pid in _LOADED_PY:
                    _unload_python_plugin_locked(pid)
                if target_dir.exists():
                    shutil.rmtree(target_dir)
                target_dir.mkdir(parents=True, exist_ok=True)
                for info, rel_path in normalized_files:
                    out_file = (target_dir / rel_path).resolve()
                    if not str(out_file).startswith(str(target_dir)):
                        raise ValueError("Güvensiz çıkarma yolu engellendi.")
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_bytes(zf.read(info))

            note = " (Python eklentisi güvenlik için kapalı kuruldu — listeden onaylayarak açabilirsin)" if ptype == "python" else ""
            return {"ok": True, "plugin_id": pid, "type": ptype, "message": f"'{manifest.get('name') or pid}' eklentisi kuruldu ✓{note}"}

    raise ValueError("Sadece .json (kozmetik) veya .zip (eklenti paketi) dosyaları yüklenebilir.")


def delete_user_plugin(plugin_id: str) -> dict[str, Any]:
    pid = str(plugin_id or "").strip().lower()
    with _PLUGIN_LOCK:
        discovered = discover_plugins()
        meta = discovered.get(pid)
        if not meta:
            raise FileNotFoundError("Eklenti bulunamadı.")
        if meta["source"] != "user":
            raise ValueError("Dahili örnek eklentiler silinemez; istersen devre dışı bırakabilirsin.")

        _unload_python_plugin_locked(pid)
        st = load_plugins_state()
        save_plugins_state(
            {
                "enabled": [x for x in st["enabled"] if x != pid],
                "trusted_python": [x for x in st["trusted_python"] if x != pid],
            }
        )
        _PLUGIN_ERRORS.pop(pid, None)
        _PLUGIN_LOGS.pop(pid, None)

        if meta["is_single_file"]:
            Path(meta["manifest_path"]).unlink(missing_ok=True)
        else:
            pdir = Path(meta["plugin_dir"]).resolve()
            if str(pdir).startswith(str(config.PLUGINS_USER_DIR.resolve())) and pdir.is_dir():
                shutil.rmtree(pdir, ignore_errors=True)
        return {"ok": True, "deleted_id": pid, "bundle": get_active_frontend_bundle()}


def export_plugin_json(plugin_id: str) -> tuple[str, bytes]:
    pid = str(plugin_id or "").strip().lower()
    discovered = discover_plugins()
    meta = discovered.get(pid)
    if not meta:
        raise FileNotFoundError("Eklenti bulunamadı.")
    manifest_path = Path(meta["manifest_path"])
    manifest_bytes = manifest_path.read_bytes()
    # Embed external css_files into portable single-file JSON export for cosmetic themes
    css_files = meta.get("css_files") or []
    if meta.get("type") == "cosmetic" and css_files and not meta.get("is_single_file"):
        try:
            obj = json.loads(manifest_bytes.decode("utf-8"))
            plugin_dir = Path(meta["plugin_dir"])
            chunks: list[str] = []
            existing_css = str(obj.get("custom_css") or "").strip()
            if existing_css:
                chunks.append(existing_css)
            for cf in css_files:
                fp = (plugin_dir / cf).resolve()
                if str(fp).startswith(str(plugin_dir.resolve())) and fp.is_file():
                    raw = fp.read_text(encoding="utf-8", errors="ignore").strip()[:60000]
                    raw = re.sub(r"</\s*style", "", raw, flags=re.IGNORECASE)
                    if raw:
                        chunks.append(f"/* Bundled from {cf} */\n{raw}")
            if chunks:
                obj["custom_css"] = "\n\n".join(chunks)[:60000]
            obj.pop("css_files", None)
            obj.pop("style", None)
            return f"{pid}.json", json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        except Exception:
            pass
    return f"{pid}.json", manifest_bytes


def serve_plugin_asset(plugin_id: str, rel_path: str) -> tuple[bytes, str]:
    pid = str(plugin_id or "").strip().lower()
    clean_rel = str(rel_path or "").strip().lstrip("/")
    if not clean_rel or ".." in clean_rel or "\\" in clean_rel:
        raise FileNotFoundError("Geçersiz dosya yolu.")
    discovered = discover_plugins()
    meta = discovered.get(pid)
    if not meta:
        raise FileNotFoundError("Eklenti bulunamadı.")
    base_dir = Path(meta["plugin_dir"]).resolve()
    target = (base_dir / clean_rel).resolve()
    if not str(target).startswith(str(base_dir)) or not target.is_file():
        raise FileNotFoundError("Eklenti dosyası bulunamadı.")
    if target.suffix.lower() not in ALLOWED_ASSET_EXTS:
        raise FileNotFoundError("Bu dosya türüne erişim izni yok.")
    ctype, _ = mimetypes.guess_type(str(target))
    if target.suffix.lower() == ".js":
        ctype = "application/javascript; charset=utf-8"
    elif target.suffix.lower() == ".css":
        ctype = "text/css; charset=utf-8"
    elif target.suffix.lower() == ".json":
        ctype = "application/json; charset=utf-8"
    return target.read_bytes(), (ctype or "application/octet-stream")
