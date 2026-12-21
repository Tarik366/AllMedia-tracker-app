# -*- coding: utf-8 -*-
"""MyAnimeList (API Key gerektirmeden) XML/.xml.gz ve Public liste senkronizasyon servisi."""

from __future__ import annotations

import gzip
import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any

from .. import db, media_utils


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
        "on hold": "on_hold",
        "4": "dropped",
        "dropped": "dropped",
        "6": "planned",
        "plan to watch": "planned",
        "plan to read": "planned",
    }.get(s, "planned")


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
                    "Gizli listeler için MAL Export (.xml.gz) yüklemeyi kullanabilirsin."
                ) from exc
            raise ValueError(f"MyAnimeList geçici hata verdi (HTTP {exc.code}).") from exc

        try:
            batch = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise ValueError("MyAnimeList beklenmeyen bir yanıt döndürdü.") from exc

        if not isinstance(batch, list):
            if isinstance(batch, dict) and batch.get("errors"):
                raise ValueError("MAL listesi gizli (Private) veya erişilemiyor. .xml.gz aktarımını deneyebilirsin.")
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


def sync_external_items(items: list[dict[str, Any]], mode: str = "smart") -> dict[str, int]:
    ts = db.now_iso()
    added = updated = skipped = 0

    with db.DB_LOCK:
        conn = db.get_db()
        try:
            existing_rows = conn.execute(
                "SELECT id, title, category, external_id, notes, cover_url, start_date, end_date, rating, progress_total, platform_meta FROM entries"
            ).fetchall()

            by_ext_id: dict[str, sqlite3.Row] = {}
            by_cat_title: dict[tuple[str, str], sqlite3.Row] = {}
            for r in existing_rows:
                ext = (r["external_id"] or "").strip()
                if ext:
                    by_ext_id[ext] = r
                by_cat_title[(r["category"], db.norm_title_key(r["title"]))] = r

            for raw_item in items:
                try:
                    clean = db.sanitize_entry_payload(raw_item, partial=False)
                except ValueError:
                    skipped += 1
                    continue
                ext_id = clean.get("external_id", "")
                match = by_ext_id.get(ext_id) if ext_id else None
                if match is None:
                    match = by_cat_title.get((clean["category"], db.norm_title_key(clean["title"])))

                if match is None:
                    cur = conn.execute(
                        """
                        INSERT INTO entries (
                            title, category, status, start_date, end_date,
                            progress_current, progress_total, progress_unit,
                            rating, platform_meta, notes, cover_url, favorite,
                            external_id, source_url, tags, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                            ts,
                            ts,
                        ),
                    )
                    new_row = conn.execute(
                        "SELECT id, title, category, external_id, notes, cover_url, start_date, end_date, rating, progress_total, platform_meta FROM entries WHERE id = ?",
                        (cur.lastrowid,),
                    ).fetchone()
                    if ext_id:
                        by_ext_id[ext_id] = new_row
                    by_cat_title[(clean["category"], db.norm_title_key(clean["title"]))] = new_row
                    added += 1
                else:
                    if mode == "add_only":
                        skipped += 1
                        continue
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
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            clean["status"],
                            clean["start_date"] or match["start_date"] or "",
                            clean["end_date"] or match["end_date"] or "",
                            clean["progress_current"],
                            clean["progress_total"] if clean["progress_total"] > 0 else (match["progress_total"] or 0),
                            clean["rating"] if clean["rating"] > 0 else (match["rating"] or 0),
                            match["platform_meta"] or clean["platform_meta"],
                            match["notes"] or clean["notes"],
                            match["cover_url"] or clean["cover_url"],
                            ext_id or (match["external_id"] or ""),
                            ts,
                            match["id"],
                        ),
                    )
                    updated += 1

            conn.commit()
        finally:
            conn.close()

    return {"added": added, "updated": updated, "skipped": skipped, "total": len(items)}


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


def get_mal_status() -> dict[str, Any]:
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            row = conn.execute("SELECT value_json FROM settings WHERE setting_key = 'mal_sync'").fetchone()
            meta = json.loads(row["value_json"]) if row else {}
            linked = conn.execute("SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%'").fetchone()[0]
            missing_covers = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE external_id LIKE 'mal:%' AND (cover_url IS NULL OR cover_url = '')"
            ).fetchone()[0]
        finally:
            conn.close()
    return {
        "username": meta.get("username", ""),
        "last_sync": meta.get("last_sync", ""),
        "last_source": meta.get("last_source", ""),
        "linked_count": int(linked),
        "missing_covers": int(missing_covers),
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
                    cover = media_utils.cache_remote_cover(cover)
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
