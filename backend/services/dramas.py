# -*- coding: utf-8 -*-
"""Drama & Skandal takip servisi: dosyalar, 7 aşamalı zaman çizelgesi, kanıt/kaynak yönetimi ve Markdown dışa aktarım."""

from __future__ import annotations

import json
import re
import sqlite3
import urllib.parse
from typing import Any

from .. import db, logger as app_logger

DRAMA_STATUSES: dict[str, dict[str, str]] = {
    "ongoing":   {"label": "Devam Ediyor", "icon": "🔥", "color": "#f97316"},
    "cooled":    {"label": "Duruldu",      "icon": "🧊", "color": "#38bdf8"},
    "resolved":  {"label": "Sonuçlandı",   "icon": "⚖️", "color": "#10b981"},
    "forgotten": {"label": "Unutuldu",     "icon": "💨", "color": "#94a3b8"},
}

DRAMA_PLATFORMS: dict[str, dict[str, str]] = {
    "youtube": {"label": "YouTube",       "icon": "▶️", "color": "#ef4444"},
    "twitch":  {"label": "Twitch / Kick", "icon": "🟣", "color": "#a855f7"},
    "gaming":  {"label": "Oyun Sektörü",  "icon": "🎮", "color": "#38bdf8"},
    "anime":   {"label": "Anime / Manga", "icon": "🌸", "color": "#ec4899"},
    "twitter": {"label": "X / Sosyal",    "icon": "💬", "color": "#60a5fa"},
    "tech":    {"label": "Teknoloji",     "icon": "💻", "color": "#14b8a6"},
    "music":   {"label": "Müzik / Sanat", "icon": "🎵", "color": "#f59e0b"},
    "general": {"label": "Genel",         "icon": "🌐", "color": "#94a3b8"},
}

DRAMA_STAGES: list[dict[str, Any]] = [
    {
        "id": "origin",
        "label": "Çıkış Noktası",
        "short": "Çıkış",
        "icon": "🔥",
        "color": "#f97316",
        "hint": "Olay ilk nerede, kimden, nasıl patladı?",
        "in_progress_bar": True,
    },
    {
        "id": "criticism",
        "label": "İlk Eleştiri Dalgası",
        "short": "Eleştiri",
        "icon": "💬",
        "color": "#f43f5e",
        "hint": "İlk tepkiler, linç/yorum dalgası, topluluk tepkisi",
        "in_progress_bar": True,
    },
    {
        "id": "news",
        "label": "Haber Dalgası",
        "short": "Haber",
        "icon": "📰",
        "color": "#eab308",
        "hint": "Olayın büyümesi, haber siteleri veya kanallara düşmesi",
        "in_progress_bar": True,
    },
    {
        "id": "response",
        "label": "Eleştirilere Cevap",
        "short": "Cevap",
        "icon": "🎙️",
        "color": "#a855f7",
        "hint": "Yalanlama, savunma, açıklama veya özür videosu",
        "in_progress_bar": True,
    },
    {
        "id": "status_update",
        "label": "Son Durum",
        "short": "Son Durum",
        "icon": "⏳",
        "color": "#38bdf8",
        "hint": "Olay sürerken gelinen güncel tablo",
        "in_progress_bar": True,
    },
    {
        "id": "conclusion",
        "label": "Sonuç",
        "short": "Sonuç",
        "icon": "⚖️",
        "color": "#10b981",
        "hint": "Tüm olay nasıl kapandı? (Dava, geri adım, unutulma vb.)",
        "in_progress_bar": True,
    },
    {
        "id": "side_dev",
        "label": "Ek Gelişme",
        "short": "Ek Gelişme",
        "icon": "📌",
        "color": "#94a3b8",
        "hint": "Araya giren yan olaylar",
        "in_progress_bar": False,
    },
]

STAGE_MAP: dict[str, dict[str, Any]] = {s["id"]: s for s in DRAMA_STAGES}
VALID_STAGES: set[str] = set(STAGE_MAP.keys())
VALID_STATUSES: set[str] = set(DRAMA_STATUSES.keys())
SEVERITY_LABELS: dict[int, str] = {
    1: "Hafif Tartışma",
    2: "Dikkat Çeken",
    3: "Büyük Drama",
    4: "Ağır Skandal",
    5: "Tarihi Kaos",
}


def _clean_http_url(raw: Any, max_len: int = 1200) -> str:
    s = str(raw or "").strip()[:max_len]
    if not s:
        return ""
    parsed = urllib.parse.urlparse(s)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return s


def _clean_media_url(raw: Any, max_len: int = 1200) -> str:
    s = str(raw or "").strip()[:max_len]
    if not s:
        return ""
    if s.startswith("/api/covers/") or s.startswith("/api/gifs/file/"):
        return s
    return _clean_http_url(s, max_len=max_len)


def sanitize_sources(raw: Any) -> list[dict[str, str]]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw[:30]:
        if isinstance(item, str):
            url = _clean_http_url(item)
            if url:
                out.append({"label": "", "url": url})
        elif isinstance(item, dict):
            url = _clean_http_url(item.get("url"))
            if not url:
                continue
            label = str(item.get("label") or "").strip()[:120]
            out.append({"label": label, "url": url})
    return out


def sanitize_screenshots(raw: Any) -> list[dict[str, str]]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw[:24]:
        if isinstance(item, str):
            url = _clean_media_url(item)
            if url:
                out.append({"url": url, "caption": ""})
        elif isinstance(item, dict):
            url = _clean_media_url(item.get("url"))
            if not url:
                continue
            caption = str(item.get("caption") or "").strip()[:200]
            out.append({"url": url, "caption": caption})
    return out


def sanitize_drama_payload(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Geçersiz veri formatı.")
    out: dict[str, Any] = {}

    if not partial or "title" in data:
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValueError("Drama / Skandal başlığı boş bırakılamaz.")
        out["title"] = title[:200]

    if not partial or "summary" in data:
        out["summary"] = str(data.get("summary") or "").strip()[:4000]

    if not partial or "platform" in data:
        plat = str(data.get("platform") or "youtube").strip().lower()[:40]
        if plat not in DRAMA_PLATFORMS:
            plat = plat if re.fullmatch(r"[a-z0-9_-]{1,32}", plat) else "general"
        out["platform"] = plat

    if not partial or "parties" in data:
        raw_parties = data.get("parties") or ""
        if isinstance(raw_parties, list):
            raw_parties = ", ".join(str(x).strip() for x in raw_parties if str(x).strip())
        out["parties"] = str(raw_parties).strip()[:500]

    if not partial or "status" in data:
        st = str(data.get("status") or "ongoing").strip().lower()
        out["status"] = st if st in VALID_STATUSES else "ongoing"

    if not partial or "severity" in data:
        try:
            sev = int(data.get("severity", 3))
        except (TypeError, ValueError):
            sev = 3
        out["severity"] = max(1, min(5, sev))

    if not partial or "start_date" in data:
        out["start_date"] = db.parse_flexible_date(data.get("start_date"))

    if not partial or "end_date" in data:
        out["end_date"] = db.parse_flexible_date(data.get("end_date"))

    if not partial or "cover_url" in data:
        out["cover_url"] = _clean_media_url(data.get("cover_url"))

    if not partial or "tags" in data:
        raw_tags = data.get("tags") or ""
        if isinstance(raw_tags, list):
            raw_tags = ", ".join(str(x).strip() for x in raw_tags if str(x).strip())
        out["tags"] = str(raw_tags).strip()[:300]

    if not partial or "favorite" in data:
        out["favorite"] = 1 if data.get("favorite") else 0

    return out


def sanitize_drama_event_payload(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Geçersiz olay verisi.")
    out: dict[str, Any] = {}

    if not partial or "stage" in data:
        stage = str(data.get("stage") or "origin").strip().lower()
        if stage not in VALID_STAGES:
            raise ValueError(f"Geçersiz olay aşaması: {stage}")
        out["stage"] = stage

    if not partial or "title" in data:
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValueError("Gelişme başlığı boş bırakılamaz.")
        out["title"] = title[:200]

    if not partial or "event_date" in data:
        out["event_date"] = db.parse_flexible_date(data.get("event_date"))

    if not partial or "description" in data:
        out["description"] = str(data.get("description") or "").strip()[:6000]

    if not partial or "sources" in data or "sources_json" in data:
        raw_src = data.get("sources") if "sources" in data else data.get("sources_json")
        out["sources"] = sanitize_sources(raw_src)

    if not partial or "screenshots" in data or "screenshots_json" in data:
        raw_ss = data.get("screenshots") if "screenshots" in data else data.get("screenshots_json")
        out["screenshots"] = sanitize_screenshots(raw_ss)

    if not partial or "related_entry_id" in data:
        rid = data.get("related_entry_id")
        if rid is None or rid == "" or rid == 0:
            out["related_entry_id"] = None
        else:
            try:
                val = int(rid)
                out["related_entry_id"] = val if val > 0 else None
            except (TypeError, ValueError):
                out["related_entry_id"] = None

    if not partial or "sort_order" in data:
        try:
            out["sort_order"] = max(-10000, min(10000, int(data.get("sort_order") or 0)))
        except (TypeError, ValueError):
            out["sort_order"] = 0

    return out


def drama_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "summary": row["summary"] or "",
        "platform": row["platform"] or "youtube",
        "parties": row["parties"] or "",
        "status": row["status"] or "ongoing",
        "severity": int(row["severity"] or 3),
        "start_date": row["start_date"] or "",
        "end_date": row["end_date"] or "",
        "cover_url": row["cover_url"] or "",
        "tags": row["tags"] or "",
        "favorite": bool(row["favorite"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def drama_event_row_to_dict(row: sqlite3.Row, related_entry: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        sources = json.loads(row["sources_json"] or "[]")
        if not isinstance(sources, list):
            sources = []
    except Exception:
        sources = []
    try:
        screenshots = json.loads(row["screenshots_json"] or "[]")
        if not isinstance(screenshots, list):
            screenshots = []
    except Exception:
        screenshots = []

    st_meta = STAGE_MAP.get(row["stage"], STAGE_MAP["side_dev"])
    return {
        "id": row["id"],
        "drama_id": row["drama_id"],
        "stage": row["stage"],
        "stage_label": st_meta["label"],
        "stage_icon": st_meta["icon"],
        "stage_color": st_meta["color"],
        "title": row["title"],
        "event_date": row["event_date"] or "",
        "description": row["description"] or "",
        "sources": sources,
        "screenshots": screenshots,
        "related_entry_id": row["related_entry_id"],
        "related_entry": related_entry,
        "sort_order": int(row["sort_order"] or 0),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _fetch_related_entries_map(conn: sqlite3.Connection, entry_ids: set[int]) -> dict[int, dict[str, Any]]:
    if not entry_ids:
        return {}
    placeholders = ",".join("?" for _ in entry_ids)
    rows = conn.execute(
        f"SELECT id, title, category, cover_url, source_url, platform_meta, rating, status FROM entries WHERE id IN ({placeholders})",
        tuple(entry_ids),
    ).fetchall()
    return {
        int(r["id"]): {
            "id": int(r["id"]),
            "title": r["title"],
            "category": r["category"],
            "cover_url": r["cover_url"] or "",
            "source_url": r["source_url"] or "",
            "platform_meta": r["platform_meta"] or "",
            "rating": float(r["rating"] or 0),
            "status": r["status"] or "",
        }
        for r in rows
    }


def _compute_stage_summary(events: list[dict[str, Any]]) -> tuple[dict[str, int], dict[str, Any] | None]:
    counts: dict[str, int] = {s["id"]: 0 for s in DRAMA_STAGES}
    conclusions: list[dict[str, Any]] = []
    for ev in events:
        st = ev.get("stage", "side_dev")
        counts[st] = counts.get(st, 0) + 1
        if st == "conclusion":
            conclusions.append(ev)
    latest_conclusion = None
    if conclusions:
        # En güncel sonuç: tarih + id sıralamasına göre en sonuncu
        conclusions.sort(key=lambda e: (e.get("event_date") or "", int(e.get("id") or 0)))
        latest_conclusion = conclusions[-1]
    return counts, latest_conclusion


def list_dramas() -> list[dict[str, Any]]:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            d_rows = conn.execute("SELECT * FROM dramas ORDER BY favorite DESC, updated_at DESC, id DESC").fetchall()
            e_rows = conn.execute(
                """
                SELECT * FROM drama_events
                ORDER BY CASE WHEN event_date = '' THEN 1 ELSE 0 END ASC,
                         event_date ASC, sort_order ASC, id ASC
                """
            ).fetchall()
        finally:
            conn.close()

    by_drama: dict[int, list[dict[str, Any]]] = {}
    for er in e_rows:
        ev = drama_event_row_to_dict(er)
        by_drama.setdefault(int(er["drama_id"]), []).append(ev)

    result: list[dict[str, Any]] = []
    for dr in d_rows:
        d = drama_row_to_dict(dr)
        evs = by_drama.get(d["id"], [])
        stage_counts, latest_conclusion = _compute_stage_summary(evs)
        dated = [e["event_date"] for e in evs if e.get("event_date")]
        d["event_count"] = len(evs)
        d["stage_counts"] = stage_counts
        d["filled_core_stages"] = sum(
            1 for s in DRAMA_STAGES if s["in_progress_bar"] and stage_counts.get(s["id"], 0) > 0
        )
        d["latest_event_date"] = max(dated) if dated else (d["end_date"] or d["start_date"])
        d["latest_conclusion"] = (
            {
                "id": latest_conclusion["id"],
                "title": latest_conclusion["title"],
                "event_date": latest_conclusion["event_date"],
                "description": latest_conclusion["description"],
            }
            if latest_conclusion
            else None
        )
        result.append(d)
    return result


def get_drama_detail(drama_id: int) -> dict[str, Any]:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            d_row = conn.execute("SELECT * FROM dramas WHERE id = ?", (drama_id,)).fetchone()
            if not d_row:
                raise FileNotFoundError("Drama dosyası bulunamadı.")
            e_rows = conn.execute(
                """
                SELECT * FROM drama_events
                WHERE drama_id = ?
                ORDER BY CASE WHEN event_date = '' THEN 1 ELSE 0 END ASC,
                         event_date ASC, sort_order ASC, id ASC
                """,
                (drama_id,),
            ).fetchall()
            rel_ids = {int(r["related_entry_id"]) for r in e_rows if r["related_entry_id"] is not None}
            rel_map = _fetch_related_entries_map(conn, rel_ids)
        finally:
            conn.close()

    drama = drama_row_to_dict(d_row)
    events = [
        drama_event_row_to_dict(r, related_entry=rel_map.get(int(r["related_entry_id"])) if r["related_entry_id"] else None)
        for r in e_rows
    ]
    stage_counts, latest_conclusion = _compute_stage_summary(events)
    drama["event_count"] = len(events)
    drama["stage_counts"] = stage_counts
    drama["filled_core_stages"] = sum(
        1 for s in DRAMA_STAGES if s["in_progress_bar"] and stage_counts.get(s["id"], 0) > 0
    )
    drama["latest_conclusion"] = latest_conclusion
    return {
        "drama": drama,
        "events": events,
        "stage_counts": stage_counts,
        "latest_conclusion": latest_conclusion,
    }


def create_drama(body: dict[str, Any]) -> dict[str, Any]:
    clean = sanitize_drama_payload(body, partial=False)
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            cur = conn.execute(
                """
                INSERT INTO dramas (
                    title, summary, platform, parties, status, severity,
                    start_date, end_date, cover_url, tags, favorite, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean["title"],
                    clean["summary"],
                    clean["platform"],
                    clean["parties"],
                    clean["status"],
                    clean["severity"],
                    clean["start_date"],
                    clean["end_date"],
                    clean["cover_url"],
                    clean["tags"],
                    clean["favorite"],
                    ts,
                    ts,
                ),
            )
            did = int(cur.lastrowid)
            conn.commit()
            row = conn.execute("SELECT * FROM dramas WHERE id = ?", (did,)).fetchone()
        finally:
            conn.close()
    app_logger.info("dramas", f"Drama dosyası oluşturuldu (#{did}): {clean['title']}")
    d = drama_row_to_dict(row)
    d["event_count"] = 0
    d["stage_counts"] = {s["id"]: 0 for s in DRAMA_STAGES}
    d["filled_core_stages"] = 0
    d["latest_conclusion"] = None
    return d


def update_drama(drama_id: int, body: dict[str, Any]) -> dict[str, Any]:
    clean = sanitize_drama_payload(body, partial=True)
    if not clean:
        raise ValueError("Güncellenecek alan bulunamadı.")
    clean["updated_at"] = db.now_iso()
    cols = ", ".join(f"{k} = ?" for k in clean.keys())
    vals = list(clean.values()) + [drama_id]
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            exists = conn.execute("SELECT id FROM dramas WHERE id = ?", (drama_id,)).fetchone()
            if not exists:
                raise FileNotFoundError("Drama dosyası bulunamadı.")
            conn.execute(f"UPDATE dramas SET {cols} WHERE id = ?", vals)
            conn.commit()
        finally:
            conn.close()
    return get_drama_detail(drama_id)["drama"]


def delete_drama(drama_id: int) -> None:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            cur = conn.execute("DELETE FROM dramas WHERE id = ?", (drama_id,))
            conn.commit()
            if cur.rowcount == 0:
                raise FileNotFoundError("Drama dosyası bulunamadı.")
        finally:
            conn.close()
    app_logger.info("dramas", f"Drama dosyası silindi (#{drama_id})")


def create_drama_event(drama_id: int, body: dict[str, Any]) -> dict[str, Any]:
    clean = sanitize_drama_event_payload(body, partial=False)
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            d_row = conn.execute("SELECT * FROM dramas WHERE id = ?", (drama_id,)).fetchone()
            if not d_row:
                raise FileNotFoundError("Drama dosyası bulunamadı.")
            rel_id = clean.get("related_entry_id")
            if rel_id is not None:
                ent = conn.execute("SELECT id FROM entries WHERE id = ?", (rel_id,)).fetchone()
                if not ent:
                    rel_id = None
            cur = conn.execute(
                """
                INSERT INTO drama_events (
                    drama_id, stage, title, event_date, description,
                    sources_json, screenshots_json, related_entry_id, sort_order,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    drama_id,
                    clean["stage"],
                    clean["title"],
                    clean["event_date"],
                    clean["description"],
                    json.dumps(clean["sources"], ensure_ascii=False),
                    json.dumps(clean["screenshots"], ensure_ascii=False),
                    rel_id,
                    clean["sort_order"],
                    ts,
                    ts,
                ),
            )
            eid = int(cur.lastrowid)

            # Akıllı tarih güncellemesi: dosyanın başlangıç/bitiş tarihi boşsa olay tarihinden doldur
            updates: dict[str, Any] = {"updated_at": ts}
            if clean["event_date"]:
                if not (d_row["start_date"] or ""):
                    updates["start_date"] = clean["event_date"]
                if clean["stage"] == "conclusion" and not (d_row["end_date"] or ""):
                    updates["end_date"] = clean["event_date"]
            set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(f"UPDATE dramas SET {set_sql} WHERE id = ?", list(updates.values()) + [drama_id])

            conn.commit()
            ev_row = conn.execute("SELECT * FROM drama_events WHERE id = ?", (eid,)).fetchone()
            rel_map = _fetch_related_entries_map(conn, {rel_id} if rel_id else set())
        finally:
            conn.close()
    return drama_event_row_to_dict(ev_row, related_entry=rel_map.get(rel_id) if rel_id else None)


def update_drama_event(event_id: int, body: dict[str, Any]) -> dict[str, Any]:
    clean = sanitize_drama_event_payload(body, partial=True)
    if not clean:
        raise ValueError("Güncellenecek alan bulunamadı.")
    ts = db.now_iso()
    db_fields: dict[str, Any] = {"updated_at": ts}
    for k, v in clean.items():
        if k == "sources":
            db_fields["sources_json"] = json.dumps(v, ensure_ascii=False)
        elif k == "screenshots":
            db_fields["screenshots_json"] = json.dumps(v, ensure_ascii=False)
        else:
            db_fields[k] = v

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            existing = conn.execute("SELECT * FROM drama_events WHERE id = ?", (event_id,)).fetchone()
            if not existing:
                raise FileNotFoundError("Drama gelişmesi bulunamadı.")
            if "related_entry_id" in db_fields and db_fields["related_entry_id"] is not None:
                ent = conn.execute("SELECT id FROM entries WHERE id = ?", (db_fields["related_entry_id"],)).fetchone()
                if not ent:
                    db_fields["related_entry_id"] = None
            set_sql = ", ".join(f"{k} = ?" for k in db_fields.keys())
            conn.execute(f"UPDATE drama_events SET {set_sql} WHERE id = ?", list(db_fields.values()) + [event_id])
            conn.execute("UPDATE dramas SET updated_at = ? WHERE id = ?", (ts, existing["drama_id"]))
            conn.commit()
            ev_row = conn.execute("SELECT * FROM drama_events WHERE id = ?", (event_id,)).fetchone()
            rid = ev_row["related_entry_id"]
            rel_map = _fetch_related_entries_map(conn, {int(rid)} if rid else set())
        finally:
            conn.close()
    return drama_event_row_to_dict(ev_row, related_entry=rel_map.get(int(rid)) if rid else None)


def delete_drama_event(event_id: int) -> None:
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            existing = conn.execute("SELECT drama_id FROM drama_events WHERE id = ?", (event_id,)).fetchone()
            if not existing:
                raise FileNotFoundError("Drama gelişmesi bulunamadı.")
            conn.execute("DELETE FROM drama_events WHERE id = ?", (event_id,))
            conn.execute("UPDATE dramas SET updated_at = ? WHERE id = ?", (ts, existing["drama_id"]))
            conn.commit()
        finally:
            conn.close()


def export_drama_markdown(drama_id: int) -> dict[str, str]:
    detail = get_drama_detail(drama_id)
    d = detail["drama"]
    events = detail["events"]
    st_meta = DRAMA_STATUSES.get(d["status"], DRAMA_STATUSES["ongoing"])
    pl_meta = DRAMA_PLATFORMS.get(d["platform"], {"label": d["platform"], "icon": "🌐"})
    sev = int(d["severity"] or 3)
    flames = "🔥" * sev

    lines: list[str] = [
        f"# 🔥 {d['title']}",
        "",
        f"- **Durum:** {st_meta['icon']} {st_meta['label']}",
        f"- **Şiddet / Kaos:** {flames} ({sev}/5 — {SEVERITY_LABELS.get(sev, '')})",
        f"- **Platform:** {pl_meta['icon']} {pl_meta['label']}",
    ]
    if d.get("parties"):
        lines.append(f"- **Taraflar:** {d['parties']}")
    if d.get("start_date") or d.get("end_date"):
        date_span = f"{d.get('start_date') or '?'} → {d.get('end_date') or 'Devam ediyor'}"
        lines.append(f"- **Tarih Aralığı:** {date_span}")
    if d.get("tags"):
        lines.append(f"- **Etiketler:** {d['tags']}")
    lines.append("")

    if d.get("summary"):
        lines.append("## Özet")
        lines.append(d["summary"])
        lines.append("")

    # 6-stage progress checklist
    sc = detail["stage_counts"]
    lines.append("## Aşama İlerlemesi")
    stage_bits = []
    for st in DRAMA_STAGES:
        if not st["in_progress_bar"]:
            continue
        cnt = sc.get(st["id"], 0)
        mark = "✅" if cnt > 0 else "⬜"
        stage_bits.append(f"{mark} {st['icon']} {st['short']} ({cnt})")
    lines.append(" → ".join(stage_bits))
    lines.append("")

    # Highlighted conclusion
    conc = detail.get("latest_conclusion")
    if conc:
        lines.append("## ⚖️ Olay Nasıl Sonuçlandı?")
        c_head = f"**{conc['title']}**" + (f" ({conc['event_date']})" if conc.get("event_date") else "")
        lines.append(f"> {c_head}")
        if conc.get("description"):
            for desc_line in conc["description"].splitlines():
                lines.append(f"> {desc_line}")
        lines.append("")

    lines.append(f"## Zaman Çizelgesi ({len(events)} Gelişme)")
    lines.append("")
    if not events:
        lines.append("_Henüz olay adımı eklenmemiş._")
    else:
        for idx, ev in enumerate(events, 1):
            dt_str = f" — `{ev['event_date']}`" if ev.get("event_date") else ""
            lines.append(f"### {idx}. {ev['stage_icon']} [{ev['stage_label']}] {ev['title']}{dt_str}")
            if ev.get("description"):
                lines.append(ev["description"])
            rel = ev.get("related_entry")
            if rel:
                rel_line = f"- **Bağlı Kayıt:** {rel['title']} (`{rel['category']}`)"
                if rel.get("source_url"):
                    rel_line += f" — {rel['source_url']}"
                lines.append(rel_line)
            if ev.get("sources"):
                lines.append("- **Kaynaklar:**")
                for src in ev["sources"]:
                    lbl = src.get("label") or src.get("url")
                    lines.append(f"  - [{lbl}]({src['url']})")
            if ev.get("screenshots"):
                lines.append(f"- **Ekran Görüntüleri:** {len(ev['screenshots'])} görsel eklendi")
            lines.append("")

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", d["title"].lower()).strip("-")[:50] or f"drama-{d['id']}"
    return {
        "filename": f"drama-{slug}.md",
        "markdown": "\n".join(lines).strip() + "\n",
    }
