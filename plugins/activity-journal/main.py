# -*- coding: utf-8 -*-
"""Örnek Python Eklentisi: Otomatik Aktivite Günlüğü ve Özet Rapor."""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def _events_file(ctx: Any) -> Path:
    return Path(ctx.data_dir) / "events.jsonl"


def _read_events(ctx: Any) -> list[dict[str, Any]]:
    fp = _events_file(ctx)
    if not fp.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in fp.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                out.append(obj)
        except Exception:
            continue
    return out


def _record_event(ctx: Any, kind: str, title: str, detail: str = "") -> None:
    cfg = ctx.get_config() or {}
    max_ev = max(10, min(500, int(cfg.get("max_events") or 100)))
    events = _read_events(ctx)
    events.append(
        {
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kind": kind,
            "title": str(title or "")[:120],
            "detail": str(detail or "")[:180],
        }
    )
    if len(events) > max_ev:
        events = events[-max_ev:]
    fp = _events_file(ctx)
    fp.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")


def _on_entry_created(entry: dict[str, Any], ctx: Any) -> None:
    _record_event(ctx, "created", entry.get("title", ""), f"{entry.get('category', '')} · {entry.get('status', '')}")
    ctx.log(f"Yeni kayıt: {entry.get('title', '')}")


def _on_entry_updated(entry: dict[str, Any], ctx: Any) -> None:
    cfg = ctx.get_config() or {}
    if cfg.get("track_updates", True) is False:
        return
    _record_event(
        ctx,
        "updated",
        entry.get("title", ""),
        f"Durum: {entry.get('status', '')} · İlerleme: {entry.get('progress_current', 0)}",
    )


def _on_entry_deleted(entry_id: int, ctx: Any) -> None:
    _record_event(ctx, "deleted", f"Kayıt #{entry_id}", "Kütüphaneden silindi")
    ctx.log(f"Silindi: #{entry_id}")


def _on_sync_completed(source: str, stats: dict[str, Any], ctx: Any) -> None:
    detail = f"+{stats.get('added', 0)} yeni, ~{stats.get('updated', 0)} güncel"
    _record_event(ctx, "sync", f"Eşitleme ({source})", detail)
    ctx.log(f"Eşitleme tamamlandı: {detail}")


def _route_summary(qs: dict[str, Any], body: dict[str, Any], ctx: Any) -> dict[str, Any]:
    entries = ctx.list_entries()
    events = list(reversed(_read_events(ctx)))
    total = len(entries)
    completed = sum(1 for e in entries if e.get("status") == "completed")
    in_prog = sum(1 for e in entries if e.get("status") == "in_progress")
    rated = [float(e.get("rating") or 0) for e in entries if float(e.get("rating") or 0) > 0]
    avg_rating = round(sum(rated) / len(rated), 2) if rated else 0.0
    comp_pct = round((completed / total) * 100, 1) if total else 0.0

    icons = {"created": "➕", "updated": "✏️", "deleted": "🗑️", "sync": "🔄"}
    ev_rows = "".join(
        f"<div style='padding:7px 10px;border-radius:8px;background:rgba(15,23,42,0.7);border:1px solid rgba(148,163,184,0.16);display:flex;justify-content:space-between;gap:10px;font-size:12.5px'>"
        f"<div><strong>{icons.get(ev.get('kind', ''), '•')} {html.escape(ev.get('title', ''))}</strong>"
        f"<div style='color:#94a3b8;font-size:11.5px'>{html.escape(ev.get('detail', ''))}</div></div>"
        f"<span style='color:#64748b;font-size:11px;white-space:nowrap'>{html.escape(ev.get('at', ''))}</span></div>"
        for ev in events[:15]
    )
    if not ev_rows:
        ev_rows = "<div style='color:#94a3b8;font-size:12.5px;padding:12px;text-align:center'>Henüz kaydedilmiş olay yok. Yeni bir kayıt eklediğinde veya düzenlediğinde burada görünecek!</div>"

    report_html = (
        f"<div style='display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:14px'>"
        f"<div style='padding:10px;border-radius:10px;background:rgba(56,189,248,0.12);text-align:center'><div style='font-size:20px;font-weight:800'>{total}</div><div style='font-size:11px;color:#94a3b8'>Toplam Kayıt</div></div>"
        f"<div style='padding:10px;border-radius:10px;background:rgba(16,185,129,0.12);text-align:center'><div style='font-size:20px;font-weight:800'>%{comp_pct}</div><div style='font-size:11px;color:#94a3b8'>Bitirme Oranı</div></div>"
        f"<div style='padding:10px;border-radius:10px;background:rgba(168,85,247,0.12);text-align:center'><div style='font-size:20px;font-weight:800'>{in_prog}</div><div style='font-size:11px;color:#94a3b8'>Devam Eden</div></div>"
        f"<div style='padding:10px;border-radius:10px;background:rgba(250,204,21,0.12);text-align:center'><div style='font-size:20px;font-weight:800'>★ {avg_rating or '—'}</div><div style='font-size:11px;color:#94a3b8'>Ort. Puan</div></div>"
        f"</div>"
        f"<div style='font-weight:700;margin-bottom:8px;font-size:13px'>Son Aktiviteler ({len(events)} kayıt)</div>"
        f"<div style='display:flex;flex-direction:column;gap:6px;max-height:320px;overflow:auto'>{ev_rows}</div>"
    )
    return {
        "ok": True,
        "title": "📓 Aktivite Günlüğü & Hızlı Rapor",
        "stats": {
            "total": total,
            "completed": completed,
            "in_progress": in_prog,
            "completion_pct": comp_pct,
            "avg_rating": avg_rating,
            "event_count": len(events),
        },
        "events": events[:15],
        "report_html": report_html,
    }


def _route_clear(qs: dict[str, Any], body: dict[str, Any], ctx: Any) -> dict[str, Any]:
    fp = _events_file(ctx)
    if fp.is_file():
        fp.unlink()
    ctx.log("Aktivite günlüğü temizlendi.")
    return {"ok": True, "message": "Aktivite günlüğü temizlendi 🧹"}


def on_load(ctx: Any) -> None:
    ctx.register_hook("entry_created", _on_entry_created)
    ctx.register_hook("entry_updated", _on_entry_updated)
    ctx.register_hook("entry_deleted", _on_entry_deleted)
    ctx.register_hook("sync_completed", _on_sync_completed)

    ctx.register_route("GET", "/summary", _route_summary)
    ctx.register_route("POST", "/clear", _route_clear)

    ctx.add_action(
        "summary",
        "Aktivite Raporu",
        icon="📊",
        method="GET",
        endpoint="/summary",
        description="Kütüphane özetini ve son olayları göster",
    )
    ctx.add_action(
        "clear",
        "Günlüğü Temizle",
        icon="🧹",
        method="POST",
        endpoint="/clear",
        description="Kaydedilen olay geçmişini sıfırla",
    )
    ctx.log("Aktivite Günlüğü eklentisi hazır.")


def on_unload(ctx: Any) -> None:
    ctx.log("Aktivite Günlüğü eklentisi kapatıldı.")
