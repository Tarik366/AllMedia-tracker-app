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

from .. import config, db, media_utils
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

GENRE_TR_MAP: dict[str, str] = {
    "action": "Aksiyon",
    "adventure": "Macera",
    "rpg": "RPG",
    "role-playing": "RPG",
    "role playing": "RPG",
    "role-playing games": "RPG",
    "simulation": "Simülasyon",
    "strategy": "Strateji",
    "indie": "Bağımsız",
    "racing": "Yarış",
    "sports": "Spor",
    "casual": "Gündelik",
    "massively multiplayer": "MMO",
    "mmo": "MMO",
    "free to play": "Ücretsiz",
    "free-to-play": "Ücretsiz",
    "shooter": "FPS / Nişancı",
    "fps": "FPS",
    "fighting": "Dövüş",
    "platformer": "Platform",
    "puzzle": "Bulmaca",
    "horror": "Korku",
    "survival": "Hayatta Kalma",
    "sci-fi": "Bilim Kurgu",
    "science fiction": "Bilim Kurgu",
    "fantasy": "Fantastik",
    "drama": "Dram",
    "comedy": "Komedi",
    "romance": "Romantik",
    "mystery": "Gizem",
    "thriller": "Gerilim",
    "crime": "Suç",
    "animation": "Animasyon",
    "documentary": "Belgesel",
    "family": "Aile",
    "history": "Tarih",
    "historical": "Tarih",
    "war": "Savaş",
    "music": "Müzik",
    "musical": "Müzikal",
    "slice of life": "Günlük Yaşam",
    "supernatural": "Doğaüstü",
    "psychological": "Psikolojik",
    "mecha": "Mecha",
    "seinen": "Seinen",
    "shounen": "Shounen",
    "shoujo": "Shoujo",
    "isekai": "Isekai",
    "ecchi": "Ecchi",
    "fiction": "Kurgu",
    "biography": "Biyografi",
    "philosophy": "Felsefe",
    "cyberpunk": "Cyberpunk",
    "stealth": "Gizlilik",
    "open world": "Açık Dünya",
    "flight": "Uçuş",
    "tactical": "Taktik",
    "visual novel": "Görsel Roman",
    "roguelike": "Roguelike",
    "metroidvania": "Metroidvania",
    "souls-like": "Souls-like",
    "action & adventure": "Aksiyon & Macera",
    "sci-fi & fantasy": "Bilim Kurgu & Fantastik",
}

_SKIP_GENRES = {"early access", "utilities", "software training", "video production", "web publishing", "accounting", "animation & modeling", "design & illustration"}


def normalize_genres(raw_list: Any, limit: int = 5) -> list[str]:
    """İnternetten gelen tür/genre listesini temizleyip Türkçe karşılıklarıyla tekilleştirir."""
    if isinstance(raw_list, str):
        raw_list = [p.strip() for p in re.split(r"[,;/]+", raw_list) if p.strip()]
    if not isinstance(raw_list, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_list:
        raw_name = item.get("description") or item.get("name") if isinstance(item, dict) else str(item or "")
        s = str(raw_name or "").strip()
        if not s:
            continue
        low = s.lower()
        if low in _SKIP_GENRES:
            continue
        mapped = GENRE_TR_MAP.get(low, s)
        clean = mapped.strip()[:36]
        k = clean.casefold()
        if clean and k not in seen:
            seen.add(k)
            out.append(clean)
            if len(out) >= limit:
                break
    return out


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


def _fetch_anilist_search(
    query: str,
    media_type: str = "ANIME",
    format_filter: str | None = None,
) -> list[dict[str, Any]]:
    if format_filter:
        gql = """
        query ($search: String, $type: MediaType, $format: MediaFormat) {
          Page(perPage: 8) {
            media(search: $search, type: $type, format: $format, sort: SEARCH_MATCH) {
              idMal
              title { romaji english }
              coverImage { extraLarge large }
              description(asHtml: false)
              episodes
              chapters
              volumes
              season
              seasonYear
              startDate { year month day }
              nextAiringEpisode { airingAt episode }
              studios(isMain: true) { nodes { name } }
              genres
            }
          }
        }
        """
        variables: dict[str, Any] = {"search": query, "type": media_type, "format": format_filter}
    else:
        gql = """
        query ($search: String, $type: MediaType) {
          Page(perPage: 8) {
            media(search: $search, type: $type, sort: SEARCH_MATCH) {
              idMal
              title { romaji english }
              coverImage { extraLarge large }
              description(asHtml: false)
              episodes
              chapters
              volumes
              season
              seasonYear
              startDate { year month day }
              nextAiringEpisode { airingAt episode }
              studios(isMain: true) { nodes { name } }
              genres
            }
          }
        }
        """
        variables = {"search": query, "type": media_type}
    payload = json.dumps({"query": gql, "variables": variables}).encode("utf-8")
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
        raw_mal_id = m.get("idMal")
        mal_kind = "anime" if media_type == "ANIME" else "manga"
        ext_id = f"mal:{mal_kind}:{int(raw_mal_id)}" if isinstance(raw_mal_id, int) and raw_mal_id > 0 else ""
        is_novel = format_filter == "NOVEL"
        display_title = (t_obj.get("english") or t_obj.get("romaji") or title).strip() if is_novel else title
        sub_label = f"{yr}{' · ' if yr else ''}Web / Light Novel".strip() if is_novel else f"{yr}{' · ' if yr and studios else ''}{studios}".strip()
        out.append(
            {
                "title": display_title,
                "subtitle": sub_label,
                "cover_url": cover,
                "fallback_cover_urls": fallbacks,
                "orientation": "vertical" if cover else "unknown",
                "progress_total": (m.get("episodes") if media_type == "ANIME" else (m.get("chapters") or m.get("volumes"))) or 0,
                "progress_unit": "bölüm",
                "platform_meta": "NovelUpdates / Light Novel" if is_novel else studios,
                "synopsis": clean_synopsis_text(m.get("description")),
                "genres": normalize_genres(m.get("genres") or []),
                "external_id": "" if is_novel else ext_id,
                **rel,
            }
        )
    return out


_NU_SERIES_URL_RE = re.compile(r"https?://(?:www\.)?novelupdates\.com/series/([a-z0-9][a-z0-9-]*)/?", re.IGNORECASE)


def extract_novelupdates_slug(raw: str) -> str:
    """NovelUpdates seri linkinden aranabilir başlık metni çıkarır."""
    m = _NU_SERIES_URL_RE.search(str(raw or "").strip())
    if not m:
        return ""
    return re.sub(r"-+", " ", m.group(1)).strip()


def _is_cloudflare_challenge(html_text: str) -> bool:
    low = (html_text or "").lower()
    markers = (
        "just a moment...",
        "cf-browser-verification",
        "challenge-platform",
        "attention required! | cloudflare",
        "verify you are human",
    )
    return any(mk in low for mk in markers)


def _strip_html_inline(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", str(raw or ""))
    return re.sub(r"\s+", " ", html_lib.unescape(txt)).strip()


def parse_novelupdates_search_html(html_text: str) -> list[dict[str, Any]]:
    """NovelUpdates arama sonuç sayfasındaki (.search_main_box_nu) serilerini ayrıştırır."""
    if not html_text or _is_cloudflare_challenge(html_text):
        return []
    blocks = re.split(r'<div\s+class="search_main_box_nu"', html_text)[1:9]
    out: list[dict[str, Any]] = []
    for blk in blocks:
        m_title = re.search(
            r'<div\s+class="search_title"[^>]*>.*?<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>',
            blk,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not m_title:
            continue
        series_url = html_lib.unescape(m_title.group(1)).strip()
        title = _strip_html_inline(m_title.group(2))
        if not title:
            continue

        m_img = re.search(r'<div\s+class="search_img_nu"[^>]*>.*?<img[^>]+src="([^"]+)"', blk, flags=re.I | re.S)
        cover = html_lib.unescape(m_img.group(1)).strip() if m_img else ""
        if cover.startswith("//"):
            cover = "https:" + cover

        m_ch = re.search(r"(\d+)\s*Chapters?", blk, flags=re.IGNORECASE)
        chapters = int(m_ch.group(1)) if m_ch else 0

        m_yr = re.search(r"\b(19\d{2}|20\d{2})\b", blk)
        yr = int(m_yr.group(1)) if m_yr else None
        rel = parse_release_date_info(year=yr, source="NovelUpdates") if yr else empty_release_info()
        rel["release_source"] = "NovelUpdates"

        raw_genres = re.findall(r'class="gennew\s+search"[^>]*>(.*?)</a>', blk, flags=re.I | re.S)
        genres = normalize_genres([_strip_html_inline(g) for g in raw_genres if _strip_html_inline(g)])

        m_desc = re.search(r'<div\s+class="search_body_nu"[^>]*>(.*?)</div>', blk, flags=re.I | re.S)
        desc_clean = ""
        if m_desc:
            body_chunk = re.sub(r'<div\s+class="search_(?:title|stats|genre)"[^>]*>.*?</div>', " ", m_desc.group(1), flags=re.I | re.S)
            desc_clean = clean_synopsis_text(_strip_html_inline(body_chunk))

        sub_parts = [p for p in (str(yr) if yr else "", "NovelUpdates", f"{chapters} bölüm" if chapters else "") if p]
        out.append(
            {
                "title": title,
                "subtitle": " · ".join(sub_parts),
                "cover_url": cover,
                "fallback_cover_urls": [],
                "orientation": "vertical" if cover else "unknown",
                "progress_total": chapters,
                "progress_unit": "bölüm",
                "platform_meta": "NovelUpdates",
                "synopsis": desc_clean,
                "genres": genres,
                "source_url": series_url,
                **rel,
            }
        )
    return out


def parse_novelupdates_series_html(html_text: str, page_url: str = "") -> dict[str, Any] | None:
    """Doğrudan yapıştırılan NovelUpdates seri sayfasını ayrıştırır."""
    if not html_text or _is_cloudflare_challenge(html_text):
        return None
    m_title = re.search(r'<div\s+class="seriestitlenu"[^>]*>(.*?)</div>', html_text, flags=re.I | re.S)
    title = _strip_html_inline(m_title.group(1)) if m_title else ""
    if not title:
        return None

    m_img = re.search(r'<div\s+class="seriesimg"[^>]*>.*?<img[^>]+src="([^"]+)"', html_text, flags=re.I | re.S)
    cover = html_lib.unescape(m_img.group(1)).strip() if m_img else ""
    if cover.startswith("//"):
        cover = "https:" + cover

    m_desc = re.search(r'<div\s+id="editdescription"[^>]*>(.*?)</div>', html_text, flags=re.I | re.S)
    synopsis = clean_synopsis_text(_strip_html_inline(m_desc.group(1))) if m_desc else ""

    m_yr = re.search(r'<div\s+id="edityear"[^>]*>.*?(19\d{2}|20\d{2})', html_text, flags=re.I | re.S)
    yr = int(m_yr.group(1)) if m_yr else None
    rel = parse_release_date_info(year=yr, source="NovelUpdates") if yr else empty_release_info()
    rel["release_source"] = "NovelUpdates"

    m_auth = re.search(r'<div\s+id="showauthors"[^>]*>(.*?)</div>', html_text, flags=re.I | re.S)
    author = _strip_html_inline(m_auth.group(1)) if m_auth else ""

    m_gbox = re.search(r'<div\s+id="seriesgenre"[^>]*>(.*?)</div>', html_text, flags=re.I | re.S)
    raw_genres = re.findall(r"<a[^>]*>(.*?)</a>", m_gbox.group(1), flags=re.I | re.S) if m_gbox else []
    genres = normalize_genres([_strip_html_inline(g) for g in raw_genres if _strip_html_inline(g)])

    m_ch = re.search(r"(\d+)\s*(?:Web\s+Novel\s+)?Chapters?", html_text, flags=re.I)
    chapters = int(m_ch.group(1)) if m_ch else 0

    sub_parts = [p for p in (str(yr) if yr else "", "NovelUpdates", author) if p]
    return {
        "title": title,
        "subtitle": " · ".join(sub_parts),
        "cover_url": cover,
        "fallback_cover_urls": [],
        "orientation": "vertical" if cover else "unknown",
        "progress_total": chapters,
        "progress_unit": "bölüm",
        "platform_meta": author or "NovelUpdates",
        "synopsis": synopsis,
        "genres": genres,
        "source_url": page_url,
        **rel,
    }


def _fetch_novelupdates(query: str) -> list[dict[str, Any]]:
    """NovelUpdates serilerini standart HTTP ile dener; bot/Cloudflare engeli varsa sessizce geri çekilir."""
    q = str(query or "").strip()
    if not q:
        return []
    try:
        if _NU_SERIES_URL_RE.match(q):
            raw, _ = media_utils.fetch_url_bytes(q, timeout=4.5)
            item = parse_novelupdates_series_html(raw.decode("utf-8", errors="replace"), page_url=q)
            return [item] if item else []
        encoded_nu = urllib.parse.quote_plus(q)
        url = f"https://www.novelupdates.com/?s={encoded_nu}&post_type=seriesplans"
        raw, _ = media_utils.fetch_url_bytes(url, timeout=4.5)
        return parse_novelupdates_search_html(raw.decode("utf-8", errors="replace"))
    except Exception:
        return []


def _load_optional_steamgriddb_key() -> str:
    try:
        with db.DB_LOCK:
            conn = db.get_db()
            try:
                cfg = db.load_cover_settings(conn)
            finally:
                conn.close()
        return str(cfg.get("steamgriddb_api_key") or "").strip()
    except Exception:
        return ""


def build_steam_asset_urls(appid: int, assets: dict[str, Any]) -> dict[str, list[str]]:
    """Steam IStoreBrowseService assets sözlüğünden hash'li dikey ve yatay CDN URL'lerini üretir."""
    fmt = str((assets or {}).get("asset_url_format") or f"steam/apps/{appid}/${{FILENAME}}").strip()
    if "${FILENAME}" not in fmt:
        fmt = f"steam/apps/{appid}/${{FILENAME}}"
    base = "https://shared.fastly.steamstatic.com/store_item_assets/"
    verticals: list[str] = []
    horizontals: list[str] = []

    def _mk(fname: Any) -> str:
        f = str(fname or "").strip().lstrip("/")
        if not f:
            return ""
        if f.startswith("http://") or f.startswith("https://"):
            return f
        return base + fmt.replace("${FILENAME}", f).lstrip("/")

    for key in ("library_capsule_2x", "library_capsule"):
        u = _mk((assets or {}).get(key))
        if u and u not in verticals:
            verticals.append(u)

    for key in ("header_2x", "header", "main_capsule_2x", "main_capsule"):
        u = _mk((assets or {}).get(key))
        if u and u not in horizontals:
            horizontals.append(u)

    return {"vertical": verticals, "horizontal": horizontals}


def _fetch_steam_store_browse_batch(appids: list[int]) -> dict[int, dict[str, Any]]:
    """Tek istekle tüm Steam appid'leri için yeni hash'li library_capsule_2x, çıkış tarihi ve özet çeker (API key gerekmez)."""
    clean_ids = [int(a) for a in dict.fromkeys(appids) if a][:10]
    if not clean_ids:
        return {}
    try:
        inp = {
            "ids": [{"appid": a} for a in clean_ids],
            "context": {"language": "english", "country_code": "US"},
            "data_request": {
                "include_assets": True,
                "include_release": True,
                "include_basic_info": True,
            },
        }
        qs = urllib.parse.urlencode({"input_json": json.dumps(inp, separators=(",", ":"))})
        raw, _ = media_utils.fetch_url_bytes(
            f"https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?{qs}",
            timeout=5.0,
        )
        items = ((json.loads(raw.decode("utf-8", errors="replace")).get("response") or {}).get("store_items") or [])
        out: dict[int, dict[str, Any]] = {}
        for it in items:
            aid = it.get("appid")
            if not isinstance(aid, int):
                continue
            urls = build_steam_asset_urls(aid, it.get("assets") or {})
            rel = empty_release_info()
            r_obj = it.get("release") or {}
            custom_msg = str(r_obj.get("custom_release_date_message") or "").strip()
            ts_rel = r_obj.get("steam_release_date")
            if custom_msg:
                rel = parse_release_date_info(custom_msg, source="Steam")
            elif isinstance(ts_rel, int) and ts_rel > 0:
                try:
                    dt_str = datetime.fromtimestamp(ts_rel, tz=timezone.utc).date().isoformat()
                    rel = parse_release_date_info(dt_str, source="Steam")
                except Exception:
                    pass
            desc = clean_synopsis_text((it.get("basic_info") or {}).get("short_description") or "")
            out[aid] = {
                "vertical_urls": urls["vertical"],
                "horizontal_urls": urls["horizontal"],
                "release": rel,
                "synopsis": desc,
            }
        return out
    except Exception:
        return {}


def _fetch_steamgriddb_vertical_covers(
    title: str,
    steam_appid: int | None = None,
    api_key: str = "",
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Opsiyonel SteamGridDB API Key varsa 600x900 dikey oyun kapaklarını çeker."""
    key = (api_key or _load_optional_steamgriddb_key()).strip()
    if not key:
        return []
    headers = {"Authorization": f"Bearer {key}", "User-Agent": "MedyaGunlugu/2.0"}

    def _sgdb_get(path: str) -> dict[str, Any]:
        req = urllib.request.Request(f"https://www.steamgriddb.com/api/v2{path}", headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return json.loads(resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace"))

    grids: list[dict[str, Any]] = []
    try:
        if steam_appid:
            data = _sgdb_get(f"/grids/steam/{int(steam_appid)}?dimensions=600x900&limit={limit}")
            grids = data.get("data") or []
        if not grids and title.strip():
            enc = urllib.parse.quote(title.strip())
            sdata = _sgdb_get(f"/search/autocomplete/{enc}")
            matches = sdata.get("data") or []
            if matches and matches[0].get("id"):
                gid = int(matches[0]["id"])
                gdata = _sgdb_get(f"/grids/game/{gid}?dimensions=600x900&limit={limit}")
                grids = gdata.get("data") or []
    except Exception:
        return []

    out: list[dict[str, Any]] = []
    for g in grids[:limit]:
        url = str(g.get("url") or "").strip()
        if not url:
            continue
        out.append(
            {
                "url": url,
                "thumb": str(g.get("thumb") or url).strip(),
                "orientation": "vertical",
                "source": "SteamGridDB 600×900",
                "label": str(g.get("style") or "Dikey Afiş").capitalize(),
            }
        )
    return out


def _fetch_steam_release_date(appid: int) -> tuple[dict[str, Any], str, list[str]]:
    try:
        raw, _ = media_utils.fetch_url_bytes(
            f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=release_date,short_description,genres&l=english",
            timeout=3.5,
        )
        data = json.loads(raw.decode("utf-8", errors="replace")).get(str(appid)) or {}
        if not data.get("success"):
            return empty_release_info(), "", []
        inner = data.get("data") or {}
        rd = inner.get("release_date") or {}
        date_str = str(rd.get("date") or "").strip()
        desc = clean_synopsis_text(inner.get("short_description") or "")
        genres = normalize_genres(inner.get("genres") or [])
        rel = parse_release_date_info(date_str, source="Steam") if date_str else empty_release_info()
        return rel, desc, genres
    except Exception:
        return empty_release_info(), "", []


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
                j_mal_id = item.get("mal_id")
                j_ext = f"mal:anime:{int(j_mal_id)}" if isinstance(j_mal_id, int) and j_mal_id > 0 else ""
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
                        "genres": normalize_genres(item.get("genres") or []),
                        "external_id": j_ext,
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
                jm_mal_id = item.get("mal_id")
                jm_ext = f"mal:manga:{int(jm_mal_id)}" if isinstance(jm_mal_id, int) and jm_mal_id > 0 else ""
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
                        "genres": normalize_genres(item.get("genres") or []),
                        "external_id": jm_ext,
                        **rel,
                    }
                )

    elif category == "book":
        nu_slug_query = extract_novelupdates_slug(q)
        book_q = nu_slug_query or q
        book_encoded = urllib.parse.quote(book_q)

        def _fetch_nu_books() -> list[dict[str, Any]]:
            return _fetch_novelupdates(q)

        def _fetch_anilist_novels() -> list[dict[str, Any]]:
            try:
                return _fetch_anilist_search(book_q, "MANGA", format_filter="NOVEL")
            except Exception:
                return []

        def _fetch_google_books() -> list[dict[str, Any]]:
            try:
                raw_g, _ = media_utils.fetch_url_bytes(
                    f"https://www.googleapis.com/books/v1/volumes?q={book_encoded}&maxResults=8&printType=books",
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
                                "genres": normalize_genres(info.get("categories") or []),
                                **rel,
                            }
                        )
                return out
            except Exception:
                return []

        def _fetch_open_library() -> list[dict[str, Any]]:
            try:
                raw_o, _ = media_utils.fetch_url_bytes(
                    f"https://openlibrary.org/search.json?q={book_encoded}&limit=8&fields=title,author_name,cover_i,first_publish_year,number_of_pages_median,subject",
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
                                "synopsis": "",
                                "genres": normalize_genres((doc.get("subject") or [])[:8]),
                                **rel,
                            }
                        )
                return out
            except Exception:
                return []

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            f_nu = pool.submit(_fetch_nu_books)
            f_ln = pool.submit(_fetch_anilist_novels)
            f_gb = pool.submit(_fetch_google_books)
            f_ol = pool.submit(_fetch_open_library)
            nu_list = f_nu.result()
            ln_list = f_ln.result()
            gb_list = f_gb.result()
            ol_list = f_ol.result()

        # Prioritize NovelUpdates + Web/Light Novels first when NU URL or strong novel hit exists
        merged_books = (nu_list + ln_list + gb_list + ol_list) if nu_slug_query else (nu_list + gb_list[:4] + ln_list + gb_list[4:] + ol_list)
        seen_keys: set[str] = set()
        for item in merged_books:
            key = db.norm_title_key(item["title"])
            if not item.get("cover_url") or key in seen_keys:
                continue
            seen_keys.add(key)
            results.append(item)
            if len(results) >= 12:
                break
        if not results:
            results = merged_books[:8]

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
                    "genres": normalize_genres(show.get("genres") or []),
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
                            "genres": normalize_genres([item.get("primaryGenreName")] if item.get("primaryGenreName") else []),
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
        sgdb_key = _load_optional_steamgriddb_key()

        def _fetch_steam() -> list[dict[str, Any]]:
            try:
                raw_s, _ = media_utils.fetch_url_bytes(
                    f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US",
                    timeout=6.0,
                )
                return json.loads(raw_s.decode("utf-8", errors="replace")).get("items", [])[:6]
            except Exception:
                return []

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_steam = pool.submit(_fetch_steam)
            f_wiki = pool.submit(search_wikipedia_vertical_covers, q, "video game", 6, True)
            f_sgdb = pool.submit(_fetch_steamgriddb_vertical_covers, q, None, sgdb_key, 4) if sgdb_key else None
            steam_items = f_steam.result()
            wiki_items = f_wiki.result()
            sgdb_covers = f_sgdb.result() if f_sgdb else []

        steam_appids = [int(it["id"]) for it in steam_items if it.get("id")]
        browse_map = _fetch_steam_store_browse_batch(steam_appids) if steam_appids else {}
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
            steam_genres: list[str] = []
            used_hashed_steam = False

            if appid:
                b_info = browse_map.get(int(appid))
                if b_info:
                    for u in b_info.get("vertical_urls") or []:
                        if u not in vertical_candidates:
                            vertical_candidates.append(u)
                            used_hashed_steam = True
                    for u in b_info.get("horizontal_urls") or []:
                        if u not in horizontal_fallbacks:
                            horizontal_fallbacks.append(u)
                    if b_info.get("release", {}).get("release_date"):
                        rel = b_info["release"]
                    if b_info.get("synopsis"):
                        steam_syn = b_info["synopsis"]

                # Fallback to legacy unhashed Steam vertical URLs only if StoreBrowse had none
                if not vertical_candidates:
                    steam_verticals = [
                        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg",
                        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
                        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg",
                        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_capsule.jpg",
                    ]
                    for sv in steam_verticals:
                        if media_utils.url_exists_quick(sv, timeout=1.6):
                            vertical_candidates.append(sv)
                            break

                # Always enrich genres (and fallback date/synopsis) from Steam appdetails
                rd_fb, syn_fb, genres_fb = _fetch_steam_release_date(int(appid))
                if not rel.get("release_date") and rd_fb.get("release_date"):
                    rel = rd_fb
                if not steam_syn and syn_fb:
                    steam_syn = syn_fb
                if genres_fb:
                    steam_genres = genres_fb

                # Optional SteamGridDB 600x900 fallback by exact Steam AppID
                if not vertical_candidates and sgdb_key:
                    for g in _fetch_steamgriddb_vertical_covers(name, int(appid), sgdb_key, 2):
                        if g["url"] not in vertical_candidates:
                            vertical_candidates.append(g["url"])

                if wiki_match and wiki_match.get("cover_url") and wiki_match["cover_url"] not in vertical_candidates:
                    vertical_candidates.append(wiki_match["cover_url"])

                hdr = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
                if hdr not in horizontal_fallbacks:
                    horizontal_fallbacks.append(hdr)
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

            if item.get("tiny_image") and item["tiny_image"] not in horizontal_fallbacks:
                horizontal_fallbacks.append(item["tiny_image"])

            all_urls = vertical_candidates + horizontal_fallbacks
            primary = all_urls[0] if all_urls else ""
            rest = all_urls[1:] if len(all_urls) > 1 else []
            orientation = "vertical" if vertical_candidates else "horizontal"
            sub_lbl = (
                "Steam 2x · PC" if used_hashed_steam
                else ("Steam / PC" if (vertical_candidates and (not wiki_match or vertical_candidates[0] != wiki_match.get("cover_url")))
                      else ("Box Art · PC" if vertical_candidates else "Steam (Yatay)"))
            )

            return {
                "title": name,
                "subtitle": sub_lbl,
                "cover_url": primary,
                "fallback_cover_url": rest[0] if rest else "",
                "fallback_cover_urls": rest,
                "orientation": orientation,
                "progress_total": 0,
                "progress_unit": "saat",
                "platform_meta": "PC",
                "synopsis": steam_syn,
                "genres": steam_genres,
                "steam_appid": int(appid) if appid else None,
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
                w_cover = witem.get("cover_url") or (sgdb_covers[0]["url"] if sgdb_covers else "")
                results.append(
                    {
                        "title": witem["title"],
                        "subtitle": "Wikipedia / Wikidata",
                        "cover_url": w_cover,
                        "fallback_cover_url": "",
                        "fallback_cover_urls": [g["url"] for g in sgdb_covers[1:3]] if sgdb_covers else [],
                        "orientation": "vertical" if w_cover else "unknown",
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
        if "genres" not in r:
            r["genres"] = []
        cleaned_out.append(r)
    return cleaned_out


def fetch_media_genres(category: str, title: str) -> dict[str, Any]:
    """Verilen eser adı ve kategori için internetten tür (genre) listesi çeker ve Türkçe normalize eder."""
    q = str(title or "").strip()
    if not q:
        return {"genres": [], "tags": "", "source": ""}
    cat = category if category in config.VALID_CATEGORIES else "game"

    try:
        items = search_online_media(cat, q)
    except Exception:
        items = []

    best_genres: list[str] = []
    source = ""
    q_key = db.norm_title_key(q)
    for it in items:
        g = normalize_genres(it.get("genres") or [])
        if not g:
            continue
        if db.norm_title_key(it.get("title") or "") == q_key or _titles_match_roughly(q, it.get("title") or ""):
            best_genres = g
            source = str(it.get("release_source") or it.get("subtitle") or "İnternet").split("·")[0].strip()
            break
        if not best_genres:
            best_genres = g
            source = str(it.get("release_source") or it.get("subtitle") or "İnternet").split("·")[0].strip()

    return {
        "genres": best_genres,
        "tags": ", ".join(best_genres),
        "source": source,
    }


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


def fetch_alternative_covers(category: str, title: str) -> list[dict[str, Any]]:
    """Tek bir eser için tüm kaynaklardan (Steam 2x, SteamGridDB, Wikipedia, AniList, TMDB vb.) alternatif dikey kapaklar toplar."""
    q = title.strip()
    if not q:
        return []
    seen: set[str] = set()
    covers: list[dict[str, Any]] = []

    def _add(url: str, source: str, orientation: str = "vertical", label: str = "") -> None:
        u = str(url or "").strip()
        if not u or u in seen:
            return
        seen.add(u)
        covers.append(
            {
                "url": u,
                "source": source,
                "orientation": orientation,
                "label": label or source,
            }
        )

    hits = search_online_media(category, q)
    # Prioritize matching titles first
    matched_hits = [h for h in hits if _titles_match_roughly(q, h.get("title") or "")]
    ordered_hits = matched_hits + [h for h in hits if h not in matched_hits]

    matched_appid = None
    for h in ordered_hits[:8]:
        if category == "game" and not matched_appid and h.get("steam_appid"):
            matched_appid = h["steam_appid"]
        if h.get("cover_url"):
            _add(
                h["cover_url"],
                h.get("subtitle") or h.get("release_source") or "Kaynak",
                h.get("orientation") or "vertical",
                h.get("title") or "",
            )
        for fb in (h.get("fallback_cover_urls") or [])[:3]:
            # Only include fallback URLs that look vertical (skip tiny/header horizontal fallbacks when we already have verticals)
            if any(tok in fb.lower() for tok in ("library_capsule", "library_600x900", "wikimedia", "anilist", "myanimelist", "tmdb", "openlibrary", "books.google", "600x900")):
                _add(fb, "Alternatif Dikey", "vertical", h.get("title") or "")

    # For games: also pull up to 8 SteamGridDB 600x900 grids (if API key configured)
    if category == "game":
        sgdb_key = _load_optional_steamgriddb_key()
        if sgdb_key:
            for g in _fetch_steamgriddb_vertical_covers(q, matched_appid, sgdb_key, limit=8):
                _add(g["url"], g["source"], "vertical", g["label"])

    covers.sort(key=lambda c: 0 if c["orientation"] == "vertical" else 1)
    return covers[:16]


def _inspect_local_cover_orientation(cover_url: str) -> str:
    """Yerel /api/covers/<dosya> görselinin gerçek piksel oranını diskten anında okur."""
    cu = str(cover_url or "").strip()
    if not cu:
        return "missing"
    if cu.startswith("/api/covers/"):
        fname = cu.removeprefix("/api/covers/").strip()
        fpath = config.COVERS_DIR / fname
        if not fpath.is_file():
            return "missing"
        try:
            raw = fpath.read_bytes()[:65536]
            w, h = media_utils.get_image_dimensions(raw)
            if w > 0 and h > 0:
                return media_utils.classify_orientation(w, h)
        except Exception:
            return "unknown"
    return "remote"


def audit_library_covers() -> dict[str, Any]:
    """Kütüphanedeki tüm kapakları ağ kullanmadan yerel olarak denetler (dikey / yatay / eksik)."""
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            rows = conn.execute(
                "SELECT id, title, category, cover_url FROM entries WHERE category != 'youtube' ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        finally:
            conn.close()

    vertical = 0
    horizontal = 0
    missing = 0
    remote = 0
    upgradeable: list[dict[str, Any]] = []

    for r in rows:
        ori = _inspect_local_cover_orientation(r["cover_url"] or "")
        if ori == "vertical":
            vertical += 1
        elif ori == "horizontal":
            horizontal += 1
            upgradeable.append({"id": r["id"], "title": r["title"], "category": r["category"], "reason": "horizontal"})
        elif ori == "missing":
            missing += 1
            upgradeable.append({"id": r["id"], "title": r["title"], "category": r["category"], "reason": "missing"})
        else:
            if not (r["cover_url"] or "").strip():
                missing += 1
                upgradeable.append({"id": r["id"], "title": r["title"], "category": r["category"], "reason": "missing"})
            else:
                remote += 1

    return {
        "total": len(rows),
        "vertical": vertical,
        "horizontal": horizontal,
        "missing": missing,
        "remote": remote,
        "upgradeable_count": len(upgradeable),
        "upgradeable": upgradeable[:50],
    }


def upgrade_library_covers_to_vertical(limit: int = 20) -> dict[str, Any]:
    """Yatay veya eksik kapaklı kayıtları yeni hash'li Steam 2x / SteamGridDB / dikey kaynaklarla yükseltir."""
    limit = max(1, min(40, int(limit or 20)))
    audit = audit_library_covers()
    targets = audit["upgradeable"][:limit]
    if not targets:
        return {"checked": 0, "upgraded": 0, "remaining": 0, "items": []}

    def _find_and_cache(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
        try:
            alts = fetch_alternative_covers(row["category"], row["title"])
            v_urls = [c["url"] for c in alts if c.get("orientation") == "vertical"]
            if not v_urls:
                return row, None
            cached = media_utils.cache_remote_cover_detailed(
                v_urls[0],
                fallback_urls=v_urls[1:4],
                prefer_vertical=True,
            )
            if cached.get("cached") and cached.get("orientation") == "vertical" and cached.get("cover_url"):
                return row, cached
        except Exception:
            pass
        return row, None

    results: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(targets))) as pool:
        for pair in pool.map(_find_and_cache, targets):
            results.append(pair)

    upgraded = 0
    items_out: list[dict[str, Any]] = []
    ts = db.now_iso()
    with db.DB_LOCK:
        conn = db.get_db()
        try:
            for row, cached in results:
                if not cached:
                    continue
                conn.execute(
                    "UPDATE entries SET cover_url = ?, updated_at = ? WHERE id = ?",
                    (cached["cover_url"], ts, row["id"]),
                )
                upgraded += 1
                items_out.append(
                    {
                        "id": row["id"],
                        "title": row["title"],
                        "cover_url": cached["cover_url"],
                        "width": cached.get("width", 0),
                        "height": cached.get("height", 0),
                    }
                )
            conn.commit()
        finally:
            conn.close()

    after_audit = audit_library_covers()
    return {
        "checked": len(targets),
        "upgraded": upgraded,
        "remaining": after_audit["upgradeable_count"],
        "items": items_out,
    }
