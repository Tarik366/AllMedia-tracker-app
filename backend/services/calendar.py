# -*- coding: utf-8 -*-
"""Yıllık GitHub tarzı aktivite ısı haritası, aylık takvim ve yaklaşan çıkışlar servisi."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from .. import config, db
from . import dramas as dramas_svc


def _compute_streaks(active_dates_iso: set[str], year: int) -> tuple[int, int]:
    """Verilen aktif gün setinden (güncel seri, en uzun seri) hesaplar."""
    if not active_dates_iso:
        return 0, 0
    parsed = sorted(date.fromisoformat(d) for d in active_dates_iso)
    longest = 1
    run = 1
    for i in range(1, len(parsed)):
        if (parsed[i] - parsed[i - 1]).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    today = date.today()
    if year != today.year:
        return 0, longest

    current = 0
    cursor = today
    if cursor.isoformat() not in active_dates_iso:
        cursor = today - timedelta(days=1)
    while cursor.isoformat() in active_dates_iso:
        current += 1
        cursor -= timedelta(days=1)
    return current, longest


def get_calendar_overview(year: int) -> dict[str, Any]:
    year = max(2000, min(2100, int(year)))
    y_prefix = f"{year:04d}-"
    today = date.today()
    today_iso = today.isoformat()

    activity_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    scheduled_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    drama_by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    upcoming_list: list[dict[str, Any]] = []

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            entries = [db.row_to_dict(r) for r in conn.execute("SELECT * FROM entries").fetchall()]
            ep_rows = conn.execute(
                """
                SELECT e.id, e.entry_id, e.season, e.episode_number, e.title AS ep_title,
                       e.rating, e.watched, e.air_date, e.updated_at,
                       m.title AS show_title, m.category AS show_category
                FROM episodes e
                JOIN entries m ON m.id = e.entry_id
                """
            ).fetchall()
            custom_events = [
                db.calendar_event_row_to_dict(r)
                for r in conn.execute("SELECT * FROM calendar_events ORDER BY event_date ASC, id ASC").fetchall()
            ]
            drama_ev_rows = conn.execute(
                """
                SELECT ev.id, ev.drama_id, ev.stage, ev.title AS ev_title, ev.event_date, ev.description,
                       d.title AS drama_title, d.status AS drama_status, d.severity AS drama_severity,
                       d.cover_url AS drama_cover, d.platform AS drama_platform
                FROM drama_events ev
                JOIN dramas d ON d.id = ev.drama_id
                WHERE ev.event_date != ''
                ORDER BY ev.event_date ASC, ev.id ASC
                """
            ).fetchall()
        finally:
            conn.close()

    entry_map = {e["id"]: e for e in entries}

    # 1. Media entries -> Activity (started / completed / youtube) & Planned Backlog schedule
    for e in entries:
        sd = e.get("start_date") or ""
        ed = e.get("end_date") or ""
        status = e.get("status")
        cat = e.get("category")

        if status == "planned":
            target_dt = sd or ed
            if target_dt:
                item = {
                    "source": "backlog",
                    "id": f"backlog_{e['id']}",
                    "entry_id": e["id"],
                    "title": e["title"],
                    "category": cat,
                    "event_date": target_dt,
                    "event_type": "planned",
                    "priority": e.get("priority") or "medium",
                    "cover_url": e.get("cover_url") or "",
                    "notes": e.get("notes") or "",
                }
                if target_dt.startswith(y_prefix):
                    scheduled_by_day[target_dt].append(item)
                if target_dt >= today_iso:
                    upcoming_list.append(item)
            continue

        # Rich activity recording for the selected year
        if ed and ed.startswith(y_prefix) and status == "completed":
            kind = "youtube" if cat == "youtube" else "completed"
            activity_by_day[ed].append(
                {
                    "type": kind,
                    "entry_id": e["id"],
                    "title": e["title"],
                    "category": cat,
                    "rating": e.get("rating") or 0,
                    "detail": "YouTube videosu izlendi" if cat == "youtube" else "Bitirildi",
                }
            )
        if sd and sd.startswith(y_prefix) and not (sd == ed and status == "completed"):
            activity_by_day[sd].append(
                {
                    "type": "started",
                    "entry_id": e["id"],
                    "title": e["title"],
                    "category": cat,
                    "rating": e.get("rating") or 0,
                    "detail": "Başlandı",
                }
            )

    # 2. Episodes -> Watched/Rated Activity + Air Date Schedule
    for r in ep_rows:
        if r["watched"] or (r["rating"] and float(r["rating"]) > 0):
            upd_day = str(r["updated_at"] or "")[:10]
            if upd_day.startswith(y_prefix):
                ep_code = f"S{r['season']}B{r['episode_number']}"
                activity_by_day[upd_day].append(
                    {
                        "type": "episode",
                        "entry_id": r["entry_id"],
                        "title": f"{r['show_title']} · {ep_code}",
                        "category": r["show_category"],
                        "rating": float(r["rating"] or 0),
                        "detail": r["ep_title"] or "Bölüm izlendi",
                    }
                )
        air = str(r["air_date"] or "")
        if air:
            ep_code = f"S{r['season']}B{r['episode_number']}"
            parent = entry_map.get(r["entry_id"], {})
            air_item = {
                "source": "episode_air",
                "id": f"epair_{r['id']}",
                "entry_id": r["entry_id"],
                "title": f"{r['show_title']} · {ep_code}" + (f" ({r['ep_title']})" if r["ep_title"] else ""),
                "category": r["show_category"],
                "event_date": air,
                "event_type": "episode_air",
                "priority": parent.get("priority") or "medium",
                "cover_url": parent.get("cover_url") or "",
                "notes": "",
            }
            if air.startswith(y_prefix):
                scheduled_by_day[air].append(air_item)
            if air >= today_iso:
                upcoming_list.append(air_item)

    # 3. Custom Release / Reminder Events
    for ev in custom_events:
        dt = ev["event_date"]
        linked = entry_map.get(ev["linked_entry_id"]) if ev["linked_entry_id"] else None
        sched_item = {
            "source": "custom",
            "id": ev["id"],
            "entry_id": ev["linked_entry_id"],
            "title": ev["title"],
            "category": ev["category"],
            "event_date": dt,
            "event_type": ev["event_type"],
            "priority": ev.get("priority") or "medium",
            "cover_url": ev.get("cover_url") or (linked.get("cover_url") if linked else "") or "",
            "notes": ev["notes"],
            "linked_entry_id": ev["linked_entry_id"],
        }
        if dt.startswith(y_prefix):
            scheduled_by_day[dt].append(sched_item)
        if dt >= today_iso:
            upcoming_list.append(sched_item)

    # 4. Drama & Scandal Timeline Events (distinct crimson indicator on calendar)
    for dr in drama_ev_rows:
        dt = str(dr["event_date"] or "")
        if not dt or not dt.startswith(y_prefix):
            continue
        st_meta = dramas_svc.STAGE_MAP.get(dr["stage"], dramas_svc.STAGE_MAP["side_dev"])
        drama_by_day[dt].append(
            {
                "event_id": int(dr["id"]),
                "drama_id": int(dr["drama_id"]),
                "drama_title": dr["drama_title"],
                "drama_status": dr["drama_status"] or "ongoing",
                "drama_severity": int(dr["drama_severity"] or 3),
                "drama_cover": dr["drama_cover"] or "",
                "drama_platform": dr["drama_platform"] or "youtube",
                "stage": dr["stage"],
                "stage_label": st_meta["label"],
                "stage_icon": st_meta["icon"],
                "stage_color": st_meta["color"],
                "title": dr["ev_title"],
                "description": (dr["description"] or "")[:200],
                "event_date": dt,
            }
        )

    # Build day summaries & stats
    day_counts = {d: len(evts) for d, evts in activity_by_day.items()}
    total_activities = sum(day_counts.values())
    active_days = len(day_counts)
    max_day = None
    if day_counts:
        best_d = max(day_counts.keys(), key=lambda d: (day_counts[d], d))
        max_day = {"date": best_d, "count": day_counts[best_d]}
    current_streak, longest_streak = _compute_streaks(set(day_counts.keys()), year)

    # Sort upcoming & add days_left countdown
    upcoming_list.sort(key=lambda x: (x["event_date"], 0 if x["source"] == "custom" else 1, x["title"]))
    for item in upcoming_list:
        try:
            delta = (date.fromisoformat(item["event_date"]) - today).days
        except ValueError:
            delta = 0
        item["days_left"] = delta

    return {
        "year": year,
        "today": today_iso,
        "activity_days": dict(activity_by_day),
        "scheduled_days": dict(scheduled_by_day),
        "drama_days": dict(drama_by_day),
        "upcoming": upcoming_list[:40],
        "stats": {
            "total_activities": total_activities,
            "active_days": active_days,
            "max_day": max_day,
            "current_streak": current_streak,
            "longest_streak": longest_streak,
            "drama_events_count": sum(len(v) for v in drama_by_day.values()),
        },
    }


def create_calendar_event(body: dict[str, Any]) -> dict[str, Any]:
    clean = db.sanitize_calendar_event_payload(body, partial=False)
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            cur = conn.execute(
                """
                INSERT INTO calendar_events (title, category, event_date, event_type, priority, cover_url, notes, linked_entry_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean["title"],
                    clean["category"],
                    clean["event_date"],
                    clean["event_type"],
                    clean["priority"],
                    clean["cover_url"],
                    clean["notes"],
                    clean.get("linked_entry_id"),
                    ts,
                    ts,
                ),
            )
            eid = cur.lastrowid
            conn.commit()
            row = conn.execute("SELECT * FROM calendar_events WHERE id = ?", (eid,)).fetchone()
        finally:
            conn.close()
    return db.calendar_event_row_to_dict(row)


def update_calendar_event(event_id: int, body: dict[str, Any]) -> dict[str, Any]:
    clean = db.sanitize_calendar_event_payload(body, partial=True)
    if not clean:
        raise ValueError("Güncellenecek alan yok.")
    clean["updated_at"] = db.now_iso()
    cols = ", ".join(f"{k} = ?" for k in clean.keys())
    vals = list(clean.values()) + [event_id]
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            if not conn.execute("SELECT id FROM calendar_events WHERE id = ?", (event_id,)).fetchone():
                raise FileNotFoundError()
            conn.execute(f"UPDATE calendar_events SET {cols} WHERE id = ?", vals)
            conn.commit()
            row = conn.execute("SELECT * FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        finally:
            conn.close()
    return db.calendar_event_row_to_dict(row)


def delete_calendar_event(event_id: int) -> None:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            conn.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
            conn.commit()
        finally:
            conn.close()


def promote_event_to_library(event_id: int, status: str = "in_progress") -> dict[str, Any]:
    if status not in config.VALID_STATUSES:
        status = "in_progress"
    ts = db.now_iso()
    today_iso = date.today().isoformat()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            ev = conn.execute("SELECT * FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
            if not ev:
                raise FileNotFoundError()
            if ev["linked_entry_id"]:
                existing = conn.execute("SELECT * FROM entries WHERE id = ?", (ev["linked_entry_id"],)).fetchone()
                if existing:
                    return {"entry": db.row_to_dict(existing), "event": db.calendar_event_row_to_dict(ev), "already_linked": True}

            cat = ev["category"] if ev["category"] in config.VALID_CATEGORIES else "game"
            ev_keys = set(ev.keys())
            ev_cover = (ev["cover_url"] or "") if "cover_url" in ev_keys else ""
            ev_prio = (ev["priority"] or "medium") if "priority" in ev_keys else "medium"
            ev_rel_dt = ev["event_date"] if (ev["event_type"] == "release") else ""
            cur = conn.execute(
                """
                INSERT INTO entries (
                    title, category, status, start_date, end_date,
                    progress_current, progress_total, progress_unit,
                    rating, platform_meta, notes, cover_url, favorite,
                    priority, release_date, created_at, updated_at
                ) VALUES (?, ?, ?, ?, '', 0, 0, ?, 0, '', ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    ev["title"],
                    cat,
                    status,
                    today_iso if status == "in_progress" else ev["event_date"],
                    config.default_unit_for_category(cat),
                    ev["notes"] or "",
                    ev_cover,
                    ev_prio,
                    ev_rel_dt,
                    ts,
                    ts,
                ),
            )
            new_entry_id = int(cur.lastrowid)
            conn.execute(
                "UPDATE calendar_events SET linked_entry_id = ?, updated_at = ? WHERE id = ?",
                (new_entry_id, ts, event_id),
            )
            conn.commit()
            entry_row = conn.execute("SELECT * FROM entries WHERE id = ?", (new_entry_id,)).fetchone()
            ev_row = conn.execute("SELECT * FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        finally:
            conn.close()
    return {"entry": db.row_to_dict(entry_row), "event": db.calendar_event_row_to_dict(ev_row), "already_linked": False}
