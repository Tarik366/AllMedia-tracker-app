# -*- coding: utf-8 -*-
"""Bölüm puanlama, ısı haritası istatistikleri ve TVMaze/AniList/Jikan/TMDB çekici."""

from __future__ import annotations

import concurrent.futures
import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .. import db, media_utils


def _fetch_tvmaze_episodes(query: str, timeout: float = 12.0) -> list[dict[str, Any]]:
    encoded = urllib.parse.quote(query)
    eps: list[dict[str, Any]] = []
    try:
        raw, _ = media_utils.fetch_url_bytes(
            f"https://api.tvmaze.com/singlesearch/shows?q={encoded}&embed=episodes",
            timeout=timeout,
        )
        data = json.loads(raw.decode("utf-8", errors="replace"))
        eps = (data.get("_embedded") or {}).get("episodes") or []
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raw_s, _ = media_utils.fetch_url_bytes(f"https://api.tvmaze.com/search/shows?q={encoded}", timeout=timeout)
            hits = json.loads(raw_s.decode("utf-8", errors="replace"))
            if hits and isinstance(hits, list):
                show_id = (hits[0].get("show") or {}).get("id")
                if show_id:
                    raw_e, _ = media_utils.fetch_url_bytes(f"https://api.tvmaze.com/shows/{show_id}/episodes", timeout=timeout)
                    eps = json.loads(raw_e.decode("utf-8", errors="replace")) or []
        else:
            raise

    out: list[dict[str, Any]] = []
    for ep in eps:
        season = int(ep.get("season") or 1)
        number = ep.get("number")
        if number is None:
            continue
        try:
            rt = max(0, int(ep.get("runtime") or 0))
        except (TypeError, ValueError):
            rt = 0
        out.append(
            {
                "season": max(1, season),
                "episode_number": max(1, int(number)),
                "title": str(ep.get("name") or "").strip()[:160],
                "air_date": db.parse_flexible_date(ep.get("airdate")),
                "runtime": rt,
                "is_filler": False,
                "is_recap": False,
            }
        )
    return out


def _fetch_tmdb_json(path: str, api_key: str, params: dict[str, str] | None = None, timeout: float = 9.0) -> dict[str, Any]:
    key = api_key.strip()
    q = dict(params or {})
    headers = {"Accept": "application/json", "User-Agent": media_utils.USER_AGENT}
    if len(key) > 60 and "." in key:
        headers["Authorization"] = f"Bearer {key}"
    else:
        q["api_key"] = key
    url = f"https://api.themoviedb.org/3{path}?{urllib.parse.urlencode(q)}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(8 * 1024 * 1024).decode("utf-8", errors="replace"))


def _fetch_tmdb_episodes(title: str, api_key: str, language: str = "tr-TR") -> list[dict[str, Any]]:
    if not api_key.strip():
        return []
    search = _fetch_tmdb_json("/search/tv", api_key, {"query": title, "language": language})
    results = search.get("results") or []
    if not results:
        return []
    tv_id = results[0].get("id")
    if not tv_id:
        return []

    details = _fetch_tmdb_json(f"/tv/{tv_id}", api_key, {"language": language})
    default_rt = 0
    ep_run = details.get("episode_run_time") or []
    if ep_run and isinstance(ep_run, list):
        try:
            default_rt = max(0, int(ep_run[0]))
        except (TypeError, ValueError):
            default_rt = 0

    seasons = [
        int(s["season_number"])
        for s in (details.get("seasons") or [])
        if isinstance(s.get("season_number"), int) and s["season_number"] >= 1
    ][:20]
    if not seasons:
        return []

    def _load_season(s_num: int) -> list[dict[str, Any]]:
        try:
            sdata = _fetch_tmdb_json(f"/tv/{tv_id}/season/{s_num}", api_key, {"language": language})
            rows: list[dict[str, Any]] = []
            for ep in sdata.get("episodes") or []:
                num = ep.get("episode_number")
                if not isinstance(num, int) or num <= 0:
                    continue
                try:
                    rt_int = max(0, int(ep.get("runtime") or default_rt or 0))
                except (TypeError, ValueError):
                    rt_int = default_rt
                rows.append(
                    {
                        "season": s_num,
                        "episode_number": num,
                        "title": str(ep.get("name") or "").strip()[:160],
                        "air_date": db.parse_flexible_date(ep.get("air_date")),
                        "runtime": rt_int,
                        "is_filler": False,
                        "is_recap": False,
                    }
                )
            return rows
        except Exception:
            return []

    out: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(seasons))) as pool:
        for batch in pool.map(_load_season, seasons):
            out.extend(batch)
    return out


def _fetch_anilist_episodes(title: str, mal_id: str = "") -> list[dict[str, Any]]:
    if mal_id and mal_id.isdigit():
        gql = """
        query ($idMal: Int) {
          Media(idMal: $idMal, type: ANIME) {
            episodes
            duration
            nextAiringEpisode { episode }
            streamingEpisodes { title }
          }
        }
        """
        variables: dict[str, Any] = {"idMal": int(mal_id)}
    else:
        gql = """
        query ($search: String) {
          Media(search: $search, type: ANIME) {
            episodes
            duration
            nextAiringEpisode { episode }
            streamingEpisodes { title }
          }
        }
        """
        variables = {"search": title}

    res = media_utils.post_json_url("https://graphql.anilist.co", {"query": gql, "variables": variables}, timeout=8.0)
    media = (res.get("data") or {}).get("Media")
    if not media:
        return []

    ep_titles: dict[int, str] = {}
    for idx, se in enumerate(media.get("streamingEpisodes") or [], start=1):
        raw_t = str((se or {}).get("title") or "").strip()
        m = re.match(r"^(?:Episode|Ep\.?)\s*(\d+)\s*[-:–—]?\s*(.*)$", raw_t, flags=re.I)
        if m:
            num = int(m.group(1))
            if num > 0:
                ep_titles[num] = m.group(2).strip()[:160]
        elif raw_t:
            ep_titles[idx] = raw_t[:160]

    total = int(media.get("episodes") or 0)
    duration = max(0, int(media.get("duration") or 0))
    next_ep = (media.get("nextAiringEpisode") or {}).get("episode")
    if total <= 0 and isinstance(next_ep, int) and next_ep > 1:
        total = next_ep - 1
    if ep_titles:
        total = max(total, max(ep_titles.keys()))
    if total <= 0:
        return []

    return [
        {
            "season": 1,
            "episode_number": n,
            "title": ep_titles.get(n, ""),
            "air_date": "",
            "runtime": duration,
            "is_filler": False,
            "is_recap": False,
        }
        for n in range(1, min(total, 500) + 1)
    ]


def _fetch_jikan_episodes(title: str, mal_id: str = "") -> list[dict[str, Any]]:
    encoded = urllib.parse.quote(title)
    known_total = 0
    known_rt = 0
    if not mal_id:
        raw_s, _ = media_utils.fetch_url_bytes(
            f"https://api.jikan.moe/v4/anime?q={encoded}&limit=1&sfw=false",
            timeout=13.0,
        )
        sdata = json.loads(raw_s.decode("utf-8", errors="replace")).get("data") or []
        if not sdata:
            return []
        mal_id = str(sdata[0].get("mal_id") or "")
        known_total = int(sdata[0].get("episodes") or 0)
        m_rt = re.search(r"(\d+)\s*min", str(sdata[0].get("duration") or ""), flags=re.I)
        known_rt = int(m_rt.group(1)) if m_rt else 0
    if not mal_id:
        return []

    out: list[dict[str, Any]] = []
    for page in range(1, 6):
        raw_e, _ = media_utils.fetch_url_bytes(
            f"https://api.jikan.moe/v4/anime/{mal_id}/episodes?page={page}",
            timeout=13.0,
        )
        payload = json.loads(raw_e.decode("utf-8", errors="replace"))
        batch = payload.get("data") or []
        for ep in batch:
            num = ep.get("mal_id")
            if not isinstance(num, int) or num <= 0:
                continue
            out.append(
                {
                    "season": 1,
                    "episode_number": num,
                    "title": str(ep.get("title") or ep.get("title_romanji") or "").strip()[:160],
                    "air_date": db.parse_flexible_date(str(ep.get("aired") or "")[:10]),
                    "runtime": known_rt,
                    "is_filler": bool(ep.get("filler")),
                    "is_recap": bool(ep.get("recap")),
                }
            )
        has_next = bool((payload.get("pagination") or {}).get("has_next_page"))
        if not has_next or not batch:
            break
        time.sleep(0.35)

    if not out and known_total > 0:
        out = [
            {
                "season": 1,
                "episode_number": n,
                "title": "",
                "air_date": "",
                "runtime": known_rt,
                "is_filler": False,
                "is_recap": False,
            }
            for n in range(1, min(known_total, 500) + 1)
        ]
    return out


def fetch_online_episodes(
    category: str,
    title: str,
    external_id: str = "",
    tmdb_api_key: str = "",
    tmdb_language: str = "tr-TR",
    source: str = "auto",
) -> tuple[str, list[dict[str, Any]]]:
    q = title.strip()
    if not q:
        return ("", [])
    use_tmdb = bool(tmdb_api_key.strip()) and source in ("auto", "tmdb")

    if category == "series":
        if use_tmdb:
            try:
                tmdb_eps = _fetch_tmdb_episodes(q, tmdb_api_key, tmdb_language)
                if tmdb_eps:
                    return (f"TMDB ({tmdb_language})", tmdb_eps)
            except Exception:
                if source == "tmdb":
                    raise
        return ("TVMaze", _fetch_tvmaze_episodes(q, timeout=12.0))

    if category == "anime":
        mal_id = ""
        if external_id and external_id.startswith("mal:anime:"):
            candidate = external_id.split(":")[-1]
            if candidate.isdigit():
                mal_id = candidate

        errors: list[str] = []
        jikan_eps: list[dict[str, Any]] = []
        anilist_eps: list[dict[str, Any]] = []
        tmdb_eps: list[dict[str, Any]] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_ani = pool.submit(_fetch_anilist_episodes, q, mal_id) if source != "tmdb" else None
            f_jik = pool.submit(_fetch_jikan_episodes, q, mal_id)
            f_tmdb = pool.submit(_fetch_tmdb_episodes, q, tmdb_api_key, tmdb_language) if use_tmdb else None

            if f_ani:
                try:
                    anilist_eps = f_ani.result()
                except Exception as exc:
                    errors.append(f"AniList: {exc}")
            try:
                jikan_eps = f_jik.result()
            except Exception as exc:
                errors.append(f"Jikan: {exc}")
            if f_tmdb:
                try:
                    tmdb_eps = f_tmdb.result()
                except Exception as exc:
                    errors.append(f"TMDB: {exc}")

        if tmdb_eps:
            jikan_by_num = {e["episode_number"]: e for e in jikan_eps}
            for seq, ep in enumerate(tmdb_eps, start=1):
                jm = jikan_by_num.get(seq)
                if jm:
                    ep["is_filler"] = jm["is_filler"]
                    ep["is_recap"] = jm["is_recap"]
                    if not ep["air_date"] and jm["air_date"]:
                        ep["air_date"] = jm["air_date"]
            return (f"TMDB ({tmdb_language}) + Jikan", tmdb_eps)

        if jikan_eps or anilist_eps:
            merged: dict[int, dict[str, Any]] = {ep["episode_number"]: dict(ep) for ep in anilist_eps}
            for ep in jikan_eps:
                n = ep["episode_number"]
                if n not in merged:
                    merged[n] = dict(ep)
                else:
                    if ep["title"]:
                        merged[n]["title"] = ep["title"]
                    if ep["air_date"]:
                        merged[n]["air_date"] = ep["air_date"]
                    if ep["runtime"] and not merged[n]["runtime"]:
                        merged[n]["runtime"] = ep["runtime"]
                    merged[n]["is_filler"] = ep["is_filler"]
                    merged[n]["is_recap"] = ep["is_recap"]
            src_name = "Jikan + AniList" if (jikan_eps and anilist_eps) else ("Jikan" if jikan_eps else "AniList")
            return (src_name, [merged[k] for k in sorted(merged.keys())])

        try:
            tv_eps = _fetch_tvmaze_episodes(q, timeout=10.0)
            if tv_eps:
                return ("TVMaze", tv_eps)
        except Exception as exc:
            errors.append(f"TVMaze: {exc}")

        if errors:
            raise ValueError(f"Bölüm servisleri yanıt vermedi ({'; '.join(errors[:2])})")

    return ("", [])


def build_episodes_payload(conn: sqlite3.Connection, entry_id: int) -> dict[str, Any]:
    entry_row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
    if not entry_row:
        raise FileNotFoundError()
    ep_rows = conn.execute(
        "SELECT * FROM episodes WHERE entry_id = ? ORDER BY season ASC, episode_number ASC",
        (entry_id,),
    ).fetchall()
    eps = [db.episode_row_to_dict(r) for r in ep_rows]
    rated = [e for e in eps if e["rating"] > 0]
    watched_count = sum(1 for e in eps if e["watched"])
    avg = round(sum(e["rating"] for e in rated) / len(rated), 2) if rated else 0.0
    best = max(rated, key=lambda e: (e["rating"], -e["season"], -e["episode_number"])) if rated else None
    worst = min(rated, key=lambda e: (e["rating"], e["season"], e["episode_number"])) if rated else None
    return {
        "entry": db.row_to_dict(entry_row),
        "episodes": eps,
        "stats": {
            "total": len(eps),
            "watched": watched_count,
            "rated": len(rated),
            "avg_rating": avg,
            "best_episode": best,
            "worst_episode": worst,
        },
    }


def sync_entry_progress_from_episodes(conn: sqlite3.Connection, entry_id: int) -> None:
    row = conn.execute(
        "SELECT COUNT(*) AS total, SUM(CASE WHEN watched = 1 THEN 1 ELSE 0 END) AS w FROM episodes WHERE entry_id = ?",
        (entry_id,),
    ).fetchone()
    ep_total = int(row["total"] or 0)
    ep_watched = int(row["w"] or 0)
    cur_entry = conn.execute("SELECT progress_total FROM entries WHERE id = ?", (entry_id,)).fetchone()
    if not cur_entry:
        return
    new_total = max(float(cur_entry["progress_total"] or 0), float(ep_total))
    conn.execute(
        "UPDATE entries SET progress_current = ?, progress_total = ?, updated_at = ? WHERE id = ?",
        (ep_watched, new_total, db.now_iso(), entry_id),
    )
