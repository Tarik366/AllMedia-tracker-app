# -*- coding: utf-8 -*-
"""Tüm kategoriler için dikey kapak ve otomatik çıkış tarihi öncelikli çevrimiçi medya arama servisi."""

from __future__ import annotations

import concurrent.futures
import html as html_lib
import json
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Any

from .. import db, media_utils
from .episodes import _fetch_tmdb_json

TR_MONTH_NAMES = {
    1: "Ocak", 2: "Şubat", 3: "Mart", 4: "Nisan", 5: "Mayıs", 6: "Haziran",
    7: "Temmuz", 8: "Ağustos", 9: "Eylül", 10: "Ekim", 11: "Kasım", 12: "Aralık",
}

EN_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

SEASON_MAP = {
    "winter": (1, "Kış"),
    "spring": (4, "İlkbahar"),
    "summer": (7, "Yaz"),
    "fall": (10, "Sonbahar"),
    "autumn": (10, "Sonbahar"),
}

QUARTER_MAP = {
    1: (1, "1. Çeyrek (Q1)"),
    2: (4, "2. Çeyrek (Q2)"),
    3: (7, "3. Çeyrek (Q3)"),
    4: (10, "4. Çeyrek (Q4)"),
}


def empty_release_info() -> dict[str, Any]:
    return {
        "release_date": "",
        "release_date_exact": False,
        "release_date_label": "",
        "release_date_kind": "release",
        "release_source": "",
        "original_release_date": "",
    }


def format_flexible_from_info(info: dict[str, Any]) -> str:
    """Kesin gün varsa YYYY-MM-DD, sadece ay varsa YYYY-MM, sadece yıl varsa YYYY döndürür (sahte 01-01 eklemez)."""
    if not info:
        return ""
    explicit = str(info.get("original_release_date") or "").strip()
    if explicit:
        return explicit
    rd = str(info.get("release_date") or "").strip()
    if not rd:
        return ""
    if info.get("release_date_exact"):
        return rd[:10]
    lbl = str(info.get("release_date_label") or "").strip()
    # If label contains a Turkish month name -> YYYY-MM
    if any(mname in lbl for mname in TR_MONTH_NAMES.values()) and len(rd) >= 7:
        return rd[:7]
    # Otherwise year-only (e.g. "1965", "2026 Sonbahar", "2026 Q4") -> YYYY
    if len(rd) >= 4:
        return rd[:4]
    return ""


def clean_synopsis_text(raw: Any, max_len: int = 1200) -> str:
    """HTML/BBCode/MAL/AniList etiketlerini temizleyip akıcı bir özet paragrafı döndürür."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = html_lib.unescape(s)
    s = re.sub(r"<\s*br\s*/?\s*>", "\n", s, flags=re.I)
    s = re.sub(r"</\s*p\s*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\[/?[a-zA-Z0-9=_\"'\s-]{1,24}\]", "", s)
    s = re.sub(r"\[\s*Written by[^\]]*\]", "", s, flags=re.I)
    s = re.sub(r"\(\s*Source:\s*[^)]+\)", "", s, flags=re.I)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = "\n".join(line.strip() for line in s.splitlines()).strip()
    if len(s) > max_len:
        cut = s[:max_len]
        last_dot = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
        if last_dot >= int(max_len * 0.55):
            s = cut[: last_dot + 1].strip()
        else:
            s = cut.rsplit(" ", 1)[0].strip() + "..."
    return s


def looks_turkish(text: str) -> bool:
    s = str(text or "").strip()
    if not s:
        return False
    tr_chars = sum(1 for ch in s if ch in "ğüşıöçĞÜŞİÖÇ")
    if tr_chars >= 2:
        return True
    words = set(re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ]+", s.lower()))
    tr_stops = {"bir", "ve", "ile", "olan", "olarak", "tarafından", "ancak", "fakat", "kendi", "dünyada", "hikayesi"}
    return len(words & tr_stops) >= 2


def _titles_match_roughly(query: str, candidate: str) -> bool:
    q_norm = db.norm_title_key(query)
    c_clean = re.sub(r"\s*\([^)]*\)\s*$", "", str(candidate or "")).strip()
    c_norm = db.norm_title_key(c_clean)
    if not q_norm or not c_norm:
        return False
    if q_norm == c_norm or q_norm in c_norm or c_norm in q_norm:
        return True
    q_tokens = {t for t in re.findall(r"[a-z0-9]{2,}", query.lower()) if t not in {"the", "and", "of", "in", "on", "to"}}
    c_tokens = {t for t in re.findall(r"[a-z0-9]{2,}", c_clean.lower()) if t not in {"the", "and", "of", "in", "on", "to"}}
    if not q_tokens or not c_tokens:
        return False
    overlap = len(q_tokens & c_tokens) / max(len(q_tokens), 1)
    return overlap >= 0.65


def translate_text_to_turkish(text: str) -> str:
    """API key gerektirmeden İngilizce özeti Türkçe'ye çevirir (Google Translate -> MyMemory yedeği)."""
    src = clean_synopsis_text(text, max_len=1400)
    if not src:
        return ""
    if looks_turkish(src):
        return src

    # 1. Free Google Translate gtx endpoint
    try:
        qs = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": "tr", "dt": "t", "q": src})
        raw, _ = media_utils.fetch_url_bytes(f"https://translate.googleapis.com/translate_a/single?{qs}", timeout=5.5)
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], list):
            translated = "".join(str(seg[0] or "") for seg in parsed[0] if isinstance(seg, list) and seg)
            translated = clean_synopsis_text(translated, max_len=1600)
            if translated and translated.lower() != src.lower():
                return translated
    except Exception:
        pass

    # 2. Fallback: MyMemory free endpoint (chunked <= 450 chars)
    try:
        snippet = src[:450]
        qs2 = urllib.parse.urlencode({"q": snippet, "langpair": "en|tr"})
        raw2, _ = media_utils.fetch_url_bytes(f"https://api.mymemory.translated.net/get?{qs2}", timeout=5.5)
        d2 = json.loads(raw2.decode("utf-8", errors="replace"))
        t2 = clean_synopsis_text((d2.get("responseData") or {}).get("translatedText") or "", max_len=1200)
        if t2 and t2.lower() != snippet.lower() and "MYMEMORY WARNING" not in t2.upper():
            return t2
    except Exception:
        pass

    return ""


def _fetch_wikipedia_synopsis(title: str, lang: str = "tr", category: str = "game") -> tuple[str, str]:
    suffix_map = {
        "tr": {"game": "video oyunu", "movie": "film", "series": "dizi", "anime": "anime", "manga": "manga", "book": "kitap"},
        "en": {"game": "video game", "movie": "film", "series": "TV series", "anime": "anime", "manga": "manga", "book": "novel"},
    }
    queries = [title.strip()]
    suf = (suffix_map.get(lang) or {}).get(category, "")
    if suf:
        queries.append(f"{title.strip()} {suf}")

    for q_term in queries:
        try:
            qs = urllib.parse.urlencode(
                {
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": q_term,
                    "gsrlimit": "4",
                    "prop": "extracts",
                    "exintro": "1",
                    "explaintext": "1",
                    "exsentences": "4",
                    "format": "json",
                }
            )
            raw, _ = media_utils.fetch_url_bytes(f"https://{lang}.wikipedia.org/w/api.php?{qs}", timeout=4.5)
            pages = ((json.loads(raw.decode("utf-8", errors="replace")).get("query") or {}).get("pages") or {})
            for page in sorted(pages.values(), key=lambda p: p.get("index", 999)):
                ptitle = str(page.get("title") or "")
                extract = clean_synopsis_text(page.get("extract") or "", max_len=1100)
                if len(extract) < 45:
                    continue
                if "anlam ayrımı" in ptitle.lower() or "may refer to:" in extract.lower():
                    continue
                if _titles_match_roughly(title, ptitle):
                    return extract, f"Wikipedia {'TR' if lang == 'tr' else 'EN'}"
        except Exception:
            continue
    return "", ""


def _fetch_steam_synopsis(title: str, lang: str = "turkish") -> tuple[str, str]:
    try:
        encoded = urllib.parse.quote(title.strip())
        raw_s, _ = media_utils.fetch_url_bytes(
            f"https://store.steampowered.com/api/storesearch/?term={encoded}&l={lang}&cc=TR",
            timeout=4.5,
        )
        items = json.loads(raw_s.decode("utf-8", errors="replace")).get("items") or []
        if not items:
            return "", ""
        appid = items[0].get("id")
        if not appid:
            return "", ""
        raw_d, _ = media_utils.fetch_url_bytes(
            f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=short_description&l={lang}",
            timeout=4.5,
        )
        info = json.loads(raw_d.decode("utf-8", errors="replace")).get(str(appid)) or {}
        if not info.get("success"):
            return "", ""
        desc = clean_synopsis_text((info.get("data") or {}).get("short_description") or "", max_len=1100)
        if len(desc) < 30:
            return "", ""
        if lang == "turkish" and not looks_turkish(desc):
            return "", ""
        return desc, ("Steam TR" if lang == "turkish" else "Steam")
    except Exception:
        return "", ""


def fetch_media_synopsis(category: str, title: str, raw_synopsis: str = "") -> dict[str, Any]:
    """Önce Türkçe kaynakları dener; Türkçe yoksa İngilizce özeti bulup otomatik Türkçe'ye çevirir."""
    clean_raw = clean_synopsis_text(raw_synopsis, max_len=1200)
    if clean_raw and looks_turkish(clean_raw):
        return {
            "synopsis": clean_raw,
            "original_synopsis": "",
            "translated": False,
            "language": "tr",
            "source": "Türkçe Kaynak",
        }

    q = title.strip()
    native_tr = ""
    native_src = ""

    # Step 1: Parallel native Turkish lookups
    if q:
        def _try_tr_specific() -> tuple[str, str]:
            if category == "game":
                return _fetch_steam_synopsis(q, "turkish")
            if category in ("movie", "series"):
                tmdb_key, _ = _load_optional_tmdb_creds()
                if tmdb_key:
                    t_items = _search_tmdb_media("movie" if category == "movie" else "tv", q, tmdb_key, "tr-TR")
                    for ti in t_items:
                        ov = clean_synopsis_text(ti.get("synopsis") or "")
                        if len(ov) >= 35 and looks_turkish(ov):
                            return ov, "TMDB TR"
            if category == "book":
                try:
                    encoded = urllib.parse.quote(q)
                    raw_g, _ = media_utils.fetch_url_bytes(
                        f"https://www.googleapis.com/books/v1/volumes?q={encoded}&langRestrict=tr&maxResults=4&printType=books",
                        timeout=4.5,
                    )
                    for vol in (json.loads(raw_g.decode("utf-8", errors="replace")).get("items") or []):
                        desc = clean_synopsis_text((vol.get("volumeInfo") or {}).get("description") or "")
                        if len(desc) >= 40 and looks_turkish(desc):
                            return desc, "Google Books TR"
                except Exception:
                    pass
            return "", ""

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_spec = pool.submit(_try_tr_specific)
            f_wiki_tr = pool.submit(_fetch_wikipedia_synopsis, q, "tr", category)
            spec_txt, spec_src = f_spec.result()
            wiki_txt, wiki_src = f_wiki_tr.result()

        if spec_txt:
            native_tr, native_src = spec_txt, spec_src
        elif wiki_txt:
            native_tr, native_src = wiki_txt, wiki_src

    if native_tr:
        return {
            "synopsis": native_tr,
            "original_synopsis": clean_raw if (clean_raw and clean_raw != native_tr) else "",
            "translated": False,
            "language": "tr",
            "source": native_src,
        }

    # Step 2: Best English synopsis (use raw_synopsis if provided, otherwise query primary APIs)
    eng_txt = clean_raw
    eng_src = "İnternet"

    if not eng_txt and q:
        try:
            hits = search_online_media(category, q)
            for h in hits:
                s = clean_synopsis_text(h.get("synopsis") or "")
                if len(s) >= 35:
                    eng_txt = s
                    eng_src = h.get("release_source") or "İnternet"
                    break
        except Exception:
            pass

    if not eng_txt and q:
        eng_txt, eng_src = _fetch_wikipedia_synopsis(q, "en", category)

    if not eng_txt:
        return {
            "synopsis": "",
            "original_synopsis": "",
            "translated": False,
            "language": "",
            "source": "",
        }

    if looks_turkish(eng_txt):
        return {
            "synopsis": eng_txt,
            "original_synopsis": "",
            "translated": False,
            "language": "tr",
            "source": eng_src,
        }

    # Step 3: Translate English synopsis automatically to Turkish (keep original for toggle)
    tr_translated = translate_text_to_turkish(eng_txt)
    if tr_translated:
        return {
            "synopsis": tr_translated,
            "original_synopsis": eng_txt,
            "translated": True,
            "language": "tr",
            "source": f"{eng_src} → TR Çeviri",
        }

    return {
        "synopsis": eng_txt,
        "original_synopsis": "",
        "translated": False,
        "language": "en",
        "source": eng_src,
    }


def _valid_ymd(y: int, m: int, d: int) -> bool:
    if not (1900 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31):
        return False
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def parse_release_date_info(
    raw: Any = "",
    *,
    year: int | None = None,
    month: int | None = None,
    day: int | None = None,
    season: str = "",
    kind: str = "release",
    source: str = "",
) -> dict[str, Any]:
    """Kesin veya yaklaşık çıkış tarihlerini (ISO, Steam, AniList, Google Books vb.) normalize eder."""
    out = empty_release_info()
    out["release_date_kind"] = kind
    out["release_source"] = source

    # 1. Structured numeric inputs (AniList / Jikan)
    if year and isinstance(year, int) and 1900 <= year <= 2100:
        if month and isinstance(month, int) and 1 <= month <= 12:
            if day and isinstance(day, int) and _valid_ymd(year, month, day):
                out["release_date"] = f"{year:04d}-{month:02d}-{day:02d}"
                out["release_date_exact"] = True
                return out
            out["release_date"] = f"{year:04d}-{month:02d}-01"
            out["release_date_exact"] = False
            out["release_date_label"] = f"{TR_MONTH_NAMES[month]} {year}"
            return out
        s_key = str(season or "").strip().lower()
        if s_key in SEASON_MAP:
            sm, tr_s = SEASON_MAP[s_key]
            out["release_date"] = f"{year:04d}-{sm:02d}-01"
            out["release_date_exact"] = False
            out["release_date_label"] = f"{year} {tr_s}"
            return out
        out["release_date"] = f"{year:04d}-01-01"
        out["release_date_exact"] = False
        out["release_date_label"] = str(year)
        return out

    s = str(raw or "").strip()
    if not s:
        return out
    low = s.lower()
    if any(tba in low for tba in ("coming soon", "to be announced", "tba", "tbd", "announced", "soon")):
        # Still check if a concrete year is embedded like "Coming 2026"
        m_yr_only = re.search(r"\b(19\d{2}|20\d{2}|2100)\b", s)
        if not m_yr_only:
            return out

    # 2. ISO YYYY-MM-DD (including timestamps like 2026-11-19T00:00:00Z)
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if _valid_ymd(y, mo, d):
            out["release_date"] = f"{y:04d}-{mo:02d}-{d:02d}"
            out["release_date_exact"] = True
            return out

    # 3. ISO YYYY-MM
    m_ym = re.match(r"^(\d{4})-(\d{2})$", s)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        if 1900 <= y <= 2100 and 1 <= mo <= 12:
            out["release_date"] = f"{y:04d}-{mo:02d}-01"
            out["release_date_exact"] = False
            out["release_date_label"] = f"{TR_MONTH_NAMES[mo]} {y}"
            return out

    # 4. Human English exact dates: "19 Nov, 2026" / "19 November 2026"
    m_dmy = re.match(r"^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$", s)
    if m_dmy:
        d = int(m_dmy.group(1))
        mo = EN_MONTH_MAP.get(m_dmy.group(2).lower(), 0)
        y = int(m_dmy.group(3))
        if _valid_ymd(y, mo, d):
            out["release_date"] = f"{y:04d}-{mo:02d}-{d:02d}"
            out["release_date_exact"] = True
            return out

    # 5. Human English exact dates: "Nov 19, 2026" / "November 19 2026"
    m_mdy = re.match(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$", s)
    if m_mdy:
        mo = EN_MONTH_MAP.get(m_mdy.group(1).lower(), 0)
        d = int(m_mdy.group(2))
        y = int(m_mdy.group(3))
        if _valid_ymd(y, mo, d):
            out["release_date"] = f"{y:04d}-{mo:02d}-{d:02d}"
            out["release_date_exact"] = True
            return out

    # 6. Quarter: "Q1 2026" or "2026 Q3"
    m_q = re.search(r"\bQ([1-4])\s*(19\d{2}|20\d{2})\b|\b(19\d{2}|20\d{2})\s*Q([1-4])\b", s, flags=re.I)
    if m_q:
        q_num = int(m_q.group(1) or m_q.group(4))
        y = int(m_q.group(2) or m_q.group(3))
        mo, q_tr = QUARTER_MAP[q_num]
        out["release_date"] = f"{y:04d}-{mo:02d}-01"
        out["release_date_exact"] = False
        out["release_date_label"] = f"{y} {q_tr}"
        return out

    # 7. Season + Year: "Fall 2026", "Spring 2027", "2026 Winter"
    m_sea = re.search(
        r"\b(winter|spring|summer|fall|autumn)\s+(19\d{2}|20\d{2})\b|\b(19\d{2}|20\d{2})\s+(winter|spring|summer|fall|autumn)\b",
        s,
        flags=re.I,
    )
    if m_sea:
        s_word = (m_sea.group(1) or m_sea.group(4)).lower()
        y = int(m_sea.group(2) or m_sea.group(3))
        mo, tr_s = SEASON_MAP[s_word]
        out["release_date"] = f"{y:04d}-{mo:02d}-01"
        out["release_date_exact"] = False
        out["release_date_label"] = f"{y} {tr_s}"
        return out

    # 8. Month + Year: "Nov 2026", "November 2026"
    m_my = re.search(r"\b([A-Za-z]{3,9})\.?\s*,?\s*(19\d{2}|20\d{2})\b", s)
    if m_my:
        mo = EN_MONTH_MAP.get(m_my.group(1).lower(), 0)
        y = int(m_my.group(2))
        if mo and 1900 <= y <= 2100:
            out["release_date"] = f"{y:04d}-{mo:02d}-01"
            out["release_date_exact"] = False
            out["release_date_label"] = f"{TR_MONTH_NAMES[mo]} {y}"
            return out

    # 9. Standalone Year: "2026" / "2027"
    m_y = re.search(r"\b(19\d{2}|20\d{2}|2100)\b", s)
    if m_y:
        y = int(m_y.group(1))
        out["release_date"] = f"{y:04d}-01-01"
        out["release_date_exact"] = False
        out["release_date_label"] = str(y)
        return out

    return out


def _parse_wikidata_p577(claims: dict[str, Any]) -> dict[str, Any]:
    """Wikidata P577 (publication date) özelliğinden en anlamlı kesin/yaklaşık tarihi seçer."""
    p577 = claims.get("P577") or []
    if not p577:
        return empty_release_info()

    today_iso = date.today().isoformat()
    candidates: list[tuple[int, str, dict[str, Any]]] = []

    for claim in p577:
        rank = claim.get("rank", "normal")
        if rank == "deprecated":
            continue
        dv = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {}
        t_str = str(dv.get("time") or "")
        prec = int(dv.get("precision") or 0)
        m = re.match(r"^\+(\d{4})-(\d{2})-(\d{2})", t_str)
        if not m:
            continue
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1900 <= y <= 2100):
            continue
        if prec >= 11 and mo >= 1 and d >= 1 and _valid_ymd(y, mo, d):
            info = parse_release_date_info(year=y, month=mo, day=d, source="Wikidata")
        elif prec == 10 and mo >= 1:
            info = parse_release_date_info(year=y, month=mo, source="Wikidata")
        elif prec >= 9:
            info = parse_release_date_info(year=y, source="Wikidata")
        else:
            continue
        if not info["release_date"]:
            continue
        # Prefer: preferred rank > exact day > upcoming dates > earliest
        score = (0 if rank == "preferred" else 1) * 10 + (0 if info["release_date_exact"] else 2)
        if info["release_date"] >= today_iso:
            score -= 5
        candidates.append((score, info["release_date"], info))

    if not candidates:
        return empty_release_info()
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[0][2]


def _fetch_wikidata_release_dates(qids: list[str]) -> dict[str, dict[str, Any]]:
    unique_ids = [q for q in dict.fromkeys(qids) if q and q.startswith("Q")][:12]
    if not unique_ids:
        return {}
    try:
        qs = urllib.parse.urlencode(
            {
                "action": "wbgetentities",
                "ids": "|".join(unique_ids),
                "props": "claims",
                "format": "json",
            }
        )
        raw, _ = media_utils.fetch_url_bytes(f"https://www.wikidata.org/w/api.php?{qs}", timeout=4.5)
        entities = (json.loads(raw.decode("utf-8", errors="replace")).get("entities") or {})
        out: dict[str, dict[str, Any]] = {}
        for qid, ent in entities.items():
            info = _parse_wikidata_p577(ent.get("claims") or {})
            if info.get("release_date"):
                out[qid] = info
        return out
    except Exception:
        return {}


def search_wikipedia_vertical_covers(
    query: str,
    suffix: str,
    limit: int = 6,
    include_without_cover: bool = False,
) -> list[dict[str, Any]]:
    try:
        term = f"{query} {suffix}".strip()
        qs = urllib.parse.urlencode(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": term,
                "gsrlimit": str(limit),
                "prop": "pageimages|pageprops",
                "piprop": "thumbnail",
                "pithumbsize": "600",
                "ppprop": "wikibase_item",
                "format": "json",
            }
        )
        raw, _ = media_utils.fetch_url_bytes(f"https://en.wikipedia.org/w/api.php?{qs}", timeout=4.5)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        pages = payload.get("query", {}).get("pages", {}) or {}
        found: list[dict[str, Any]] = []
        qids: list[str] = []

        for page in sorted(pages.values(), key=lambda p: p.get("index", 999)):
            thumb = page.get("thumbnail") or {}
            src = thumb.get("source") or ""
            w = int(thumb.get("width") or 0)
            h = int(thumb.get("height") or 0)
            qid = str((page.get("pageprops") or {}).get("wikibase_item") or "").strip()
            has_vertical = bool(src and w >= 120 and h >= 140 and h >= w * 1.05)
            if not has_vertical and not (include_without_cover and qid):
                continue
            clean_title = re.sub(
                r"\s*\((video game|film|TV series|novel|book).*?\)$",
                "",
                page.get("title") or "",
                flags=re.I,
            )
            if qid:
                qids.append(qid)
            found.append(
                {
                    "title": clean_title.strip() or page.get("title") or "",
                    "cover_url": src if has_vertical else "",
                    "width": w if has_vertical else 0,
                    "height": h if has_vertical else 0,
                    "orientation": "vertical" if has_vertical else "unknown",
                    "qid": qid,
                }
            )

        wd_dates = _fetch_wikidata_release_dates(qids)
        for item in found:
            rel = wd_dates.get(item.get("qid", "")) or empty_release_info()
            item.update(rel)
        return found
    except Exception:
        return []


def _fetch_anilist_search(query: str, media_type: str = "ANIME") -> list[dict[str, Any]]:
    gql = """
    query ($search: String, $type: MediaType) {
      Page(perPage: 8) {
        media(search: $search, type: $type, sort: SEARCH_MATCH) {
          title { romaji english }
          coverImage { extraLarge large }
          description(asHtml: false)
          episodes
          chapters
          season
          seasonYear
          startDate { year month day }
          nextAiringEpisode { airingAt episode }
          studios(isMain: true) { nodes { name } }
        }
      }
    }
    """
    payload = json.dumps({"query": gql, "variables": {"search": query, "type": media_type}}).encode("utf-8")
    req = urllib.request.Request(
        "https://graphql.anilist.co",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "MedyaGunlugu/2.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=6.0) as resp:
        data = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace"))

    items = ((data.get("data") or {}).get("Page") or {}).get("media") or []
    out: list[dict[str, Any]] = []
    for m in items:
        t_obj = m.get("title") or {}
        title = (t_obj.get("romaji") or t_obj.get("english") or "").strip()
        if not title:
            continue
        imgs = m.get("coverImage") or {}
        cover = imgs.get("extraLarge") or imgs.get("large") or ""
        fallbacks = [u for u in (imgs.get("large"),) if u and u != cover]
        studios = ", ".join(s.get("name", "") for s in ((m.get("studios") or {}).get("nodes") or []) if s.get("name"))
        sd = m.get("startDate") or {}
        nxt = m.get("nextAiringEpisode") or {}

        base_rel = parse_release_date_info(
            year=sd.get("year") or m.get("seasonYear"),
            month=sd.get("month"),
            day=sd.get("day"),
            season=m.get("season") or "",
            source="AniList",
        )
        orig_flex = format_flexible_from_info(base_rel)

        # Prioritize upcoming next episode for Calendar, while keeping original premiere date separately!
        if media_type == "ANIME" and nxt.get("airingAt"):
            try:
                air_dt = datetime.fromtimestamp(int(nxt["airingAt"]), tz=timezone.utc).date().isoformat()
                ep_no = nxt.get("episode")
                rel = {
                    "release_date": air_dt,
                    "release_date_exact": True,
                    "release_date_label": f"Bölüm {ep_no} yayını" if ep_no else "Yeni bölüm",
                    "release_date_kind": "next_episode",
                    "release_source": "AniList",
                    "original_release_date": orig_flex,
                }
            except Exception:
                rel = {**base_rel, "original_release_date": orig_flex}
        else:
            rel = {**base_rel, "original_release_date": orig_flex}

        yr = sd.get("year") or m.get("seasonYear") or ""
        out.append(
            {
                "title": title,
                "subtitle": f"{yr}{' · ' if yr and studios else ''}{studios}".strip(),
                "cover_url": cover,
                "fallback_cover_urls": fallbacks,
                "orientation": "vertical" if cover else "unknown",
                "progress_total": (m.get("episodes") if media_type == "ANIME" else m.get("chapters")) or 0,
                "progress_unit": "bölüm",
                "platform_meta": studios,
                "synopsis": clean_synopsis_text(m.get("description")),
                **rel,
            }
        )
    return out


def _fetch_steam_release_date(appid: int) -> tuple[dict[str, Any], str]:
    try:
        raw, _ = media_utils.fetch_url_bytes(
            f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=release_date,short_description&l=english",
            timeout=3.5,
        )
        data = json.loads(raw.decode("utf-8", errors="replace")).get(str(appid)) or {}
        if not data.get("success"):
            return empty_release_info(), ""
        inner = data.get("data") or {}
        rd = inner.get("release_date") or {}
        date_str = str(rd.get("date") or "").strip()
        desc = clean_synopsis_text(inner.get("short_description") or "")
        rel = parse_release_date_info(date_str, source="Steam") if date_str else empty_release_info()
        return rel, desc
    except Exception:
        return empty_release_info(), ""


def _load_optional_tmdb_creds() -> tuple[str, str]:
    try:
        with db.DB_LOCK:
            conn = db.get_db()
            try:
                cfg = db.load_episode_settings(conn)
            finally:
                conn.close()
        return str(cfg.get("tmdb_api_key") or "").strip(), str(cfg.get("tmdb_language") or "tr-TR").strip()
    except Exception:
        return "", "tr-TR"


def _search_tmdb_media(kind: str, query: str, api_key: str, language: str = "tr-TR") -> list[dict[str, Any]]:
    if not api_key:
        return []
    try:
        ep = "/search/movie" if kind == "movie" else "/search/tv"
        data = _fetch_tmdb_json(ep, api_key, {"query": query, "language": language}, timeout=5.0)
        out: list[dict[str, Any]] = []
        for item in (data.get("results") or [])[:6]:
            title = (item.get("title") if kind == "movie" else item.get("name")) or item.get("original_title") or item.get("original_name") or ""
            if not title:
                continue
            poster_path = item.get("poster_path") or ""
            cover = f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else ""
            raw_dt = (item.get("release_date") if kind == "movie" else item.get("first_air_date")) or ""
            rel = parse_release_date_info(raw_dt, source="TMDB")
            yr = raw_dt[:4] if raw_dt else ""
            out.append(
                {
                    "title": title,
                    "subtitle": f"{yr}{' · ' if yr else ''}TMDB".strip(),
                    "cover_url": cover,
                    "fallback_cover_urls": [],
                    "orientation": "vertical" if cover else "unknown",
                    "progress_total": 0,
                    "progress_unit": "dk" if kind == "movie" else "bölüm",
                    "platform_meta": "",
                    "synopsis": clean_synopsis_text(item.get("overview")),
                    **rel,
                }
            )
        return out
    except Exception:
        return []


def search_online_media(category: str, query: str) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []
    encoded = urllib.parse.quote(q)
    results: list[dict[str, Any]] = []

    if category == "anime":
        try:
            results = _fetch_anilist_search(q, "ANIME")
        except Exception:
            results = []
        if not results:
            raw, _ = media_utils.fetch_url_bytes(f"https://api.jikan.moe/v4/anime?q={encoded}&limit=8&sfw=false", timeout=7.0)
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            for item in payload.get("data", [])[:8]:
                imgs = item.get("images", {})
                cover = (
                    imgs.get("jpg", {}).get("large_image_url")
                    or imgs.get("webp", {}).get("large_image_url")
                    or imgs.get("jpg", {}).get("image_url")
                    or ""
                )
                fallbacks = [
                    u for u in (imgs.get("webp", {}).get("large_image_url"), imgs.get("jpg", {}).get("image_url"))
                    if u and u != cover
                ]
                studios = ", ".join(s.get("name", "") for s in item.get("studios", []) if s.get("name"))
                aired_from = (item.get("aired") or {}).get("prop", {}).get("from") or {}
                rel = parse_release_date_info(
                    (item.get("aired") or {}).get("from") or "",
                    year=aired_from.get("year") or item.get("year"),
                    month=aired_from.get("month"),
                    day=aired_from.get("day"),
                    season=item.get("season") or "",
                    source="Jikan",
                )
                year = item.get("year") or aired_from.get("year") or ""
                results.append(
                    {
                        "title": item.get("title") or item.get("title_english") or "",
                        "subtitle": f"{year}{' · ' if year and studios else ''}{studios}".strip(),
                        "cover_url": cover,
                        "fallback_cover_urls": fallbacks,
                        "orientation": "vertical",
                        "progress_total": item.get("episodes") or 0,
                        "progress_unit": "bölüm",
                        "platform_meta": studios,
                        "synopsis": clean_synopsis_text(item.get("synopsis")),
                        **rel,
                    }
                )

    elif category == "manga":
        try:
            results = _fetch_anilist_search(q, "MANGA")
        except Exception:
            results = []
        if not results:
            raw, _ = media_utils.fetch_url_bytes(f"https://api.jikan.moe/v4/manga?q={encoded}&limit=8&sfw=false", timeout=7.0)
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            for item in payload.get("data", [])[:8]:
                imgs = item.get("images", {})
                cover = (
                    imgs.get("jpg", {}).get("large_image_url")
                    or imgs.get("webp", {}).get("large_image_url")
                    or imgs.get("jpg", {}).get("image_url")
                    or ""
                )
                fallbacks = [
                    u for u in (imgs.get("webp", {}).get("large_image_url"), imgs.get("jpg", {}).get("image_url"))
                    if u and u != cover
                ]
                authors = ", ".join(a.get("name", "") for a in item.get("authors", []) if a.get("name"))
                pub_from = (item.get("published") or {}).get("prop", {}).get("from") or {}
                rel = parse_release_date_info(
                    (item.get("published") or {}).get("from") or "",
                    year=pub_from.get("year"),
                    month=pub_from.get("month"),
                    day=pub_from.get("day"),
                    source="Jikan",
                )
                results.append(
                    {
                        "title": item.get("title") or item.get("title_english") or "",
                        "subtitle": authors,
                        "cover_url": cover,
                        "fallback_cover_urls": fallbacks,
                        "orientation": "vertical",
                        "progress_total": item.get("chapters") or 0,
                        "progress_unit": "bölüm",
                        "platform_meta": authors,
                        "synopsis": clean_synopsis_text(item.get("synopsis")),
                        **rel,
                    }
                )

    elif category == "book":
        def _fetch_google_books() -> list[dict[str, Any]]:
            try:
                raw_g, _ = media_utils.fetch_url_bytes(
                    f"https://www.googleapis.com/books/v1/volumes?q={encoded}&maxResults=8&printType=books",
                    timeout=5.5,
                )
                gdata = json.loads(raw_g.decode("utf-8", errors="replace"))
                out: list[dict[str, Any]] = []
                for vol in gdata.get("items", [])[:8]:
                    info = vol.get("volumeInfo") or {}
                    links = info.get("imageLinks") or {}
                    thumb = (
                        links.get("large")
                        or links.get("medium")
                        or links.get("thumbnail")
                        or links.get("smallThumbnail")
                        or ""
                    )
                    if thumb.startswith("http://"):
                        thumb = "https://" + thumb[7:]
                    hi_cover = re.sub(r"&edge=curl", "", thumb)
                    if "books.google" in hi_cover and "zoom=" in hi_cover:
                        hi_cover = re.sub(r"zoom=\d+", "zoom=2", hi_cover)
                    authors = ", ".join(info.get("authors", [])[:2])
                    pub_raw = info.get("publishedDate") or ""
                    rel = parse_release_date_info(pub_raw, source="Google Books")
                    year = pub_raw[:4]
                    if info.get("title"):
                        out.append(
                            {
                                "title": info["title"],
                                "subtitle": f"{year}{' · ' if year and authors else ''}{authors}".strip(),
                                "cover_url": hi_cover or thumb,
                                "fallback_cover_urls": [u for u in (thumb,) if u and u != hi_cover],
                                "orientation": "vertical" if (hi_cover or thumb) else "unknown",
                                "progress_total": info.get("pageCount") or 0,
                                "progress_unit": "sayfa",
                                "platform_meta": authors,
                                "synopsis": clean_synopsis_text(info.get("description")),
                                **rel,
                            }
                        )
                return out
            except Exception:
                return []

        def _fetch_open_library() -> list[dict[str, Any]]:
            try:
                raw_o, _ = media_utils.fetch_url_bytes(
                    f"https://openlibrary.org/search.json?q={encoded}&limit=8&fields=title,author_name,cover_i,first_publish_year,number_of_pages_median",
                    timeout=5.5,
                )
                odata = json.loads(raw_o.decode("utf-8", errors="replace"))
                out: list[dict[str, Any]] = []
                for doc in odata.get("docs", [])[:8]:
                    cover_id = doc.get("cover_i")
                    cover = f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg?default=false" if cover_id else ""
                    authors = ", ".join(doc.get("author_name", [])[:2])
                    year = doc.get("first_publish_year") or None
                    rel = parse_release_date_info(year=int(year) if isinstance(year, int) else None, source="Open Library")
                    if doc.get("title"):
                        out.append(
                            {
                                "title": doc["title"],
                                "subtitle": f"{year or ''}{' · ' if year and authors else ''}{authors}".strip(),
                                "cover_url": cover,
                                "fallback_cover_urls": [],
                                "orientation": "vertical" if cover else "unknown",
                                "progress_total": doc.get("number_of_pages_median") or 0,
                                "progress_unit": "sayfa",
                                "platform_meta": authors,
                                "synopsis": clean_synopsis_text(info.get("description")),
                                **rel,
                            }
                        )
                return out
            except Exception:
                return []

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            gb_list = pool.submit(_fetch_google_books).result()
            ol_list = pool.submit(_fetch_open_library).result()

        seen_keys: set[str] = set()
        for item in gb_list + ol_list:
            key = db.norm_title_key(item["title"]) + ":" + db.norm_title_key(item.get("platform_meta", ""))
            if not item.get("cover_url") or key in seen_keys:
                continue
            seen_keys.add(key)
            results.append(item)
            if len(results) >= 10:
                break
        if not results:
            results = (gb_list + ol_list)[:8]

    elif category == "series":
        tmdb_key, tmdb_lang = _load_optional_tmdb_creds()

        def _fetch_tvmaze() -> list[dict[str, Any]]:
            try:
                raw, _ = media_utils.fetch_url_bytes(f"https://api.tvmaze.com/search/shows?q={encoded}", timeout=6.5)
                payload = json.loads(raw.decode("utf-8", errors="replace"))[:8]
            except Exception:
                return []

            def _resolve_tv_entry(entry: dict[str, Any]) -> dict[str, Any]:
                show = entry.get("show", {})
                img = show.get("image") or {}
                cover = img.get("original") or img.get("medium") or ""
                fallbacks = [u for u in (img.get("medium"),) if u and u != cover]
                network = (show.get("network") or show.get("webChannel") or {}).get("name", "")
                premiered_raw = show.get("premiered") or ""
                base_rel = parse_release_date_info(premiered_raw, source="TVMaze")
                orig_flex = format_flexible_from_info(base_rel)
                rel = {**base_rel, "original_release_date": orig_flex}

                # Prioritize upcoming next episode for Calendar, keep original premiere in original_release_date!
                next_href = (((show.get("_links") or {}).get("nextepisode") or {}).get("href") or "").strip()
                if next_href:
                    try:
                        nraw, _ = media_utils.fetch_url_bytes(next_href, timeout=3.0)
                        nep = json.loads(nraw.decode("utf-8", errors="replace"))
                        air_dt = db.parse_flexible_date(nep.get("airdate"))
                        if air_dt:
                            sn = nep.get("season")
                            en = nep.get("number")
                            ep_lbl = f"S{sn}B{en} yayını" if sn and en else "Yeni bölüm"
                            rel = {
                                "release_date": air_dt,
                                "release_date_exact": True,
                                "release_date_label": ep_lbl,
                                "release_date_kind": "next_episode",
                                "release_source": "TVMaze",
                                "original_release_date": orig_flex,
                            }
                    except Exception:
                        pass

                return {
                    "title": show.get("name") or "",
                    "subtitle": f"{premiered_raw[:4]}{' · ' if premiered_raw and network else ''}{network}".strip(),
                    "cover_url": cover,
                    "fallback_cover_urls": fallbacks,
                    "orientation": "vertical" if cover else "unknown",
                    "progress_total": 0,
                    "progress_unit": "bölüm",
                    "platform_meta": network,
                    "synopsis": clean_synopsis_text(show.get("summary")),
                    **rel,
                }

            if not payload:
                return []
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(payload))) as pool:
                return list(pool.map(_resolve_tv_entry, payload))

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_tv = pool.submit(_fetch_tvmaze)
            f_tmdb = pool.submit(_search_tmdb_media, "tv", q, tmdb_key, tmdb_lang) if tmdb_key else None
            tv_items = f_tv.result()
            tmdb_items = f_tmdb.result() if f_tmdb else []

        results = tv_items
        seen_tv = {db.norm_title_key(r["title"]) for r in results}
        for ti in tmdb_items:
            tk = db.norm_title_key(ti["title"])
            if tk and tk not in seen_tv:
                seen_tv.add(tk)
                results.append(ti)

    elif category == "movie":
        tmdb_key, tmdb_lang = _load_optional_tmdb_creds()

        def _fetch_itunes_movies() -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            try:
                raw_m, _ = media_utils.fetch_url_bytes(
                    f"https://itunes.apple.com/search?term={encoded}&media=movie&limit=8",
                    timeout=6.0,
                )
                payload = json.loads(raw_m.decode("utf-8", errors="replace"))
                for item in payload.get("results", [])[:8]:
                    art = item.get("artworkUrl100") or ""
                    cover = art.replace("100x100bb", "600x900bb") if art else ""
                    director = item.get("artistName") or ""
                    raw_dt = item.get("releaseDate") or ""
                    rel = parse_release_date_info(raw_dt, source="iTunes")
                    year = raw_dt[:4]
                    mins = round((item.get("trackTimeMillis") or 0) / 60000) if item.get("trackTimeMillis") else 0
                    out.append(
                        {
                            "title": item.get("trackName") or "",
                            "subtitle": f"{year}{' · ' if year and director else ''}{director}".strip(),
                            "cover_url": cover,
                            "fallback_cover_urls": [art.replace("100x100bb", "400x600bb")] if art else [],
                            "orientation": "vertical" if cover else "unknown",
                            "progress_total": mins,
                            "progress_unit": "dk",
                            "platform_meta": director,
                            "synopsis": clean_synopsis_text(item.get("longDescription") or item.get("shortDescription")),
                            **rel,
                        }
                    )
            except Exception:
                pass
            return out

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_it = pool.submit(_fetch_itunes_movies)
            f_wiki = pool.submit(search_wikipedia_vertical_covers, q, "film", 5, True)
            f_tmdb = pool.submit(_search_tmdb_media, "movie", q, tmdb_key, tmdb_lang) if tmdb_key else None
            itunes_items = f_it.result()
            wiki_items = f_wiki.result()
            tmdb_items = f_tmdb.result() if f_tmdb else []

        # Prioritize TMDB if configured (excellent for upcoming movies), then iTunes, then Wikipedia/Wikidata
        seen_m: set[str] = set()
        for item in tmdb_items + itunes_items:
            mk = db.norm_title_key(item["title"])
            if mk and mk not in seen_m:
                seen_m.add(mk)
                results.append(item)
        for witem in wiki_items:
            wk = db.norm_title_key(witem["title"])
            if wk and wk not in seen_m and (witem.get("cover_url") or witem.get("release_date")):
                seen_m.add(wk)
                results.append(
                    {
                        "title": witem["title"],
                        "subtitle": "Wikipedia / Wikidata",
                        "cover_url": witem.get("cover_url") or "",
                        "fallback_cover_urls": [],
                        "orientation": witem.get("orientation") or "unknown",
                        "progress_total": 0,
                        "progress_unit": "dk",
                        "platform_meta": "",
                        "release_date": witem.get("release_date") or "",
                        "release_date_exact": bool(witem.get("release_date_exact")),
                        "release_date_label": witem.get("release_date_label") or "",
                        "release_date_kind": witem.get("release_date_kind") or "release",
                        "release_source": witem.get("release_source") or "",
                    }
                )
        results = results[:10]

    elif category == "game":
        def _fetch_steam() -> list[dict[str, Any]]:
            try:
                raw_s, _ = media_utils.fetch_url_bytes(
                    f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US",
                    timeout=6.0,
                )
                return json.loads(raw_s.decode("utf-8", errors="replace")).get("items", [])[:6]
            except Exception:
                return []

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_steam = pool.submit(_fetch_steam)
            f_wiki = pool.submit(search_wikipedia_vertical_covers, q, "video game", 6, True)
            steam_items = f_steam.result()
            wiki_items = f_wiki.result()

        wiki_by_key = {db.norm_title_key(w["title"]): w for w in wiki_items}

        def _resolve_steam_item(item: dict[str, Any]) -> dict[str, Any]:
            name = item.get("name") or ""
            appid = item.get("id")
            wiki_match = wiki_by_key.get(db.norm_title_key(name))
            if not wiki_match and wiki_items:
                nkey = db.norm_title_key(name)
                for wkey, wval in wiki_by_key.items():
                    if wkey and (wkey in nkey or nkey in wkey):
                        wiki_match = wval
                        break

            vertical_candidates: list[str] = []
            horizontal_fallbacks: list[str] = []
            rel = empty_release_info()
            steam_syn = ""

            if appid:
                steam_verticals = [
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg",
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
                    f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg",
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_capsule.jpg",
                ]
                rel, steam_syn = _fetch_steam_release_date(int(appid))
                for sv in steam_verticals:
                    if media_utils.url_exists_quick(sv, timeout=1.8):
                        vertical_candidates.append(sv)
                        break
                if wiki_match and wiki_match.get("cover_url"):
                    vertical_candidates.append(wiki_match["cover_url"])
                horizontal_fallbacks.append(
                    f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
                )
            elif wiki_match and wiki_match.get("cover_url"):
                vertical_candidates.append(wiki_match["cover_url"])

            if not rel.get("release_date") and wiki_match and wiki_match.get("release_date"):
                rel = {
                    "release_date": wiki_match.get("release_date") or "",
                    "release_date_exact": bool(wiki_match.get("release_date_exact")),
                    "release_date_label": wiki_match.get("release_date_label") or "",
                    "release_date_kind": wiki_match.get("release_date_kind") or "release",
                    "release_source": wiki_match.get("release_source") or "Wikidata",
                }

            if item.get("tiny_image"):
                horizontal_fallbacks.append(item["tiny_image"])

            all_urls = vertical_candidates + horizontal_fallbacks
            primary = all_urls[0] if all_urls else ""
            rest = all_urls[1:] if len(all_urls) > 1 else []
            orientation = "vertical" if vertical_candidates else "horizontal"

            return {
                "title": name,
                "subtitle": "Steam / PC" if (vertical_candidates and (not wiki_match or vertical_candidates[0] != wiki_match.get("cover_url"))) else ("Box Art · PC" if vertical_candidates else "Steam (Yatay)"),
                "cover_url": primary,
                "fallback_cover_url": rest[0] if rest else "",
                "fallback_cover_urls": rest,
                "orientation": orientation,
                "progress_total": 0,
                "progress_unit": "saat",
                "platform_meta": "PC",
                "synopsis": steam_syn,
                **rel,
            }

        if steam_items:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(steam_items))) as pool:
                results = list(pool.map(_resolve_steam_item, steam_items))

        seen_game_keys = {db.norm_title_key(r["title"]) for r in results}
        for witem in wiki_items:
            wkey = db.norm_title_key(witem["title"])
            if wkey and wkey not in seen_game_keys and (witem.get("cover_url") or witem.get("release_date")):
                seen_game_keys.add(wkey)
                results.append(
                    {
                        "title": witem["title"],
                        "subtitle": "Wikipedia / Wikidata",
                        "cover_url": witem.get("cover_url") or "",
                        "fallback_cover_url": "",
                        "fallback_cover_urls": [],
                        "orientation": witem.get("orientation") or "unknown",
                        "progress_total": 0,
                        "progress_unit": "saat",
                        "platform_meta": "",
                        "release_date": witem.get("release_date") or "",
                        "release_date_exact": bool(witem.get("release_date_exact")),
                        "release_date_label": witem.get("release_date_label") or "",
                        "release_date_kind": witem.get("release_date_kind") or "release",
                        "release_source": witem.get("release_source") or "",
                    }
                )

        # Prefer items with vertical cover or known release date
        results.sort(key=lambda r: (0 if r.get("orientation") == "vertical" else 1, 0 if r.get("release_date") else 1))
        results = results[:10]

    cleaned_out = []
    for r in results:
        if not r.get("title"):
            continue
        if not r.get("original_release_date"):
            r["original_release_date"] = format_flexible_from_info(r)
        cleaned_out.append(r)
    return cleaned_out


def fetch_original_release_date(category: str, title: str) -> dict[str, Any]:
    """Bir eserin genel/ilk çıkış tarihini esnek biçimde (YYYY-MM-DD, YYYY-MM veya YYYY) internetten çeker."""
    q = title.strip()
    if not q:
        return {"release_date": "", "source": ""}

    # 1. Try primary category search
    try:
        hits = search_online_media(category, q)
        # Prefer close title match first
        for h in hits:
            ordt = db.parse_flexible_release_date(h.get("original_release_date") or format_flexible_from_info(h))
            if ordt and _titles_match_roughly(q, h.get("title") or ""):
                return {"release_date": ordt, "source": h.get("release_source") or "İnternet"}
        for h in hits:
            ordt = db.parse_flexible_release_date(h.get("original_release_date") or format_flexible_from_info(h))
            if ordt:
                return {"release_date": ordt, "source": h.get("release_source") or "İnternet"}
    except Exception:
        pass

    # 2. Fallback: Wikipedia + Wikidata P577
    suffix_map = {
        "game": "video game",
        "movie": "film",
        "series": "TV series",
        "anime": "anime",
        "manga": "manga",
        "book": "novel",
    }
    try:
        w_hits = search_wikipedia_vertical_covers(q, suffix_map.get(category, ""), limit=4, include_without_cover=True)
        for wh in w_hits:
            ordt = db.parse_flexible_release_date(format_flexible_from_info(wh))
            if ordt and _titles_match_roughly(q, wh.get("title") or ""):
                return {"release_date": ordt, "source": wh.get("release_source") or "Wikidata"}
    except Exception:
        pass

    return {"release_date": "", "source": ""}


def fill_missing_release_dates(limit: int = 25) -> dict[str, Any]:
    """Kütüphanede çıkış tarihi eksik olan kayıtların çıkış tarihlerini topluca internetten çeker."""
    limit = max(1, min(60, int(limit or 25)))
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            all_missing = conn.execute(
                """
                SELECT id, title, category FROM entries
                WHERE category != 'youtube' AND COALESCE(release_date, '') = ''
                ORDER BY updated_at DESC, id DESC
                """
            ).fetchall()
        finally:
            conn.close()

    total_missing = len(all_missing)
    batch = [dict(r) for r in all_missing[:limit]]
    if not batch:
        return {"checked": 0, "updated": 0, "remaining": 0, "items": []}

    def _lookup(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        res = fetch_original_release_date(row["category"], row["title"])
        return row, res

    fetched: list[tuple[dict[str, Any], dict[str, Any]]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(batch))) as pool:
        for pair in pool.map(_lookup, batch):
            fetched.append(pair)

    updated = 0
    items_out: list[dict[str, Any]] = []
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            for row, res in fetched:
                rd = db.parse_flexible_release_date(res.get("release_date") or "")
                if rd:
                    conn.execute(
                        "UPDATE entries SET release_date = ?, updated_at = ? WHERE id = ?",
                        (rd, ts, row["id"]),
                    )
                    updated += 1
                    items_out.append(
                        {
                            "id": row["id"],
                            "title": row["title"],
                            "release_date": rd,
                            "source": res.get("source") or "",
                        }
                    )
            conn.commit()
        finally:
            conn.close()

    remaining = max(0, total_missing - updated)
    return {
        "checked": len(batch),
        "updated": updated,
        "remaining": remaining,
        "items": items_out,
    }
