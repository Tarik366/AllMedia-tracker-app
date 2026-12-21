# -*- coding: utf-8 -*-
"""
Medya Günlüğü — Tam Kapsamlı Otomatik Test Paketi (standart unittest, sıfır dış bağımlılık).
Çalıştırmak için: python -m unittest discover -s tests -v
Testler geçici bir klasör kullanır; kullanıcının gerçek data/ veritabanına HİÇ dokunmaz.
"""

from __future__ import annotations

import base64
import gzip
import json
import shutil
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path

from backend import config, db, media_utils
from backend.router import AppHandler


def make_png(w: int, h: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


def make_jpeg(w: int, h: int) -> bytes:
    sof0 = struct.pack(">BHHB", 8, h, w, 3) + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    return b"\xff\xd8\xff\xc0" + struct.pack(">H", len(sof0) + 2) + sof0 + b"\xff\xd9"


def make_gif(w: int, h: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", w, h) + b"\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"


class MedyaGunluguEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._orig_paths = (config.DATA_DIR, config.COVERS_DIR, config.GIFS_DIR, config.DB_PATH)
        cls._tmp = Path(tempfile.mkdtemp(prefix="medya_test_"))
        config.DATA_DIR = cls._tmp / "data"
        config.COVERS_DIR = config.DATA_DIR / "covers"
        config.GIFS_DIR = config.DATA_DIR / "gifs"
        config.DB_PATH = config.DATA_DIR / "media_tracker.db"
        db.init_db()

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), AppHandler)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls._srv_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._srv_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        config.DATA_DIR, config.COVERS_DIR, config.GIFS_DIR, config.DB_PATH = cls._orig_paths
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def req(self, method: str, path: str, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"} if data is not None else {},
        )
        with urllib.request.urlopen(r, timeout=8) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()

    def test_01_static_modular_assets_serve(self) -> None:
        assets = [
            "/", "/widget", "/widget.css", "/widget.js",
            "/css/base.css", "/css/library.css", "/css/features.css", "/css/archive.css",
            "/js/main.js", "/js/core.js", "/js/dashboard.js", "/js/library.js",
            "/js/episodes.js", "/js/tierlist.js", "/js/awards.js", "/js/calendar.js",
            "/js/youtube.js", "/js/gifs.js", "/js/search_engines.js", "/js/settings.js",
        ]
        for a in assets:
            st, _, raw = self.req("GET", a)
            self.assertEqual(st, 200, f"Asset failed: {a}")
            self.assertGreater(len(raw), 100, f"Asset empty: {a}")

        # Verify balanced delimiters in every JS module + widget.js to catch stray braces early
        js_targets = list((config.STATIC_DIR / "js").glob("*.js")) + [config.STATIC_DIR / "widget.js"]
        for js_file in js_targets:
            txt = js_file.read_text(encoding="utf-8")
            self.assertEqual(txt.count("{"), txt.count("}"), f"Unbalanced {{}} in {js_file.name}")
            self.assertEqual(txt.count("("), txt.count(")"), f"Unbalanced () in {js_file.name}")
            self.assertEqual(txt.count("["), txt.count("]"), f"Unbalanced [] in {js_file.name}")

    def test_02_image_dimension_and_youtube_id_helpers(self) -> None:
        self.assertEqual(media_utils.get_image_dimensions(make_png(600, 900)), (600, 900))
        self.assertEqual(media_utils.get_image_dimensions(make_jpeg(460, 215)), (460, 215))
        self.assertEqual(media_utils.get_image_dimensions(make_gif(320, 240)), (320, 240))
        self.assertEqual(media_utils.classify_orientation(600, 900), "vertical")
        self.assertEqual(media_utils.classify_orientation(460, 215), "horizontal")
        self.assertEqual(media_utils.extract_youtube_id("https://youtu.be/dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(media_utils.extract_youtube_id("https://youtube.com/shorts/abcDEF12345"), "abcDEF12345")

    def test_03_entries_tierlist_awards_and_episodes(self) -> None:
        st, _, raw = self.req("POST", "/api/entries", {
            "title": "Severance", "category": "series", "status": "in_progress", "rating": 9.0,
        })
        self.assertEqual(st, 201)
        eid = json.loads(raw)["entry"]["id"]

        # Episodes bulk + upsert + metadata + mark-up-to
        st, _, raw = self.req("POST", f"/api/entries/{eid}/episodes/bulk", {"season": 1, "count": 9})
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["added"], 9)

        st, _, raw = self.req("PUT", f"/api/entries/{eid}/episodes/upsert", {
            "season": 1, "episode_number": 9, "title": "The We We Are",
            "rating": 10, "watched": True, "note": "Final!", "air_date": "2022-04-08",
            "runtime": 40, "is_filler": False, "is_recap": False, "sync_progress": True,
        })
        ep_res = json.loads(raw)
        self.assertEqual(ep_res["stats"]["avg_rating"], 10.0)
        self.assertEqual(ep_res["entry"]["progress_current"], 1)

        # Tier list & Awards
        st, _, _ = self.req("PUT", "/api/tierlist", {
            "list_key": "2026:all:completed", "title": "2026 Tier",
            "tiers": config.DEFAULT_TIERS, "placements": {"S": [eid]},
        })
        self.assertEqual(st, 200)

        st, _, _ = self.req("PUT", "/api/awards", {
            "list_key": "year:2026", "title": "2026 Ödüllerim",
            "awards": [{"id": "a1", "icon": "🏆", "title": "Yılın Dizisi", "winner_id": eid, "nominee_ids": [], "note": "Müthiş"}],
        })
        self.assertEqual(st, 200)
        _, _, raw_aw = self.req("GET", "/api/awards?key=year:2026")
        self.assertEqual(json.loads(raw_aw)["awards"][0]["winner_id"], eid)

    def test_04_search_engines_widget_and_tmdb_redaction(self) -> None:
        _, _, raw = self.req("GET", "/api/settings/search-engines")
        se = json.loads(raw)["search_engines"]
        se["manga"] = [{"name": "MangaDex", "url": "https://mangadex.org/titles?q=%s"}]
        st, _, _ = self.req("PUT", "/api/settings/search-engines", {"search_engines": se})
        self.assertEqual(st, 200)

        # Reject javascript: URL
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            bad = dict(se)
            bad["manga"] = [{"name": "Bad", "url": "javascript:alert(1)"}]
            self.req("PUT", "/api/settings/search-engines", {"search_engines": bad})
        self.assertEqual(ctx.exception.code, 400)

        # Widget config (including Calendar & Releases modes + Sade Mod)
        st, _, raw = self.req("PUT", "/api/settings/widget", {
            "config": {
                "default_tab": "releases",
                "opacity": 0.85,
                "hide_tabs": True,
                "releases_scope": "upcoming",
                "releases_hype_only": True,
            }
        })
        self.assertEqual(st, 200)
        wcfg = json.loads(raw)["config"]
        self.assertEqual(wcfg["default_tab"], "releases")
        self.assertEqual(wcfg["opacity"], 0.85)
        self.assertTrue(wcfg["hide_tabs"])
        self.assertEqual(wcfg["releases_scope"], "upcoming")
        self.assertTrue(wcfg["releases_hype_only"])

        # TMDB key saved locally but redacted on export
        self.req("PUT", "/api/settings/episodes", {"settings": {"tmdb_api_key": "secret_key_xyz", "tmdb_language": "tr-TR"}})
        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        self.assertEqual(exp["settings"]["episode_settings"]["tmdb_api_key"], "")

    def test_05_mal_xml_gzip_smart_sync(self) -> None:
        xml_gz = gzip.compress(b"""<?xml version="1.0" encoding="UTF-8"?>
        <myanimelist><anime>
          <series_animedb_id>52991</series_animedb_id>
          <series_title>Sousou no Frieren</series_title>
          <series_episodes>28</series_episodes>
          <my_watched_episodes>14</my_watched_episodes>
          <my_start_date>2026-01-10</my_start_date>
          <my_finish_date>0000-00-00</my_finish_date>
          <my_score>9</my_score>
          <my_status>Watching</my_status>
          <my_comments>Harika</my_comments>
        </anime></myanimelist>""")
        st, _, raw = self.req("POST", "/api/sync/mal/xml", {
            "content_base64": base64.b64encode(xml_gz).decode("ascii"),
            "mode": "smart",
        })
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["added"], 1)

        # Re-sync updates without duplicating
        st, _, raw2 = self.req("POST", "/api/sync/mal/xml", {
            "content_base64": base64.b64encode(xml_gz).decode("ascii"),
            "mode": "smart",
        })
        res2 = json.loads(raw2)
        self.assertEqual(res2["added"], 0)
        self.assertEqual(res2["updated"], 1)

    def test_06_vertical_cover_priority_youtube_and_gifs(self) -> None:
        blank = make_gif(1, 1)
        horiz = make_jpeg(460, 215)
        vert = make_png(600, 900)
        sample_gif = make_gif(320, 240)

        class MockMedia(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                routes = {
                    "/blank.gif": (blank, "image/gif"),
                    "/horiz.jpg": (horiz, "image/jpeg"),
                    "/vert.png": (vert, "image/png"),
                    "/cat.gif": (sample_gif, "image/gif"),
                }
                if self.path in routes:
                    data, ct = routes[self.path]
                    self.send_response(200)
                    self.send_header("Content-Type", ct)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_response(404)
                    self.end_headers()

        msrv = HTTPServer(("127.0.0.1", 0), MockMedia)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            st, _, raw = self.req("POST", "/api/covers/cache", {
                "url": f"http://127.0.0.1:{mp}/blank.gif",
                "fallback_urls": [f"http://127.0.0.1:{mp}/horiz.jpg", f"http://127.0.0.1:{mp}/vert.png"],
                "prefer_vertical": True,
            })
            self.assertEqual(st, 200)
            self.assertEqual(json.loads(raw)["orientation"], "vertical")

            # GIF cache + CRUD + full export/import round-trip
            st, _, raw = self.req("POST", "/api/gifs/cache", {"url": f"http://127.0.0.1:{mp}/cat.gif"})
            gurl = json.loads(raw)["gif_url"]
            st, _, raw = self.req("POST", "/api/gifs", {"title": "Test GIF", "gif_url": gurl, "tags": "Komik"})
            self.assertEqual(st, 201)

            st, _, exp_raw = self.req("GET", "/api/export")
            exp = json.loads(exp_raw)
            st, _, imp_raw = self.req("POST", "/api/import", {"mode": "replace", "data": exp})
            self.assertEqual(st, 200)
            self.assertGreaterEqual(json.loads(imp_raw)["imported_count"], 2)
        finally:
            msrv.shutdown()
            msrv.server_close()

    def test_07_calendar_heatmap_and_upcoming_releases(self) -> None:
        # Create upcoming custom release with high hype priority & cover_url
        st, _, raw = self.req("POST", "/api/calendar/events", {
            "title": "GTA VI",
            "category": "game",
            "event_date": "2026-12-30",
            "event_type": "release",
            "priority": "high",
            "cover_url": "/api/covers/gta6_test.jpg",
            "notes": "Cikis gunu oynanacak",
        })
        self.assertEqual(st, 201)
        ev_data = json.loads(raw)["event"]
        ev_id = ev_data["id"]
        self.assertEqual(ev_data["priority"], "high")
        self.assertEqual(ev_data["cover_url"], "/api/covers/gta6_test.jpg")

        # Create a planned backlog entry with low priority to verify cross-view priority propagation
        st, _, raw = self.req("POST", "/api/entries", {
            "title": "Hollow Knight Silksong",
            "category": "game",
            "status": "planned",
            "start_date": "2026-12-31",
            "priority": "high",
        })
        self.assertEqual(st, 201)
        self.assertEqual(json.loads(raw)["entry"]["priority"], "high")

        # Overview aggregates activity days, scheduled days, priority, cover_url, and upcoming countdown
        st, _, raw = self.req("GET", "/api/calendar?year=2026")
        self.assertEqual(st, 200)
        ov = json.loads(raw)
        self.assertIn("2026-12-30", ov["scheduled_days"])
        gta_up = next((u for u in ov["upcoming"] if u["title"] == "GTA VI"), None)
        self.assertIsNotNone(gta_up)
        self.assertEqual(gta_up["priority"], "high")
        self.assertEqual(gta_up["cover_url"], "/api/covers/gta6_test.jpg")
        silk_up = next((u for u in ov["upcoming"] if u["title"] == "Hollow Knight Silksong"), None)
        self.assertIsNotNone(silk_up)
        self.assertEqual(silk_up["priority"], "high")
        self.assertGreaterEqual(ov["stats"]["active_days"], 1)

        # Promote upcoming release to library with 1 click -> carries cover_url & priority
        st, _, raw = self.req("POST", f"/api/calendar/events/{ev_id}/promote", {"status": "in_progress"})
        self.assertEqual(st, 200)
        prom = json.loads(raw)
        self.assertEqual(prom["entry"]["title"], "GTA VI")
        self.assertEqual(prom["entry"]["priority"], "high")
        self.assertEqual(prom["entry"]["cover_url"], "/api/covers/gta6_test.jpg")
        self.assertEqual(prom["event"]["linked_entry_id"], prom["entry"]["id"])

        # Export & import preserves calendar_events + priority + cover_url
        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        exported_ev = next((c for c in exp["calendar_events"] if c["title"] == "GTA VI"), None)
        self.assertIsNotNone(exported_ev)
        self.assertEqual(exported_ev["priority"], "high")
        self.assertEqual(exported_ev["cover_url"], "/api/covers/gta6_test.jpg")

        # Delete custom event
        st, _, _ = self.req("DELETE", f"/api/calendar/events/{ev_id}")
        self.assertEqual(st, 200)

    def test_08_release_date_fuzzy_parser_and_wikidata(self) -> None:
        from backend.services import search as search_svc

        # Exact Steam & ISO dates
        r1 = search_svc.parse_release_date_info("19 Nov, 2026", source="Steam")
        self.assertEqual(r1["release_date"], "2026-11-19")
        self.assertTrue(r1["release_date_exact"])

        r2 = search_svc.parse_release_date_info("2027-05-14T00:00:00Z", source="iTunes")
        self.assertEqual(r2["release_date"], "2027-05-14")
        self.assertTrue(r2["release_date_exact"])

        # Approximate month, quarter, season, year-only & TBA
        r3 = search_svc.parse_release_date_info("Nov 2026", source="Steam")
        self.assertEqual(r3["release_date"], "2026-11-01")
        self.assertFalse(r3["release_date_exact"])
        self.assertEqual(r3["release_date_label"], "Kasım 2026")

        r4 = search_svc.parse_release_date_info("Q4 2026", source="Steam")
        self.assertEqual(r4["release_date"], "2026-10-01")
        self.assertFalse(r4["release_date_exact"])
        self.assertIn("Q4", r4["release_date_label"])

        r5 = search_svc.parse_release_date_info(year=2026, season="FALL", source="AniList")
        self.assertEqual(r5["release_date"], "2026-10-01")
        self.assertEqual(r5["release_date_label"], "2026 Sonbahar")

        r6 = search_svc.parse_release_date_info("Coming soon", source="Steam")
        self.assertEqual(r6["release_date"], "")

        # Wikidata P577 precision 10 (month) & 11 (exact day)
        wd_claims = {
            "P577": [
                {
                    "rank": "preferred",
                    "mainsnak": {
                        "datavalue": {"value": {"time": "+2026-11-19T00:00:00Z", "precision": 11}}
                    },
                }
            ]
        }
        r7 = search_svc._parse_wikidata_p577(wd_claims)
        self.assertEqual(r7["release_date"], "2026-11-19")
        self.assertTrue(r7["release_date_exact"])
        self.assertEqual(r7["release_source"], "Wikidata")

    def test_09_synopsis_cleaner_persistence_and_api(self) -> None:
        from backend.services import search as search_svc

        cleaned = search_svc.clean_synopsis_text(
            "<p>A young detective solves <i>cosmic</i> mysteries.<br/>(Source: ANN) [Written by MAL Rewrite]</p>"
        )
        self.assertEqual(cleaned, "A young detective solves cosmic mysteries.")
        self.assertFalse(search_svc.looks_turkish(cleaned))
        self.assertTrue(search_svc.looks_turkish("Genç bir dedektif yıldızların gizemini çözmeye çalışır."))

        # Fast-path Turkish raw synopsis via endpoint (no external network required)
        st, _, raw = self.req("POST", "/api/synopsis/fetch", {
            "category": "anime",
            "title": "Star Detective Precure!",
            "raw_synopsis": "<p>Genç bir dedektif gizemli vakaları çözer.</p>",
        })
        self.assertEqual(st, 200)
        res = json.loads(raw)
        self.assertEqual(res["synopsis"], "Genç bir dedektif gizemli vakaları çözer.")
        self.assertEqual(res["language"], "tr")

        # Persistence + backup round-trip for entry synopsis
        st, _, raw = self.req("POST", "/api/entries", {
            "title": "Star Detective Precure!",
            "category": "anime",
            "status": "in_progress",
            "synopsis": "Genç bir dedektif gizemli vakaları çözer.",
        })
        self.assertEqual(st, 201)
        ent = json.loads(raw)["entry"]
        self.assertEqual(ent["synopsis"], "Genç bir dedektif gizemli vakaları çözer.")

        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        self.assertTrue(any(e.get("synopsis") == "Genç bir dedektif gizemli vakaları çözer." for e in exp["entries"]))

    def test_10_flexible_entry_release_date_and_backup(self) -> None:
        from backend import db as db_mod
        from backend.services import search as search_svc

        # Flexible parser: full ISO, Turkish DD.MM.YYYY, YYYY-MM, year-only YYYY
        self.assertEqual(db_mod.parse_flexible_release_date("2022-02-25", strict=True), "2022-02-25")
        self.assertEqual(db_mod.parse_flexible_release_date("25.02.2022", strict=True), "2022-02-25")
        self.assertEqual(db_mod.parse_flexible_release_date("2026-11", strict=True), "2026-11")
        self.assertEqual(db_mod.parse_flexible_release_date("1965", strict=True), "1965")
        with self.assertRaises(ValueError):
            db_mod.parse_flexible_release_date("gecersiz-tarih", strict=True)

        # format_flexible_from_info avoids fake -01-01 on year-only and month-only dates
        self.assertEqual(
            search_svc.format_flexible_from_info(search_svc.parse_release_date_info("1965")),
            "1965",
        )
        self.assertEqual(
            search_svc.format_flexible_from_info(search_svc.parse_release_date_info("Nov 2026")),
            "2026-11",
        )
        self.assertEqual(
            search_svc.format_flexible_from_info(search_svc.parse_release_date_info("25 Feb, 2022")),
            "2022-02-25",
        )

        # Entry CRUD + backup round-trip for year-only and exact release_date
        st, _, raw = self.req("POST", "/api/entries", {
            "title": "Dune",
            "category": "book",
            "status": "completed",
            "release_date": "1965",
        })
        self.assertEqual(st, 201)
        self.assertEqual(json.loads(raw)["entry"]["release_date"], "1965")

        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        self.assertTrue(any(e.get("title") == "Dune" and e.get("release_date") == "1965" for e in exp["entries"]))


if __name__ == "__main__":
    unittest.main()
