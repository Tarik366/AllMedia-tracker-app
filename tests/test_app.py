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
from backend.router import AppHTTPServer, AppHandler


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
        cls._orig_paths = (
            config.DATA_DIR,
            config.COVERS_DIR,
            config.GIFS_DIR,
            config.PLUGINS_USER_DIR,
            config.DB_PATH,
        )
        cls._tmp = Path(tempfile.mkdtemp(prefix="medya_test_"))
        config.DATA_DIR = cls._tmp / "data"
        config.COVERS_DIR = config.DATA_DIR / "covers"
        config.GIFS_DIR = config.DATA_DIR / "gifs"
        config.PLUGINS_USER_DIR = config.DATA_DIR / "plugins"
        config.DB_PATH = config.DATA_DIR / "media_tracker.db"
        db.init_db()

        cls.httpd = AppHTTPServer(("127.0.0.1", 0), AppHandler)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls._srv_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._srv_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        from backend.services import plugins
        plugins.unload_all_plugins()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        (
            config.DATA_DIR,
            config.COVERS_DIR,
            config.GIFS_DIR,
            config.PLUGINS_USER_DIR,
            config.DB_PATH,
        ) = cls._orig_paths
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
            "/js/youtube.js", "/js/gifs.js", "/js/search_engines.js", "/js/settings.js", "/js/plugins.js",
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

        # Identical re-sync skips unchanged row (does NOT duplicate or bump updated_at)
        st, _, raw2 = self.req("POST", "/api/sync/mal/xml", {
            "content_base64": base64.b64encode(xml_gz).decode("ascii"),
            "mode": "smart",
        })
        res2 = json.loads(raw2)
        self.assertEqual(res2["added"], 0)
        self.assertEqual(res2["updated"], 0)
        self.assertEqual(res2["skipped"], 1)

        # Changed XML updates cleanly without duplicating
        xml_gz_changed = gzip.compress(b"""<?xml version="1.0" encoding="UTF-8"?>
        <myanimelist><anime>
          <series_animedb_id>52991</series_animedb_id>
          <series_title>Sousou no Frieren</series_title>
          <series_episodes>28</series_episodes>
          <my_watched_episodes>18</my_watched_episodes>
          <my_start_date>2026-01-10</my_start_date>
          <my_finish_date>0000-00-00</my_finish_date>
          <my_score>9</my_score>
          <my_status>Watching</my_status>
          <my_comments>Harika</my_comments>
        </anime></myanimelist>""")
        st, _, raw3 = self.req("POST", "/api/sync/mal/xml", {
            "content_base64": base64.b64encode(xml_gz_changed).decode("ascii"),
            "mode": "smart",
        })
        res3 = json.loads(raw3)
        self.assertEqual(res3["added"], 0)
        self.assertEqual(res3["updated"], 1)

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

    def test_11_steam_hashed_assets_sgdb_redaction_and_cover_audit(self) -> None:
        from backend.services import search as search_svc

        # Verify Steam hashed library_capsule_2x & library_capsule URL resolution
        urls = search_svc.build_steam_asset_urls(
            2288340,
            {
                "asset_url_format": "steam/apps/2288340/${FILENAME}",
                "library_capsule": "a1fb5685d2c140309d5549af1ddc725a7114d889/library_capsule.jpg",
                "library_capsule_2x": "a1fb5685d2c140309d5549af1ddc725a7114d889/library_capsule_2x.jpg",
                "header": "13dea8084135fd130605b78189c82e39bf944c35/header.jpg",
            },
        )
        self.assertEqual(
            urls["vertical"][0],
            "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/2288340/a1fb5685d2c140309d5549af1ddc725a7114d889/library_capsule_2x.jpg",
        )
        self.assertEqual(
            urls["vertical"][1],
            "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/2288340/a1fb5685d2c140309d5549af1ddc725a7114d889/library_capsule.jpg",
        )
        self.assertIn("header.jpg", urls["horizontal"][0])

        # SteamGridDB key saved locally, redacted on JSON backup export
        st, _, raw = self.req("PUT", "/api/settings/covers", {"settings": {"steamgriddb_api_key": "sgdb_secret_123"}})
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["has_steamgriddb_key"])

        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        self.assertEqual(exp["settings"]["cover_settings"]["steamgriddb_api_key"], "")

        # Local cover audit detects vertical, horizontal, and missing covers accurately
        v_path = config.COVERS_DIR / "audit_vert.png"
        h_path = config.COVERS_DIR / "audit_horiz.jpg"
        v_path.write_bytes(make_png(600, 900))
        h_path.write_bytes(make_jpeg(460, 215))

        self.req("POST", "/api/entries", {"title": "Audit Vert", "category": "game", "cover_url": "/api/covers/audit_vert.png"})
        self.req("POST", "/api/entries", {"title": "Audit Horiz", "category": "game", "cover_url": "/api/covers/audit_horiz.jpg"})
        self.req("POST", "/api/entries", {"title": "Audit Missing", "category": "game", "cover_url": ""})

        st, _, aud_raw = self.req("GET", "/api/covers/audit")
        self.assertEqual(st, 200)
        aud = json.loads(aud_raw)
        self.assertGreaterEqual(aud["vertical"], 1)
        self.assertGreaterEqual(aud["horizontal"], 1)
        self.assertGreaterEqual(aud["missing"], 1)
        self.assertTrue(any(u["title"] == "Audit Horiz" and u["reason"] == "horizontal" for u in aud["upgradeable"]))

    def test_12_mal_api_v2_oauth_pkce_push_and_redaction(self) -> None:
        from backend.services import mal_sync

        # Save Client ID & Secret via API
        st, _, raw = self.req("PUT", "/api/settings/mal-api", {
            "settings": {
                "client_id": "my_test_mal_client_id_7890",
                "client_secret": "my_secret_mal_999",
                "auto_sync_on_start": True,
                "include_synopsis": True,
            }
        })
        self.assertEqual(st, 200)
        api_ui = json.loads(raw)["api"]
        self.assertTrue(api_ui["has_client_id"])
        self.assertEqual(api_ui["client_id_preview"], "••••7890")
        self.assertNotIn("my_test_mal_client_id_7890", raw.decode("utf-8"))
        self.assertNotIn("my_secret_mal_999", raw.decode("utf-8"))

        # Export redacts all MAL credentials & tokens
        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        mal_exp = exp["settings"]["mal_api_settings"]
        self.assertEqual(mal_exp["client_id"], "")
        self.assertEqual(mal_exp["client_secret"], "")
        self.assertEqual(mal_exp["access_token"], "")
        self.assertEqual(mal_exp["refresh_token"], "")

        # OAuth2 PKCE start builds valid plain challenge URL
        st, _, raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
        self.assertEqual(st, 200)
        oauth_data = json.loads(raw)
        self.assertIn("https://myanimelist.net/v1/oauth2/authorize?", oauth_data["auth_url"])
        self.assertIn("code_challenge_method=plain", oauth_data["auth_url"])
        self.assertIn("my_test_mal_client_id_7890", oauth_data["auth_url"])

        # Rich MAL API v2 node parser (anime & manga)
        anime_parsed = mal_sync.parse_mal_api_v2_node(
            {
                "node": {
                    "id": 52991,
                    "title": "Sousou no Frieren",
                    "main_picture": {"large": "https://cdn.myanimelist.net/images/anime/1015/138006l.jpg"},
                    "num_episodes": 28,
                    "start_date": "2023-09-29",
                    "studios": [{"name": "Madhouse"}],
                    "synopsis": "After a ten-year quest...",
                },
                "list_status": {
                    "status": "watching",
                    "score": 10,
                    "num_episodes_watched": 20,
                    "start_date": "2026-01-05",
                    "comments": "Masterpiece",
                },
            },
            "anime",
            include_synopsis=True,
        )
        self.assertEqual(anime_parsed["external_id"], "mal:anime:52991")
        self.assertEqual(anime_parsed["release_date"], "2023-09-29")
        self.assertEqual(anime_parsed["platform_meta"], "Madhouse")
        self.assertEqual(anime_parsed["synopsis"], "After a ten-year quest...")
        self.assertEqual(anime_parsed["status"], "in_progress")

        # Reverse 2-way push payload builder
        push_anime = mal_sync.build_mal_push_form(anime_parsed, "anime")
        self.assertEqual(push_anime["status"], "watching")
        self.assertEqual(push_anime["score"], 10)
        self.assertEqual(push_anime["num_watched_episodes"], 20)

        push_manga = mal_sync.build_mal_push_form({"status": "planned", "rating": 8.5, "progress_current": 12}, "manga")
        self.assertEqual(push_manga["status"], "plan_to_read")
        self.assertEqual(push_manga["score"], 8)
        self.assertEqual(push_manga["num_chapters_read"], 12)

    def test_13_launcher_mode_app_routing(self) -> None:
        from unittest.mock import patch
        from backend import browsers, launcher

        cmd = launcher.build_chromium_app_command("msedge.exe", "http://127.0.0.1:47821/")
        self.assertEqual(cmd[0], "msedge.exe")
        self.assertIn("--app=http://127.0.0.1:47821/", cmd)
        # CRITICAL: --new-window MUST NOT be passed alongside --app=, otherwise Edge/Chrome opens a regular tabbed window!
        self.assertNotIn("--new-window", cmd)

        # Opera / Opera GX ignore --app= and open a regular browser tab, so they must NOT be marked supports_app_mode
        for b in browsers.BROWSER_CATALOG:
            if b["id"] in ("opera", "opera_gx"):
                self.assertFalse(b["supports_app_mode"])

        # 1. open_desktop_app_window (mode == "app", engine == "auto") prioritizes native pywebview desktop window FIRST,
        #    even when user's preferred browser is Zen Browser!
        with patch.object(launcher, "launch_pywebview_window", return_value=True) as mock_wv, \
             patch.object(launcher.subprocess, "Popen") as mock_popen, \
             patch.object(launcher.webbrowser, "open") as mock_wb:
            used_kind, proc = launcher.open_desktop_app_window("http://127.0.0.1:47821/", engine="auto", pref_browser="zen")
            self.assertEqual(used_kind, "webview")
            self.assertIsNone(proc)
            mock_wv.assert_called_once_with("http://127.0.0.1:47821/")
            mock_popen.assert_not_called()
            mock_wb.assert_not_called()

        # 2. If pywebview is unavailable, open_desktop_app_window falls back to frameless Chromium --app= (NOT Zen browser tab!)
        with patch.object(launcher, "launch_pywebview_window", return_value=False), \
             patch.object(launcher, "find_chromium_app_browser", return_value="msedge.exe"), \
             patch.object(launcher.subprocess, "Popen", return_value="FAKE_APP_PROC") as mock_popen, \
             patch.object(launcher.webbrowser, "open") as mock_wb:
            used_kind, proc = launcher.open_desktop_app_window("http://127.0.0.1:47821/", engine="auto", pref_browser="zen")
            self.assertEqual(used_kind, "chromium")
            self.assertEqual(proc, "FAKE_APP_PROC")
            called_args = mock_popen.call_args[0][0]
            self.assertIn("--app=http://127.0.0.1:47821/", called_args)
            self.assertNotIn("--new-window", called_args)
            mock_wb.assert_not_called()

        # 3. Direct launch_window(mode="app") launches Chromium --app subprocess without opening regular browser
        with patch.object(launcher, "find_chromium_app_browser", return_value="msedge.exe"), \
             patch.object(launcher.subprocess, "Popen", return_value="FAKE_PROC") as mock_popen, \
             patch.object(launcher.webbrowser, "open") as mock_wb:
            proc = launcher.launch_window("http://127.0.0.1:47821/", mode="app")
            self.assertEqual(proc, "FAKE_PROC")
            mock_popen.assert_called_once()
            mock_wb.assert_not_called()

        # 4. mode == "browser" opens regular browser and must NOT spawn Chromium --app
        with patch.object(launcher.subprocess, "Popen") as mock_popen, \
             patch.object(launcher.webbrowser, "open") as mock_wb:
            proc = launcher.launch_window("http://127.0.0.1:47821/", mode="browser")
            self.assertIsNone(proc)
            mock_wb.assert_called_once_with("http://127.0.0.1:47821/")
            mock_popen.assert_not_called()

    def test_14_mal_api_v2_strict_end_to_end_oauth_pull_and_patch_push(self) -> None:
        from unittest.mock import patch
        from backend.services import mal_sync

        pushed_calls: list[dict] = []
        valid_cid = "STRICT_MAL_CID_123456"
        valid_token = "ACCESS_TOK_XYZ_999"

        class StrictMockMalHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send_json(self, code: int, obj: dict):
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                cid = self.headers.get("X-MAL-CLIENT-ID", "")
                auth = self.headers.get("Authorization", "")
                fields = (qs.get("fields", [""])[0] or "")

                # Enforce real MAL API v2 rule: brace syntax on list_status{...} is INVALID (HTTP 400)!
                if "list_status{" in fields:
                    return self._send_json(400, {"error": "bad_request", "message": "invalid field: list_status{...}"})

                if parsed.path == "/v2/anime/1":
                    if cid != valid_cid:
                        return self._send_json(401, {"error": "invalid_client"})
                    return self._send_json(200, {"id": 1, "title": "Cowboy Bebop"})

                if parsed.path == "/v2/users/@me":
                    if auth != f"Bearer {valid_token}":
                        return self._send_json(401, {"error": "invalid_token"})
                    return self._send_json(200, {"id": 77, "name": "Tarik366"})

                if parsed.path in ("/v2/users/Tarik366/animelist", "/v2/users/@me/animelist"):
                    if parsed.path.startswith("/v2/users/@me") and auth != f"Bearer {valid_token}":
                        return self._send_json(401, {"error": "invalid_token"})
                    if parsed.path.startswith("/v2/users/Tarik366") and cid != valid_cid:
                        return self._send_json(401, {"error": "invalid_client"})
                    return self._send_json(200, {
                        "data": [{
                            "node": {
                                "id": 52991,
                                "title": "Sousou no Frieren",
                                "main_picture": {"large": "https://cdn.myanimelist.net/images/anime/1015/138006l.jpg"},
                                "num_episodes": 28,
                                "start_date": "2023-09-29",
                                "studios": [{"name": "Madhouse"}],
                                "synopsis": "An elf mage journeys after the hero's quest.",
                            },
                            "list_status": {
                                "status": "watching",
                                "score": 9,
                                "num_episodes_watched": 18,
                                "start_date": "2026-01-10",
                                "comments": "Great anime",
                            },
                        }],
                        "paging": {},
                    })

                if parsed.path in ("/v2/users/Tarik366/mangalist", "/v2/users/@me/mangalist"):
                    if parsed.path.startswith("/v2/users/@me") and auth != f"Bearer {valid_token}":
                        return self._send_json(401, {"error": "invalid_token"})
                    if parsed.path.startswith("/v2/users/Tarik366") and cid != valid_cid:
                        return self._send_json(401, {"error": "invalid_client"})
                    return self._send_json(200, {
                        "data": [{
                            "node": {
                                "id": 2,
                                "title": "Berserk",
                                "main_picture": {"large": "https://cdn.myanimelist.net/images/manga/1/157897l.jpg"},
                                "num_chapters": 376,
                                "start_date": "1989-08-25",
                                "authors": [{"node": {"first_name": "Kentaro", "last_name": "Miura"}}],
                            },
                            "list_status": {
                                "status": "reading",
                                "score": 10,
                                "num_chapters_read": 210,
                            },
                        }],
                        "paging": {},
                    })
                return self._send_json(404, {"error": "not_found"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
                if self.path == "/v1/oauth2/token":
                    if body.get("client_id", [""])[0] != valid_cid or not body.get("code_verifier", [""])[0]:
                        return self._send_json(400, {"error": "invalid_request"})
                    return self._send_json(200, {
                        "token_type": "Bearer",
                        "expires_in": 3600,
                        "access_token": valid_token,
                        "refresh_token": "REF_TOK_123",
                    })
                return self._send_json(404, {"error": "not_found"})

            def do_PATCH(self):
                auth = self.headers.get("Authorization", "")
                if auth != f"Bearer {valid_token}":
                    return self._send_json(401, {"error": "invalid_token"})
                length = int(self.headers.get("Content-Length", "0"))
                body = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
                pushed_calls.append({"path": self.path, "body": {k: v[0] for k, v in body.items()}})
                return self._send_json(200, {"status": body.get("status", [""])[0], "score": int(body.get("score", ["0"])[0])})

        msrv = ThreadingHTTPServer(("127.0.0.1", 0), StrictMockMalHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            with patch.object(mal_sync, "MAL_API_BASE", f"http://127.0.0.1:{mp}/v2"), \
                 patch.object(mal_sync, "MAL_TOKEN_URL", f"http://127.0.0.1:{mp}/v1/oauth2/token"):
                # 1. Save Client ID & test connection
                st, _, _ = self.req("PUT", "/api/settings/mal-api", {"settings": {"client_id": valid_cid}})
                self.assertEqual(st, 200)
                st, _, raw = self.req("POST", "/api/sync/mal/test", {})
                self.assertEqual(st, 200)
                self.assertTrue(json.loads(raw)["client_id_ok"])

                # 2. Client ID pull (Anime + Manga) -> verifies strict fields=list_status works!
                st, _, raw = self.req("POST", "/api/sync/mal/username", {
                    "username": "Tarik366",
                    "include_anime": True,
                    "include_manga": True,
                    "mode": "smart",
                })
                self.assertEqual(st, 200)
                pull_res = json.loads(raw)
                self.assertEqual(pull_res["method"], "api_v2_client_id")
                self.assertEqual(pull_res["total"], 2)

                # 3. Full OAuth2 PKCE start -> callback -> token exchange -> @me connected!
                st, _, raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                self.assertEqual(st, 200)
                state_tok = json.loads(raw)["state"]

                st, _, cb_html = self.req("GET", f"/api/sync/mal/oauth/callback?code=AUTH_CODE_OK&state={state_tok}")
                self.assertEqual(st, 200)
                self.assertIn("Tarik366", cb_html.decode("utf-8"))

                # 4. OAuth2 @me pull + 2-way PATCH push back to MAL
                st, _, raw = self.req("POST", "/api/sync/mal/username", {"username": "", "include_anime": True, "include_manga": False})
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["method"], "api_v2_oauth")

                st, _, raw = self.req("POST", "/api/sync/mal/push", {"limit": 10})
                self.assertEqual(st, 200)
                self.assertGreaterEqual(json.loads(raw)["pushed"], 2)
                self.assertTrue(any(c["path"] == "/v2/anime/52991/my_list_status" and c["body"]["status"] == "watching" for c in pushed_calls))
                self.assertTrue(any(c["path"] == "/v2/manga/2/my_list_status" and c["body"]["status"] == "reading" for c in pushed_calls))

                # 5. Clear credentials resets cleanly
                st, _, raw = self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})
                self.assertEqual(st, 200)
                self.assertFalse(json.loads(raw)["api"]["has_client_id"])
                self.assertFalse(json.loads(raw)["api"]["oauth_connected"])
        finally:
            msrv.shutdown()
            msrv.server_close()

    def test_15_vertical_cover_upgrade_and_mal_fill_covers_end_to_end(self) -> None:
        from unittest.mock import patch
        from backend.services import mal_sync, search as search_svc

        vert_png = make_png(600, 900)
        horiz_jpg = make_jpeg(460, 215)

        class MockImgHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/vert.png":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(vert_png)))
                    self.end_headers()
                    self.wfile.write(vert_png)
                elif self.path == "/horiz.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(horiz_jpg)))
                    self.end_headers()
                    self.wfile.write(horiz_jpg)
                elif self.path == "/jikan/anime/999":
                    body = json.dumps({
                        "data": {"images": {"jpg": {"large_image_url": f"http://127.0.0.1:{self.server.server_address[1]}/vert.png"}}}
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

        msrv = ThreadingHTTPServer(("127.0.0.1", 0), MockImgHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            # Create an entry with a horizontal local cover
            h_file = config.COVERS_DIR / "upg_horiz_test.jpg"
            h_file.write_bytes(horiz_jpg)
            st, _, raw = self.req("POST", "/api/entries", {
                "title": "Upgrade Target Game",
                "category": "game",
                "cover_url": "/api/covers/upg_horiz_test.jpg",
            })
            self.assertEqual(st, 201)
            upg_id = json.loads(raw)["entry"]["id"]

            # Mock alternative covers returning vertical PNG -> verify real upgrade succeeds!
            fake_alts = [{"url": f"http://127.0.0.1:{mp}/vert.png", "source": "Steam 2x", "orientation": "vertical", "label": "Steam"}]
            with patch.object(search_svc, "fetch_alternative_covers", return_value=fake_alts):
                st, _, raw = self.req("POST", "/api/covers/upgrade-vertical", {"limit": 10})
                self.assertEqual(st, 200)
                res = json.loads(raw)
                self.assertGreaterEqual(res["upgraded"], 1)
                self.assertTrue(any(it["id"] == upg_id and it["height"] == 900 for it in res["items"]))

            # Verify upgraded entry now has a local vertical cover
            st, _, raw = self.req("GET", f"/api/entries/{upg_id}")
            self.assertEqual(st, 200)
            new_cover = json.loads(raw)["entry"]["cover_url"]
            self.assertTrue(new_cover.startswith("/api/covers/"))
            self.assertNotEqual(new_cover, "/api/covers/upg_horiz_test.jpg")

            # Test fill_mal_covers caches vertically via cache_remote_cover_detailed
            st, _, raw = self.req("POST", "/api/entries", {
                "title": "MAL Missing Cover Test",
                "category": "anime",
                "cover_url": "",
                "external_id": "mal:anime:999",
            })
            self.assertEqual(st, 201)
            mal_eid = json.loads(raw)["entry"]["id"]

            real_fetch = media_utils.fetch_url_bytes
            def _redirect_jikan(url: str, timeout: float = 8.0):
                if "api.jikan.moe/v4/anime/999" in url:
                    return real_fetch(f"http://127.0.0.1:{mp}/jikan/anime/999", timeout=timeout)
                return real_fetch(url, timeout=timeout)

            with patch.object(media_utils, "fetch_url_bytes", side_effect=_redirect_jikan):
                st, _, raw = self.req("POST", "/api/sync/mal/fill-covers", {"limit": 5})
                self.assertEqual(st, 200)
                self.assertGreaterEqual(json.loads(raw)["filled"], 1)

            st, _, raw = self.req("GET", f"/api/entries/{mal_eid}")
            self.assertTrue(json.loads(raw)["entry"]["cover_url"].startswith("/api/covers/"))
        finally:
            msrv.shutdown()
            msrv.server_close()

    def test_16_legacy_v1_database_migration_and_backup_key_preservation(self) -> None:
        import sqlite3

        # 1. Build a minimal v1 database missing all newer columns and verify safe migration
        leg_dir = Path(tempfile.mkdtemp(prefix="medya_legacy_"))
        leg_db = leg_dir / "legacy.db"
        conn = sqlite3.connect(str(leg_db))
        conn.executescript("""
            CREATE TABLE entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'in_progress',
                start_date TEXT DEFAULT '',
                end_date TEXT DEFAULT '',
                progress_current REAL DEFAULT 0,
                progress_total REAL DEFAULT 0,
                progress_unit TEXT DEFAULT '',
                rating REAL DEFAULT 0,
                platform_meta TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                cover_url TEXT DEFAULT '',
                favorite INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO entries (title, category, status, rating, created_at, updated_at)
            VALUES ('Legacy Elden Ring', 'game', 'completed', 9.5, '2025-01-01 00:00:00', '2025-01-01 00:00:00');
            CREATE TABLE episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id INTEGER NOT NULL,
                season INTEGER NOT NULL DEFAULT 1,
                episode_number INTEGER NOT NULL,
                title TEXT DEFAULT '',
                rating REAL DEFAULT 0,
                watched INTEGER DEFAULT 0,
                note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE calendar_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'game',
                event_date TEXT NOT NULL,
                event_type TEXT NOT NULL DEFAULT 'release',
                notes TEXT DEFAULT '',
                linked_entry_id INTEGER DEFAULT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        conn.commit()
        conn.close()

        saved_db_path = config.DB_PATH
        try:
            config.DB_PATH = leg_db
            db.init_db()
            c2 = db.get_db()
            try:
                cols_e = {r[1] for r in c2.execute("PRAGMA table_info(entries)").fetchall()}
                for col in ("external_id", "source_url", "tags", "priority", "synopsis", "release_date"):
                    self.assertIn(col, cols_e, f"Migration missing entries.{col}")
                cols_cal = {r[1] for r in c2.execute("PRAGMA table_info(calendar_events)").fetchall()}
                for col in ("priority", "cover_url"):
                    self.assertIn(col, cols_cal, f"Migration missing calendar_events.{col}")
                cols_ep = {r[1] for r in c2.execute("PRAGMA table_info(episodes)").fetchall()}
                for col in ("air_date", "runtime", "is_filler", "is_recap"):
                    self.assertIn(col, cols_ep, f"Migration missing episodes.{col}")
                # Legacy user row preserved intact!
                row = c2.execute("SELECT * FROM entries WHERE title = 'Legacy Elden Ring'").fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(db.row_to_dict(row)["priority"], "medium")
            finally:
                c2.close()
        finally:
            config.DB_PATH = saved_db_path
            shutil.rmtree(leg_dir, ignore_errors=True)

        # 2. Exporting (redacts keys) and re-importing (merge) must NOT wipe locally saved TMDB/SteamGridDB keys!
        self.req("PUT", "/api/settings/episodes", {"settings": {"tmdb_api_key": "keep_my_tmdb", "tmdb_language": "tr-TR"}})
        self.req("PUT", "/api/settings/covers", {"settings": {"steamgriddb_api_key": "keep_my_sgdb"}})
        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        self.assertEqual(exp["settings"]["episode_settings"]["tmdb_api_key"], "")
        self.assertEqual(exp["settings"]["cover_settings"]["steamgriddb_api_key"], "")

        st, _, _ = self.req("POST", "/api/import", {"mode": "merge", "data": exp})
        self.assertEqual(st, 200)
        _, _, ep_raw = self.req("GET", "/api/settings/episodes")
        _, _, cv_raw = self.req("GET", "/api/settings/covers")
        self.assertEqual(json.loads(ep_raw)["settings"]["tmdb_api_key"], "keep_my_tmdb")
        self.assertEqual(json.loads(cv_raw)["settings"]["steamgriddb_api_key"], "keep_my_sgdb")

    def test_17_html_js_dom_contract_es_imports_and_bat_crlf(self) -> None:
        import re

        # 1. Verify every #id queried in static/js/*.js exists in index.html (or is dynamically generated)
        index_html = (config.STATIC_DIR / "index.html").read_text(encoding="utf-8")
        index_ids = set(re.findall(r'\bid="([^"]+)"', index_html))
        js_files = sorted((config.STATIC_DIR / "js").glob("*.js"))
        dyn_ids: set[str] = set()
        for jf in js_files:
            dyn_ids.update(re.findall(r'\bid="([^"${}]+)"', jf.read_text(encoding="utf-8")))
        for jf in js_files:
            txt = jf.read_text(encoding="utf-8")
            for m in re.finditer(r'\$\$\(\s*["\']#([A-Za-z0-9_-]+)|\$\(\s*["\']#([A-Za-z0-9_-]+)', txt):
                ident = m.group(1) or m.group(2)
                self.assertTrue(ident in index_ids or ident in dyn_ids, f"{jf.name} references missing DOM id #{ident}")

        # 2. Verify widget.html vs widget.js DOM IDs
        widget_html = (config.STATIC_DIR / "widget.html").read_text(encoding="utf-8")
        widget_ids = set(re.findall(r'\bid="([^"]+)"', widget_html))
        w_txt = (config.STATIC_DIR / "widget.js").read_text(encoding="utf-8")
        w_dyn = set(re.findall(r'\bid="([^"${}]+)"', w_txt))
        for m in re.finditer(r'\$\$\(\s*["\']#([A-Za-z0-9_-]+)|\$\(\s*["\']#([A-Za-z0-9_-]+)', w_txt):
            ident = m.group(1) or m.group(2)
            self.assertTrue(ident in widget_ids or ident in w_dyn, f"widget.js references missing DOM id #{ident}")

        # 3. Verify all ES module imports match actual exports
        exports_map: dict[str, set[str]] = {}
        for jf in js_files:
            txt = jf.read_text(encoding="utf-8")
            exps = set(re.findall(r'export\s+(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z0-9_$]+)', txt))
            for m in re.finditer(r'export\s*\{([^}]+)\}', txt, flags=re.S):
                for tok in m.group(1).split(","):
                    tok = tok.strip()
                    if tok:
                        exps.add(tok.split(" as ")[-1].strip())
            exports_map[jf.name] = exps
        for jf in js_files:
            txt = jf.read_text(encoding="utf-8")
            for m in re.finditer(r'import\s*\{([^}]+)\}\s*from\s*["\']\./([^"\']+)["\']', txt, flags=re.S):
                target = m.group(2)
                for tok in m.group(1).split(","):
                    tok = tok.strip()
                    if tok:
                        sym = tok.split(" as ")[0].strip()
                        self.assertIn(sym, exports_map.get(target, set()), f"{jf.name} imports missing '{sym}' from {target}")

        # 4. Verify all Windows .bat launchers use proper CRLF line endings
        for bat in config.BASE_DIR.glob("*.bat"):
            raw = bat.read_bytes()
            self.assertIn(b"\r\n", raw, f"{bat.name} must use Windows CRLF line endings")

    def test_18_universal_browser_support_and_manual_oauth(self) -> None:
        from unittest.mock import MagicMock, patch
        from backend import browsers, launcher
        from backend.services import mal_sync

        # 1. Verify full browser catalog covers Zen + Gecko + Chromium families
        cat_ids = {b["id"] for b in browsers.BROWSER_CATALOG}
        for required_id in ("zen", "firefox", "librewolf", "floorp", "waterfox", "edge", "chrome", "brave", "vivaldi", "opera", "opera_gx", "arc", "chromium"):
            self.assertIn(required_id, cat_ids, f"Missing browser in catalog: {required_id}")

        # 2. Command builders for Zen/Firefox (Gecko) and clean isolated Chromium OAuth
        zen_cmd = browsers.build_gecko_window_command(r"C:\Fake\Zen Browser\zen.exe", "http://127.0.0.1:47821/")
        self.assertEqual(zen_cmd, [r"C:\Fake\Zen Browser\zen.exe", "--new-window", "http://127.0.0.1:47821/"])
        zen_priv = browsers.build_gecko_window_command(r"C:\Fake\Zen Browser\zen.exe", "https://myanimelist.net/v1/oauth2/authorize", private=True)
        self.assertEqual(zen_priv[1], "--private-window")

        clean_cmd = browsers.build_clean_oauth_chromium_command(r"C:\Fake\msedge.exe", "https://myanimelist.net/v1/oauth2/authorize")
        self.assertTrue(any(arg.startswith("--app=https://myanimelist.net") for arg in clean_cmd))
        self.assertTrue(any("oauth_profile" in arg for arg in clean_cmd))

        # 3. Simulated Zen Browser detection via StartMenuInternet + launching in app/oauth/external modes
        fake_zen_dir = Path(tempfile.mkdtemp(prefix="medya_zen_"))
        fake_zen_exe = fake_zen_dir / "zen.exe"
        fake_zen_exe.write_bytes(b"MZ")
        try:
            with patch.object(browsers, "_query_windows_startmenu_browsers", return_value=[("Zen Browser", str(fake_zen_exe))]):
                detected = browsers.detect_installed_browsers()
                zen_entry = next((b for b in detected if b["id"] == "zen"), None)
                self.assertIsNotNone(zen_entry)
                self.assertEqual(zen_entry["family"], "gecko")
                self.assertFalse(zen_entry["supports_app_mode"])

                # Launching Zen in app mode uses --new-window (not --app=)
                fake_proc = MagicMock()
                with patch.object(launcher.subprocess, "Popen", return_value=fake_proc) as popen_mock:
                    proc = launcher.launch_window("http://127.0.0.1:47821/", mode="app", engine="auto", browser_id="zen")
                    self.assertIs(proc, fake_proc)
                    called_cmd = popen_mock.call_args[0][0]
                    self.assertEqual(called_cmd[0], str(fake_zen_exe))
                    self.assertEqual(called_cmd[1], "--new-window")

                # Opening OAuth in Zen uses --private-window for clean cookies; normal external link uses direct URL
                with patch.object(browsers.subprocess, "Popen", return_value=fake_proc) as b_popen:
                    info_oauth = browsers.open_url_in_browser("https://myanimelist.net/v1/oauth2/authorize", browser_id="zen", oauth_clean=True)
                    self.assertTrue(info_oauth["opened"])
                    self.assertEqual(info_oauth["used"], "zen")
                    self.assertEqual(b_popen.call_args[0][0][1], "--private-window")

                    info_ext = browsers.open_url_in_browser("https://anilist.co/", browser_id="zen", oauth_clean=False)
                    self.assertTrue(info_ext["opened"])
                    self.assertEqual(b_popen.call_args[0][0], [str(fake_zen_exe), "https://anilist.co/"])
        finally:
            shutil.rmtree(fake_zen_dir, ignore_errors=True)

        # 4. REST API GET/PUT /api/settings/browsers + backup round-trip + /api/open-external honors setting
        st, _, raw = self.req("GET", "/api/settings/browsers")
        self.assertEqual(st, 200)
        bdata = json.loads(raw)
        self.assertIn("installed_browsers", bdata)
        self.assertIn("has_pywebview", bdata)
        self.assertEqual(bdata["settings"]["app_window_engine"], "auto")

        st, _, raw = self.req("PUT", "/api/settings/browsers", {
            "settings": {
                "app_window_engine": "webview",
                "app_browser": "zen",
                "external_browser": "zen",
                "oauth_browser": "chromium_clean",
            }
        })
        self.assertEqual(st, 200)
        saved = json.loads(raw)["settings"]
        self.assertEqual(saved["app_window_engine"], "webview")
        self.assertEqual(saved["external_browser"], "zen")
        self.assertEqual(saved["oauth_browser"], "chromium_clean")

        with patch.object(browsers, "open_url_in_browser", return_value={"opened": True, "used": "zen", "label": "Zen Browser"}) as ext_mock:
            st, _, raw = self.req("POST", "/api/open-external", {"url": "https://myanimelist.net/"})
            self.assertEqual(st, 200)
            ext_mock.assert_called_once_with("https://myanimelist.net/", browser_id="zen", oauth_clean=False)
            self.assertEqual(json.loads(raw)["opened_with"]["used"], "zen")

        # Export & import preserves browser_settings
        _, _, exp_raw = self.req("GET", "/api/export")
        exp = json.loads(exp_raw)
        self.assertEqual(exp["settings"]["browser_settings"]["app_window_engine"], "webview")
        self.req("PUT", "/api/settings/browsers", {"settings": {"app_window_engine": "auto", "external_browser": "system"}})
        st, _, _ = self.req("POST", "/api/import", {"mode": "merge", "data": exp})
        self.assertEqual(st, 200)
        _, _, b_after = self.req("GET", "/api/settings/browsers")
        self.assertEqual(json.loads(b_after)["settings"]["app_window_engine"], "webview")

        # 5. Manual OAuth2 completion via both full callback URL and bare code
        class MiniMalHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/v2/users/@me":
                    body = json.dumps({"id": 7, "name": "ZenUser366"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                body = json.dumps({
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "access_token": "ZEN_ACCESS_TOK",
                    "refresh_token": "ZEN_REF_TOK",
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        msrv = ThreadingHTTPServer(("127.0.0.1", 0), MiniMalHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            with patch.object(mal_sync, "MAL_API_BASE", f"http://127.0.0.1:{mp}/v2"), \
                 patch.object(mal_sync, "MAL_TOKEN_URL", f"http://127.0.0.1:{mp}/v1/oauth2/token"):
                self.req("PUT", "/api/settings/mal-api", {"settings": {"client_id": "zen_cid_999"}})

                # 5a. Full pasted callback URL
                st, _, raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                self.assertEqual(st, 200)
                s1 = json.loads(raw)["state"]
                st, _, raw = self.req("POST", "/api/sync/mal/oauth/complete-manual", {
                    "callback_url": f"http://127.0.0.1:47821/api/sync/mal/oauth/callback?code=MANUAL_CODE_URL_123456&state={s1}"
                })
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["username"], "ZenUser366")

                # 5b. Bare code pasted without state (auto-pairs with latest pending OAuth session!)
                st, _, raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                self.assertEqual(st, 200)
                st, _, raw = self.req("POST", "/api/sync/mal/oauth/complete-manual", {
                    "callback_url": "BARE_MANUAL_CODE_9876543210"
                })
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["username"], "ZenUser366")

                self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})
        finally:
            mal_sync.stop_ephemeral_oauth_listener()
            msrv.shutdown()
            msrv.server_close()

    def test_19_mal_oauth_phase1_phase2_normal_browser_and_diagnostics(self) -> None:
        from unittest.mock import patch
        from backend import browsers
        from backend.services import mal_sync

        # 1. Default OAuth browser is "system" (normal persistent profile), and legacy "auto" migrates to "system"
        self.assertEqual(config.DEFAULT_BROWSER_SETTINGS["oauth_browser"], "system")
        st, _, raw = self.req("PUT", "/api/settings/browsers", {"settings": {"oauth_browser": "auto"}})
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["settings"]["oauth_browser"], "system")

        # 2. Step 1 (open-login) ALWAYS opens normal persistent profile (oauth_clean=False) even if isolated mode was picked
        self.req("PUT", "/api/settings/browsers", {"settings": {"oauth_browser": "chromium_clean"}})
        with patch.object(browsers, "open_url_in_browser", return_value={"opened": True, "used": "system", "label": "Sistem Varsayılan Tarayıcısı"}) as m_open:
            st, _, raw = self.req("POST", "/api/sync/mal/oauth/open-login", {})
            self.assertEqual(st, 200)
            m_open.assert_called_once_with(mal_sync.MAL_LOGIN_URL, browser_id="system", oauth_clean=False)

        # Reset oauth_browser to normal "zen" and verify Step 2 (oauth/start) uses oauth_clean=False by default!
        self.req("PUT", "/api/settings/browsers", {"settings": {"oauth_browser": "zen"}})
        self.req("PUT", "/api/settings/mal-api", {"settings": {"client_id": "diag_cid_777"}})
        with patch.object(browsers, "open_url_in_browser", return_value={"opened": True, "used": "zen", "label": "Zen Browser"}) as m_open2:
            st, _, raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": True})
            self.assertEqual(st, 200)
            res_start = json.loads(raw)
            self.assertEqual(m_open2.call_args[1]["browser_id"], "zen")
            self.assertFalse(m_open2.call_args[1]["oauth_clean"])
            self.assertEqual(res_start["diagnostics"]["stage"], "waiting_for_callback")
            self.assertFalse(res_start["diagnostics"]["callback_received"])
            self.assertFalse(res_start["diagnostics"]["isolated_mode"])
            self.assertIn("reCAPTCHA", res_start["diagnostics"]["diagnosis_tr"])

        # 3. Port mismatch detection + MAL callback error + token exchange failure + success diagnostics
        st, _, raw = self.req("POST", "/api/sync/mal/oauth/start", {
            "open_browser": False,
            "redirect_uri": "http://127.0.0.1:59999/api/sync/mal/oauth/callback",
        })
        self.assertEqual(st, 200)
        bad_port_res = json.loads(raw)
        self.assertTrue(bad_port_res["diagnostics"]["port_mismatch"])
        self.assertIn("PORT UYUŞMAZLIĞI", bad_port_res["diagnostics"]["diagnosis_tr"])

        # 3a. MAL returns ?error=invalid_request on callback
        def req_allow_err(method: str, path: str, body=None):
            try:
                return self.req(method, path, body)
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers.get("Content-Type", ""), exc.read()

        st_err = bad_port_res["state"]
        st, _, err_html = req_allow_err("GET", f"/api/sync/mal/oauth/callback?error=invalid_request&error_description=redirect_uri+mismatch&state={st_err}")
        self.assertEqual(st, 400)
        self.assertIn("App Redirect URL", err_html.decode("utf-8"))
        _, _, d_raw = self.req("GET", "/api/sync/mal/oauth/diagnostics")
        latest = json.loads(d_raw)["latest_attempt"]
        self.assertEqual(latest["stage"], "mal_returned_error")
        self.assertTrue(latest["callback_received"])
        self.assertIn("App Redirect URL", latest["diagnosis_tr"])

        # 3b. Mock server for token exchange failure (401 invalid_client) + preflight probes
        sim_state = {"token_fail": True, "cf_block": False}

        class DiagMockHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/recaptcha/api.js"):
                    body = b"/* google recaptcha v3 */ window.__recaptcha_api = 'https://www.gstatic.com/recaptcha/';"
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/generate_204":
                    self.send_response(204)
                    self.end_headers()
                elif self.path == "/login.php":
                    if sim_state["cf_block"]:
                        body = b"<html><title>Just a moment...</title><div id='challenge-platform'></div></html>"
                    else:
                        body = b"<html><form name='loginForm'><input name='user_name'><input type='password' name='password'></form></html>"
                    self.send_response(200)
                    self.send_header("Set-Cookie", "MALSESSIONID=abc123; Path=/; Secure")
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path.startswith("/v2/anime/1"):
                    body = json.dumps({"id": 1, "title": "Cowboy Bebop"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/v2/users/@me":
                    body = json.dumps({"id": 42, "name": "DiagMaster"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                if sim_state["token_fail"]:
                    body = json.dumps({"error": "invalid_client", "message": "Client authentication failed"}).encode("utf-8")
                    self.send_response(401)
                else:
                    body = json.dumps({"access_token": "DIAG_TOK", "refresh_token": "DIAG_REF", "expires_in": 3600}).encode("utf-8")
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        msrv = ThreadingHTTPServer(("127.0.0.1", 0), DiagMockHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            with patch.object(mal_sync, "MAL_API_BASE", f"http://127.0.0.1:{mp}/v2"), \
                 patch.object(mal_sync, "MAL_TOKEN_URL", f"http://127.0.0.1:{mp}/v1/oauth2/token"), \
                 patch.object(mal_sync, "MAL_LOGIN_URL", f"http://127.0.0.1:{mp}/login.php"), \
                 patch.object(mal_sync, "RECAPTCHA_API_JS_URL", f"http://127.0.0.1:{mp}/recaptcha/api.js"), \
                 patch.object(mal_sync, "GSTATIC_PROBE_URL", f"http://127.0.0.1:{mp}/generate_204"):

                # Token exchange 401 -> records token_exchange_failed & mentions Client Secret / App Type 'web'
                _, _, s_raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                s_tok_fail = json.loads(s_raw)["state"]
                st, _, _ = req_allow_err("GET", f"/api/sync/mal/oauth/callback?code=CODE_FAIL&state={s_tok_fail}")
                self.assertEqual(st, 400)
                _, _, d_raw = self.req("GET", "/api/sync/mal/oauth/diagnostics")
                latest = json.loads(d_raw)["latest_attempt"]
                self.assertEqual(latest["stage"], "token_exchange_failed")
                self.assertEqual(latest["http_status"], 401)
                self.assertIn("Client Secret", latest["diagnosis_tr"])

                # Preflight diagnostics — all green when endpoints are healthy
                correct_cb = f"http://127.0.0.1:{self.port}/api/sync/mal/oauth/callback"
                st, _, p_raw = self.req("POST", "/api/sync/mal/oauth/diagnose", {"redirect_uri": correct_cb})
                self.assertEqual(st, 200)
                p_res = json.loads(p_raw)
                self.assertFalse(p_res["has_blocker"])
                statuses = {c["id"]: c["status"] for c in p_res["checks"]}
                self.assertEqual(statuses, {
                    "recaptcha_js": "ok",
                    "gstatic_cdn": "ok",
                    "mal_login": "ok",
                    "mal_client_id": "ok",
                    "redirect_uri": "ok",
                })

                # Preflight diagnostics — detects blocked reCAPTCHA + Cloudflare challenge
                sim_state["cf_block"] = True
                with patch.object(mal_sync, "RECAPTCHA_API_JS_URL", "http://127.0.0.1:1/recaptcha/api.js"):
                    st, _, p_blk_raw = self.req("POST", "/api/sync/mal/oauth/diagnose", {"redirect_uri": correct_cb})
                    self.assertEqual(st, 200)
                    p_blk = json.loads(p_blk_raw)
                    self.assertTrue(p_blk["has_blocker"])
                    blk_map = {c["id"]: c["status"] for c in p_blk["checks"]}
                    self.assertEqual(blk_map["recaptcha_js"], "fail")
                    self.assertEqual(blk_map["mal_login"], "warn")

                # Successful token exchange transitions stage to "connected"
                sim_state["token_fail"] = False
                _, _, s_ok_raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                s_ok = json.loads(s_ok_raw)["state"]
                st, _, _ = self.req("GET", f"/api/sync/mal/oauth/callback?code=CODE_OK&state={s_ok}")
                self.assertEqual(st, 200)
                _, _, d_ok_raw = self.req("GET", "/api/sync/mal/oauth/diagnostics")
                self.assertEqual(json.loads(d_ok_raw)["latest_attempt"]["stage"], "connected")
                self.assertEqual(json.loads(d_ok_raw)["latest_attempt"]["oauth_username"], "DiagMaster")

                self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})
                self.req("PUT", "/api/settings/browsers", {"settings": {"oauth_browser": "system"}})
        finally:
            msrv.shutdown()
            msrv.server_close()

    def test_20_disappearing_covers_burst_proxy_cache_and_self_healing(self) -> None:
        import time
        import urllib.parse
        from concurrent.futures import ThreadPoolExecutor

        # Ensuremake_jpeg is >= 32 bytes so proxy content validation accepts it
        valid_jpg = make_jpeg(420, 600) + (b"\x00" * 64)
        cdn_lock = threading.Lock()
        cdn_metrics = {"active": 0, "peak": 0, "hits": 0, "flaky_seen": 0}

        class StrictThrottledCdnHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                with cdn_lock:
                    cdn_metrics["active"] += 1
                    cdn_metrics["hits"] += 1
                    if cdn_metrics["active"] > cdn_metrics["peak"]:
                        cdn_metrics["peak"] = cdn_metrics["active"]
                    cur_active = cdn_metrics["active"]

                try:
                    # Simulate real CDN burst protection: >4 concurrent connections from 1 IP -> 429!
                    if cur_active > 4:
                        self.send_response(429)
                        self.end_headers()
                        self.wfile.write(b"Too Many Requests")
                        return

                    # Simulate expired MAL load.json signed thumbnail -> 403
                    if self.path.startswith("/r/96x136/images/manga/"):
                        self.send_response(403)
                        self.end_headers()
                        return

                    # Simulate transient 503 on first try of /images/manga/flaky.jpg
                    if self.path == "/images/manga/flaky.jpg":
                        with cdn_lock:
                            cdn_metrics["flaky_seen"] += 1
                            first_try = cdn_metrics["flaky_seen"] == 1
                        if first_try:
                            self.send_response(503)
                            self.end_headers()
                            return

                    time.sleep(0.03)
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(valid_jpg)))
                    self.end_headers()
                    self.wfile.write(valid_jpg)
                finally:
                    with cdn_lock:
                        cdn_metrics["active"] -= 1

        cdn_srv = AppHTTPServer(("127.0.0.1", 0), StrictThrottledCdnHandler)
        cdn_port = cdn_srv.server_address[1]
        threading.Thread(target=cdn_srv.serve_forever, daemon=True).start()
        try:
            self.assertEqual(AppHTTPServer.request_queue_size, 128)

            # 1. Verify MAL signed thumbnail URL cleaner
            cleaned = media_utils.clean_mal_cdn_fallback_url(
                "https://cdn.myanimelist.net/r/96x136/images/manga/2/283712.jpg?s=expired123"
            )
            self.assertEqual(cleaned, "https://cdn.myanimelist.net/images/manga/2/283712.jpg")

            # 2. Create 12 manga entries with remote URLs (including flaky cover)
            entry_ids: list[int] = []
            remote_urls: list[str] = []
            for idx in range(12):
                slug = "flaky.jpg" if idx == 0 else f"cover_{idx}.jpg"
                r_url = f"http://127.0.0.1:{cdn_port}/images/manga/{slug}"
                remote_urls.append(r_url)
                st, _, raw = self.req("POST", "/api/entries", {
                    "title": f"Burst Manga #{idx}",
                    "category": "manga",
                    "status": "in_progress",
                    "cover_url": r_url,
                })
                self.assertEqual(st, 201)
                entry_ids.append(json.loads(raw)["entry"]["id"])

            # 3. Fire 28 concurrent /api/image-proxy requests at the exact same instant (duplicates + 12 distinct)
            burst_targets = remote_urls + remote_urls + remote_urls[:4]

            def fetch_proxy(u: str):
                qs = urllib.parse.urlencode({"url": u})
                st_code, ctype, body = self.req("GET", f"/api/image-proxy?{qs}")
                return st_code, ctype, len(body)

            with ThreadPoolExecutor(max_workers=28) as pool:
                results = list(pool.map(fetch_proxy, burst_targets))

            # Every single one of the 28 concurrent requests must succeed with 200 image/jpeg!
            for st_code, ctype, blen in results:
                self.assertEqual(st_code, 200)
                self.assertEqual(ctype, "image/jpeg")
                self.assertEqual(blen, len(valid_jpg))

            # Outbound semaphore kept peak concurrent connections <= 4, and singleflight prevented duplicate fetches!
            self.assertLessEqual(cdn_metrics["peak"], 4)
            hits_after_first_wave = cdn_metrics["hits"]
            # 12 unique URLs + 1 retry for flaky.jpg = 13 total CDN hits (not 28!)
            self.assertEqual(hits_after_first_wave, 13)

            # 4. Second wave hits disk cache directly -> 0 additional remote CDN hits!
            for u in remote_urls[:5]:
                st_code, _, blen = fetch_proxy(u)
                self.assertEqual(st_code, 200)
                self.assertEqual(blen, len(valid_jpg))
            self.assertEqual(cdn_metrics["hits"], hits_after_first_wave)

            # 5. All 12 entries in SQLite self-healed automatically from http://... to /api/covers/cover_u_...jpg!
            for eid in entry_ids:
                st, _, raw = self.req("GET", f"/api/entries/{eid}")
                self.assertEqual(st, 200)
                healed_url = json.loads(raw)["entry"]["cover_url"]
                self.assertTrue(healed_url.startswith("/api/covers/cover_u_"), f"Entry {eid} not self-healed: {healed_url}")
                # And serving the healed local file returns 200 directly!
                st_loc, _, loc_bytes = self.req("GET", healed_url)
                self.assertEqual(st_loc, 200)
                self.assertEqual(len(loc_bytes), len(valid_jpg))
        finally:
            cdn_srv.shutdown()
            cdn_srv.server_close()

    def test_21_mal_phase4_xml_export_and_api_hardening(self) -> None:
        import urllib.parse
        import xml.etree.ElementTree as ET
        from unittest.mock import patch
        from backend.services import mal_sync

        # 1. Seed MAL-linked Anime (with CDATA edge-case), MAL-linked Manga, and an unlinked local Anime
        self.req("POST", "/api/entries", {
            "title": "Frieren Export Test",
            "category": "anime",
            "status": "completed",
            "start_date": "2025-10-01",
            "end_date": "2025-10-20",
            "progress_current": 28,
            "progress_total": 28,
            "rating": 10,
            "notes": "Great ending ]]> worth watching!",
            "external_id": "mal:anime:52991",
        })
        self.req("POST", "/api/entries", {
            "title": "Unlinked Local Anime",
            "category": "anime",
            "status": "in_progress",
            "progress_current": 3,
        })
        self.req("POST", "/api/entries", {
            "title": "Berserk Export Test",
            "category": "manga",
            "status": "in_progress",
            "start_date": "2026-01-05",
            "progress_current": 210,
            "progress_total": 376,
            "rating": 9.5,
            "notes": "Masterpiece art",
            "external_id": "mal:manga:2",
        })

        # 2. Export Anime MAL XML (both JSON wrapper and raw application/xml download)
        st, _, raw = self.req("GET", "/api/sync/mal/export-xml?type=anime&format=json")
        self.assertEqual(st, 200)
        j_anime = json.loads(raw)
        self.assertGreaterEqual(j_anime["exported_count"], 1)
        self.assertGreaterEqual(j_anime["skipped_unlinked"], 1)
        self.assertTrue(j_anime["filename"].endswith(".xml"))

        st_xml, ctype_xml, xml_bytes = self.req("GET", "/api/sync/mal/export-xml?type=anime")
        self.assertEqual(st_xml, 200)
        self.assertIn("application/xml", ctype_xml)
        root = ET.fromstring(xml_bytes)
        self.assertEqual(root.findtext("./myinfo/user_export_type"), "1")
        frieren_node = next(
            (n for n in root.findall("./anime") if n.findtext("series_animedb_id") == "52991"),
            None,
        )
        self.assertIsNotNone(frieren_node)
        self.assertEqual(frieren_node.findtext("my_status"), "Completed")
        self.assertEqual(frieren_node.findtext("my_score"), "10")
        self.assertEqual(frieren_node.findtext("my_watched_episodes"), "28")
        self.assertEqual(frieren_node.findtext("update_on_import"), "1")
        self.assertIn("]]>", frieren_node.findtext("my_comments") or "")

        # Round-trip check: our own MAL XML parser cleanly parses back the exported XML!
        rt_type, rt_items = mal_sync.parse_mal_xml_bytes(xml_bytes)
        self.assertEqual(rt_type, "anime")
        self.assertTrue(any(it["external_id"] == "mal:anime:52991" and it["progress_current"] == 28 for it in rt_items))

        # 3. Export Manga MAL XML
        st_m, _, m_xml_bytes = self.req("GET", "/api/sync/mal/export-xml?type=manga")
        self.assertEqual(st_m, 200)
        m_root = ET.fromstring(m_xml_bytes)
        self.assertEqual(m_root.findtext("./myinfo/user_export_type"), "2")
        berserk_node = next(
            (n for n in m_root.findall("./manga") if n.findtext("manga_mangadb_id") == "2"),
            None,
        )
        self.assertIsNotNone(berserk_node)
        self.assertEqual(berserk_node.findtext("my_status"), "Reading")
        self.assertEqual(berserk_node.findtext("my_read_chapters"), "210")
        self.assertEqual(berserk_node.findtext("update_on_import"), "1")

        # 4. Persisted SQLite OAuth pending survives RAM wipe + Basic Auth token fallback + clear_client_secret + flat manga fields
        seen_fields: list[str] = []
        basic_expected = "Basic " + base64.b64encode(b"BASIC_CID_88:BASIC_SEC_99").decode("ascii")

        class HardenedMalHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                if parsed.path == "/v2/users/@me":
                    body = json.dumps({"id": 99, "name": "HardenedUser"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parsed.path == "/v2/users/Tarik366/mangalist":
                    f_val = qs.get("fields", [""])[0]
                    seen_fields.append(f_val)
                    # Reject curly braces AND reject 'authors' to verify mid-tier fallback preserves start_date + synopsis!
                    if "{" in f_val or "authors" in f_val:
                        body = json.dumps({"error": "bad_request", "message": "invalid field"}).encode("utf-8")
                        self.send_response(400)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    body = json.dumps({
                        "data": [{
                            "node": {
                                "id": 13,
                                "title": "One Piece",
                                "num_chapters": 1100,
                                "start_date": "1997-07-22",
                                "synopsis": "Pirate King adventure.",
                            },
                            "list_status": {"status": "reading", "score": 10, "num_chapters_read": 1050},
                        }],
                        "paging": {},
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                # Reject form-body auth (401) and require HTTP Basic Auth to test automatic fallback!
                if self.headers.get("Authorization") != basic_expected:
                    body = json.dumps({"error": "invalid_client", "message": "use basic auth"}).encode("utf-8")
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                body = json.dumps({"access_token": "BASIC_OK_TOK", "refresh_token": "BASIC_REF", "expires_in": 3600}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        msrv = AppHTTPServer(("127.0.0.1", 0), HardenedMalHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            with patch.object(mal_sync, "MAL_API_BASE", f"http://127.0.0.1:{mp}/v2"), \
                 patch.object(mal_sync, "MAL_TOKEN_URL", f"http://127.0.0.1:{mp}/v1/oauth2/token"):
                # 4a. Manga API v2 uses NO curly braces and mid-tier fallback preserves start_date + synopsis
                items = mal_sync.fetch_mal_api_v2_list("Tarik366", "manga", client_id="BASIC_CID_88", include_synopsis=True)
                self.assertEqual(len(items), 1)
                self.assertTrue(all("{" not in f for f in seen_fields), f"Curly braces sent in fields: {seen_fields}")
                self.assertEqual(items[0]["release_date"], "1997-07-22")
                self.assertIn("Pirate King", items[0]["synopsis"])

                # 4b. OAuth start -> wipe RAM _OAUTH_PENDING -> verify backup redacts mal_oauth_pending -> callback succeeds via SQLite + Basic Auth fallback!
                self.req("PUT", "/api/settings/mal-api", {"settings": {"client_id": "BASIC_CID_88", "client_secret": "BASIC_SEC_99"}})
                st, _, s_raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                self.assertEqual(st, 200)
                state_tok = json.loads(s_raw)["state"]

                with mal_sync._OAUTH_LOCK:
                    mal_sync._OAUTH_PENDING.clear()

                _, _, exp_raw = self.req("GET", "/api/export")
                self.assertNotIn("mal_oauth_pending", json.loads(exp_raw).get("settings", {}))

                st_cb, _, cb_html = self.req("GET", f"/api/sync/mal/oauth/callback?code=CODE_BASIC_123&state={state_tok}")
                self.assertEqual(st_cb, 200)
                self.assertIn("HardenedUser", cb_html.decode("utf-8"))

                # 4c. clear_client_secret removes ONLY client_secret while keeping client_id intact!
                st_cs, _, cs_raw = self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_client_secret": True}})
                self.assertEqual(st_cs, 200)
                api_after = json.loads(cs_raw)["api"]
                self.assertTrue(api_after["has_client_id"])
                self.assertFalse(api_after["has_client_secret"])

                self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})
        finally:
            mal_sync.stop_ephemeral_oauth_listener()
            msrv.shutdown()
            msrv.server_close()

    def test_22_mihon_style_mal_oauth_ephemeral_port_and_sync(self) -> None:
        import socket
        import time
        import urllib.parse
        from unittest.mock import patch
        from backend.services import mal_sync

        # Pick an unused local port to test the ephemeral fixed OAuth callback server safely
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s_tmp:
            s_tmp.bind(("127.0.0.1", 0))
            test_cb_port = int(s_tmp.getsockname()[1])
        test_cb_uri = f"http://127.0.0.1:{test_cb_port}/callback"

        token_forms_seen: list[dict[str, str]] = []
        patches_seen: list[tuple[str, dict[str, str]]] = []
        mal_pull_state = {"anime_ep": 4, "manga_ch": 10}

        class MihonMockMalHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path == "/v2/users/@me":
                    body = json.dumps({"id": 777, "name": "MihonTester"}).encode("utf-8")
                    self.send_response(200)
                elif parsed.path == "/v2/users/@me/animelist":
                    body = json.dumps({
                        "data": [{
                            "node": {"id": 9100, "title": "Mihon Test Anime 9100", "num_episodes": 28, "start_date": "2023-09-29"},
                            "list_status": {"status": "watching", "score": 9, "num_watched_episodes": mal_pull_state["anime_ep"]},
                        }],
                        "paging": {},
                    }).encode("utf-8")
                    self.send_response(200)
                elif parsed.path == "/v2/users/@me/mangalist":
                    body = json.dumps({
                        "data": [{
                            "node": {"id": 9200, "title": "Mihon Test Manga 9200", "num_chapters": 327, "start_date": "1998-09-03"},
                            "list_status": {"status": "reading", "score": 10, "num_chapters_read": mal_pull_state["manga_ch"]},
                        }],
                        "paging": {},
                    }).encode("utf-8")
                    self.send_response(200)
                else:
                    body = b"{}"
                    self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw_form = self.rfile.read(length).decode("utf-8", errors="replace")
                parsed_form = {k: v[0] for k, v in urllib.parse.parse_qs(raw_form).items()}
                token_forms_seen.append(parsed_form)
                body = json.dumps({
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "access_token": "MIHON_ACCESS_TOKEN",
                    "refresh_token": "MIHON_REFRESH_TOKEN",
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PATCH(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw_form = self.rfile.read(length).decode("utf-8", errors="replace")
                parsed_form = {k: v[0] for k, v in urllib.parse.parse_qs(raw_form).items()}
                patches_seen.append((self.path, parsed_form))
                body = json.dumps({"status": parsed_form.get("status", "watching")}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        msrv = AppHTTPServer(("127.0.0.1", 0), MihonMockMalHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            with patch.object(config, "MAL_DEFAULT_PUBLIC_CLIENT_ID", "MIHON_PUBLIC_CID_999"), \
                 patch.object(config, "MAL_OAUTH_CALLBACK_PORT", test_cb_port), \
                 patch.object(config, "MAL_DEFAULT_REDIRECT_URI", test_cb_uri), \
                 patch.object(mal_sync, "MAL_API_BASE", f"http://127.0.0.1:{mp}/v2"), \
                 patch.object(mal_sync, "MAL_TOKEN_URL", f"http://127.0.0.1:{mp}/v1/oauth2/token"):

                # Ensure user DB has NO personal Client ID saved
                self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})

                # 1. Status reflects zero-config builtin Public Client ID & fixed callback URI
                st, _, raw = self.req("GET", "/api/sync/mal/status")
                self.assertEqual(st, 200)
                api_meta = json.loads(raw)["api"]
                self.assertTrue(api_meta["has_client_id"])
                self.assertTrue(api_meta["has_builtin_client_id"])
                self.assertFalse(api_meta["has_custom_client_id"])
                self.assertEqual(api_meta["client_source"], "builtin")
                self.assertFalse(api_meta["has_client_secret"])
                self.assertEqual(api_meta["default_redirect_uri"], test_cb_uri)

                # 2. 1-click OAuth start -> 128-char PKCE verifier + ephemeral callback listener bound on fixed port!
                st, _, s_raw = self.req("POST", "/api/sync/mal/oauth/start", {"open_browser": False})
                self.assertEqual(st, 200)
                s_data = json.loads(s_raw)
                self.assertTrue(s_data["callback_listener_active"])
                self.assertEqual(s_data["client_source"], "builtin")
                self.assertEqual(s_data["redirect_uri"], test_cb_uri)
                auth_qs = urllib.parse.parse_qs(urllib.parse.urlparse(s_data["auth_url"]).query)
                self.assertEqual(auth_qs["client_id"][0], "MIHON_PUBLIC_CID_999")
                self.assertEqual(auth_qs["code_challenge_method"][0], "plain")
                self.assertEqual(len(auth_qs["code_challenge"][0]), 128)
                self.assertEqual(auth_qs["redirect_uri"][0], test_cb_uri)
                self.assertTrue(mal_sync.is_ephemeral_oauth_listener_running())

                # 3. Browser hits the dedicated ephemeral fixed port (NOT main app port!)
                cb_url = f"{test_cb_uri}?code=MIHON_AUTH_CODE_555&state={s_data['state']}"
                with urllib.request.urlopen(cb_url, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    cb_html = resp.read().decode("utf-8")
                    self.assertIn("MihonTester", cb_html)

                # Verify NO client_secret sent to MAL token endpoint & 128-char PKCE code_verifier matched!
                self.assertEqual(len(token_forms_seen), 1)
                self.assertEqual(token_forms_seen[0]["client_id"], "MIHON_PUBLIC_CID_999")
                self.assertNotIn("client_secret", token_forms_seen[0])
                self.assertEqual(token_forms_seen[0]["code_verifier"], auth_qs["code_challenge"][0])

                # Verify two_way_push_on_edit auto-enabled on connect!
                st, _, st_raw = self.req("GET", "/api/sync/mal/status")
                api_conn = json.loads(st_raw)["api"]
                self.assertTrue(api_conn["oauth_connected"])
                self.assertEqual(api_conn["oauth_username"], "MihonTester")
                self.assertTrue(api_conn["two_way_push_on_edit"])

                # 4. 1-click "MAL ile Eşitle" (/api/sync/mal/sync-all) pulls Anime & Manga
                st, _, sync1_raw = self.req("POST", "/api/sync/mal/sync-all", {"include_anime": True, "include_manga": True})
                self.assertEqual(st, 200)
                sync1 = json.loads(sync1_raw)
                self.assertTrue(sync1["bidirectional"])
                self.assertEqual(sync1["added"], 2)

                _, _, entries_raw = self.req("GET", "/api/entries")
                all_ents = json.loads(entries_raw)["entries"]
                anime_ent = next(e for e in all_ents if e.get("external_id") == "mal:anime:9100")
                manga_ent = next(e for e in all_ents if e.get("external_id") == "mal:manga:9200")

                # 5. Episode Heatmap upsert MUST NEVER push to MAL!
                patches_seen.clear()
                st_ep, _, _ = self.req("PUT", f"/api/entries/{anime_ent['id']}/episodes/upsert", {
                    "season": 1, "episode_number": 5, "watched": True, "rating": 9.5, "sync_progress": True
                })
                self.assertEqual(st_ep, 200)
                time.sleep(0.15)
                self.assertEqual(len(patches_seen), 0, "Episode Heatmap MUST NOT push to MAL!")

                # 6. Direct Anime card edit auto-pushes to MAL immediately!
                st_upd, _, _ = self.req("PATCH", f"/api/entries/{anime_ent['id']}", {"progress_current": 6})
                self.assertEqual(st_upd, 200)
                deadline = time.time() + 2.0
                while len(patches_seen) < 1 and time.time() < deadline:
                    time.sleep(0.05)
                self.assertEqual(len(patches_seen), 1)
                self.assertEqual(patches_seen[0][0], "/v2/anime/9100/my_list_status")
                self.assertEqual(patches_seen[0][1]["num_watched_episodes"], "6")

                # 7. Offline local Manga edit -> 1-click sync-all pushes modified Manga first, then pulls MAL updates!
                patches_seen.clear()
                self.req("PUT", "/api/settings/mal-api", {"settings": {"two_way_push_on_edit": False}})
                time.sleep(1.05)  # Ensure updated_at > last_sync (1s ISO granularity)
                self.req("PATCH", f"/api/entries/{manga_ent['id']}", {"progress_current": 25})
                mal_pull_state["anime_ep"] = 7

                st_s2, _, sync2_raw = self.req("POST", "/api/sync/mal/sync-all", {"include_anime": True, "include_manga": True})
                self.assertEqual(st_s2, 200)
                sync2 = json.loads(sync2_raw)
                self.assertEqual(sync2["pushed"], 1)
                self.assertEqual(len(patches_seen), 1)
                self.assertEqual(patches_seen[0][0], "/v2/manga/9200/my_list_status")
                self.assertEqual(patches_seen[0][1]["num_chapters_read"], "25")

                # 8. Custom Client ID override takes precedence over builtin, and clearing falls back cleanly to builtin
                self.req("PUT", "/api/settings/mal-api", {"settings": {"client_id": "CUSTOM_OVERRIDE_77"}})
                _, _, cust_raw = self.req("GET", "/api/sync/mal/status")
                self.assertEqual(json.loads(cust_raw)["api"]["client_source"], "custom")
                self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})
                _, _, back_raw = self.req("GET", "/api/sync/mal/status")
                self.assertEqual(json.loads(back_raw)["api"]["client_source"], "builtin")
        finally:
            mal_sync.stop_ephemeral_oauth_listener()
            msrv.shutdown()
            msrv.server_close()
            self.assertFalse(mal_sync.is_ephemeral_oauth_listener_running())

    def test_23_mal_sync_preserves_new_anime_order_auto_links_and_unicode(self) -> None:
        import time
        import urllib.parse
        from unittest.mock import patch
        from backend.services import mal_sync, search

        # 1. Unicode norm_title_key preserves non-Latin titles and never collapses them to ""
        k_jp1 = db.norm_title_key("進撃の巨人")
        k_jp2 = db.norm_title_key("呪術廻戦")
        self.assertTrue(len(k_jp1) > 0)
        self.assertNotEqual(k_jp1, k_jp2)
        self.assertEqual(db.norm_title_key("!!! ---"), "")

        # 2. Online AniList search emits external_id="mal:anime:<idMal>"
        fake_anilist_json = json.dumps({
            "data": {
                "Page": {
                    "media": [{
                        "idMal": 52991,
                        "title": {"romaji": "Sousou no Frieren", "english": "Frieren"},
                        "coverImage": {"extraLarge": "https://img.example/frieren.jpg", "large": ""},
                        "description": "Elf mage journey.",
                        "episodes": 28,
                        "chapters": None,
                        "season": "FALL",
                        "seasonYear": 2023,
                        "startDate": {"year": 2023, "month": 9, "day": 29},
                        "nextAiringEpisode": None,
                        "studios": {"nodes": [{"name": "Madhouse"}]},
                    }]
                }
            }
        }).encode("utf-8")

        class _FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self, *a):
                return fake_anilist_json

        with patch.object(search.urllib.request, "urlopen", return_value=_FakeResp()):
            al_res = search._fetch_anilist_search("Frieren", "ANIME")
            self.assertEqual(len(al_res), 1)
            self.assertEqual(al_res[0]["external_id"], "mal:anime:52991")

        # 3. End-to-end sync preservation, POST auto-push, unlinked local protection & Japanese title safety
        patches_seen: list[tuple[str, dict[str, str]]] = []
        mal_animes = [
            {
                "node": {"id": 88000, "title": "Old Static MAL Anime", "num_episodes": 12, "start_date": "2020-01-01"},
                "list_status": {"status": "completed", "score": 8, "num_episodes_watched": 12},
            },
            {
                "node": {"id": 88002, "title": "Manual Local Override Anime", "num_episodes": 24, "start_date": "2024-04-01"},
                "list_status": {"status": "plan_to_watch", "score": 0, "num_episodes_watched": 0},
            },
            {
                "node": {"id": 88003, "title": "進撃の巨人", "num_episodes": 25, "start_date": "2013-04-07"},
                "list_status": {"status": "completed", "score": 10, "num_episodes_watched": 25},
            },
            {
                "node": {"id": 88004, "title": "呪術廻戦", "num_episodes": 24, "start_date": "2020-10-03"},
                "list_status": {"status": "watching", "score": 9, "num_episodes_watched": 12},
            },
        ]

        class PreserveMockHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path == "/v2/users/@me/animelist":
                    body = json.dumps({"data": mal_animes, "paging": {}}).encode("utf-8")
                    self.send_response(200)
                elif parsed.path == "/v2/users/@me/mangalist":
                    body = json.dumps({"data": [], "paging": {}}).encode("utf-8")
                    self.send_response(200)
                else:
                    body = b"{}"
                    self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PATCH(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw_form = self.rfile.read(length).decode("utf-8", errors="replace")
                parsed_form = {k: v[0] for k, v in urllib.parse.parse_qs(raw_form).items()}
                patches_seen.append((self.path, parsed_form))
                body = json.dumps({"status": parsed_form.get("status", "watching")}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        msrv = AppHTTPServer(("127.0.0.1", 0), PreserveMockHandler)
        mp = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()
        try:
            with patch.object(mal_sync, "MAL_API_BASE", f"http://127.0.0.1:{mp}/v2"):
                mal_sync.save_mal_api_settings({
                    "client_id": "PRESERVE_CID",
                    "access_token": "PRESERVE_TOK",
                    "token_expires_at": int(time.time()) + 3600,
                    "oauth_username": "PreserveTester",
                    "two_way_push_on_edit": True,
                })

                # 3a. Initial pull imports Old Static + both Japanese titles separately without collision
                st, _, r1_raw = self.req("POST", "/api/sync/mal/sync-all", {"include_anime": True, "include_manga": False})
                self.assertEqual(st, 200)
                _, _, list_raw = self.req("GET", "/api/entries")
                ents1 = json.loads(list_raw)["entries"]
                old_static = next(e for e in ents1 if e["external_id"] == "mal:anime:88000")
                old_static_upd_before = old_static["updated_at"]
                self.assertTrue(any(e["external_id"] == "mal:anime:88003" and e["title"] == "進撃の巨人" for e in ents1))
                self.assertTrue(any(e["external_id"] == "mal:anime:88004" and e["title"] == "呪術廻戦" for e in ents1))

                # Delete Manual Local Override from local DB to simulate user adding it fresh locally without external_id
                man_existing = next(e for e in ents1 if e["external_id"] == "mal:anime:88002")
                self.req("DELETE", f"/api/entries/{man_existing['id']}")

                time.sleep(1.05)

                # 3b. User adds a brand-new local anime NOT on MAL -> must stay #1 even after sync!
                st_new, _, new_raw = self.req("POST", "/api/entries", {
                    "title": "Brand New Local Anime Only",
                    "category": "anime",
                    "status": "in_progress",
                    "progress_current": 2,
                })
                self.assertEqual(st_new, 201)
                new_local_id = json.loads(new_raw)["entry"]["id"]

                # 3c. User adds a new anime WITH external_id (picked via online search) -> auto-pushes on POST!
                patches_seen.clear()
                st_post_mal, _, _ = self.req("POST", "/api/entries", {
                    "title": "New Online Picked Anime",
                    "category": "anime",
                    "status": "in_progress",
                    "progress_current": 1,
                    "external_id": "mal:anime:88001",
                })
                self.assertEqual(st_post_mal, 201)
                deadline = time.time() + 2.0
                while len(patches_seen) < 1 and time.time() < deadline:
                    time.sleep(0.05)
                self.assertEqual(len(patches_seen), 1)
                self.assertEqual(patches_seen[0][0], "/v2/anime/88001/my_list_status")
                self.assertEqual(patches_seen[0][1]["num_watched_episodes"], "1")

                # 3d. User manually adds an unlinked anime that exists on MAL as plan_to_watch/0
                time.sleep(1.05)
                patches_seen.clear()
                st_man, _, man_raw = self.req("POST", "/api/entries", {
                    "title": "Manual Local Override Anime",
                    "category": "anime",
                    "status": "in_progress",
                    "progress_current": 4,
                    "rating": 9,
                })
                self.assertEqual(st_man, 201)
                man_id = json.loads(man_raw)["entry"]["id"]

                # 3e. Run bidirectional sync -> unchanged Old Static MUST NOT touch updated_at,
                #     Brand New Local stays near top (above Old Static),
                #     and Manual Local Override keeps in_progress/4 AND gets linked & pushed to MAL!
                st_sync, _, sync_raw = self.req("POST", "/api/sync/mal/sync-all", {"include_anime": True, "include_manga": False})
                self.assertEqual(st_sync, 200)
                sync_res = json.loads(sync_raw)
                self.assertGreaterEqual(sync_res["pushed"], 1)

                _, _, list2_raw = self.req("GET", "/api/entries")
                ents2 = json.loads(list2_raw)["entries"]
                ids_order = [e["id"] for e in ents2]
                old_static_after = next(e for e in ents2 if e["external_id"] == "mal:anime:88000")
                man_after = next(e for e in ents2 if e["id"] == man_id)

                self.assertEqual(old_static_after["updated_at"], old_static_upd_before)
                self.assertLess(ids_order.index(new_local_id), ids_order.index(old_static_after["id"]))
                self.assertEqual(man_after["status"], "in_progress")
                self.assertEqual(man_after["progress_current"], 4)
                self.assertEqual(man_after["external_id"], "mal:anime:88002")
                self.assertTrue(
                    any(p == "/v2/anime/88002/my_list_status" and f.get("num_watched_episodes") == "4" for p, f in patches_seen),
                    f"Expected newly-linked local anime to be pushed to MAL, saw: {patches_seen}",
                )

                self.req("PUT", "/api/settings/mal-api", {"settings": {"clear_credentials": True}})
        finally:
            msrv.shutdown()
            msrv.server_close()

    def test_24_two_tier_plugin_system_json_and_python(self) -> None:
        import io
        import zipfile
        from backend.services import plugins

        def req_allow_err(method: str, path: str, body=None):
            try:
                return self.req(method, path, body)
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers.get("Content-Type", ""), exc.read()

        # 1. Built-in plugins discovered (2 JSON cosmetic + 1 Python feature), Python disabled & untrusted by default
        st, _, raw = self.req("GET", "/api/plugins")
        self.assertEqual(st, 200)
        plist = {p["id"]: p for p in json.loads(raw)["plugins"]}
        self.assertIn("sakura-bloom", plist)
        self.assertIn("cyber-crt", plist)
        self.assertIn("activity-journal", plist)
        self.assertEqual(plist["sakura-bloom"]["type"], "cosmetic")
        self.assertEqual(plist["activity-journal"]["type"], "python")
        self.assertFalse(plist["activity-journal"]["enabled"])
        self.assertFalse(plist["activity-journal"]["trusted"])

        # 2. Exclusive cosmetic theme toggle + bundle variables & award templates + JSON export
        st, _, raw = self.req("POST", "/api/plugins/sakura-bloom/toggle", {"enabled": True})
        self.assertEqual(st, 200)
        b1 = json.loads(raw)["bundle"]
        self.assertEqual(b1["theme"]["variables"]["--accent"], "#f472b6")
        self.assertIn("sakura-bloom:sakura_season", b1["presets"]["award_templates"])

        st, _, raw = self.req("POST", "/api/plugins/cyber-crt/toggle", {"enabled": True})
        self.assertEqual(st, 200)
        b2 = json.loads(raw)["bundle"]
        self.assertEqual(b2["theme"]["variables"]["--accent"], "#00f5d4")
        self.assertNotIn("sakura-bloom:sakura_season", b2["presets"]["award_templates"])

        st_exp, _, exp_bytes = self.req("GET", "/api/plugins/sakura-bloom/export")
        self.assertEqual(st_exp, 200)
        self.assertEqual(json.loads(exp_bytes)["id"], "sakura-bloom")

        # 3. Visual Theme Builder creates sanitized user JSON plugin & sanitizes unsafe CSS
        st, _, c_raw = self.req("POST", "/api/plugins/create-cosmetic", {
            "enable_after": True,
            "manifest": {
                "id": "custom-emerald",
                "name": "Emerald Studio",
                "author": "TestUser",
                "theme": {
                    "variables": {
                        "--accent": "#10b981",
                        "--bad-inj": "red; } body { display:none }",
                    }
                },
                "custom_css": ".card { color: red; }</style><script>alert(1)</script>",
            },
        })
        self.assertEqual(st, 201)
        c_res = json.loads(c_raw)
        self.assertEqual(c_res["plugin_id"], "custom-emerald")
        self.assertEqual(c_res["bundle"]["theme"]["variables"]["--accent"], "#10b981")
        self.assertNotIn("--bad-inj", c_res["bundle"]["theme"]["variables"])
        self.assertNotIn("</style>", c_res["bundle"]["custom_css"].lower())
        self.assertTrue((config.PLUGINS_USER_DIR / "custom-emerald.json").is_file())

        # 4. Python plugin trust gate -> untrusted rejected (400), trusted loads & executes hooks + routes!
        st_no_trust, _, _ = req_allow_err("POST", "/api/plugins/activity-journal/toggle", {"enabled": True, "trust": False})
        self.assertEqual(st_no_trust, 400)

        st_ok, _, t_raw = self.req("POST", "/api/plugins/activity-journal/toggle", {"enabled": True, "trust": True})
        self.assertEqual(st_ok, 200)
        self.assertTrue(json.loads(t_raw)["ok"])

        # Asset serving allows ui.js but strictly blocks .py source access!
        st_js, ctype_js, js_bytes = self.req("GET", "/api/plugins/activity-journal/assets/ui.js")
        self.assertEqual(st_js, 200)
        self.assertIn("javascript", ctype_js)
        self.assertIn("registerTopbarButton", js_bytes.decode("utf-8"))

        st_py_blk, _, _ = req_allow_err("GET", "/api/plugins/activity-journal/assets/main.py")
        self.assertEqual(st_py_blk, 404)

        # Creating an entry fires entry_created hook into activity-journal!
        self.req("POST", "/api/entries", {
            "title": "Plugin Hook Trigger Game",
            "category": "game",
            "status": "in_progress",
            "progress_current": 5,
        })
        st_sum, _, sum_raw = self.req("GET", "/api/plugins/activity-journal/custom/summary")
        self.assertEqual(st_sum, 200)
        sum_data = json.loads(sum_raw)
        self.assertGreaterEqual(sum_data["stats"]["event_count"], 1)
        self.assertTrue(any("Plugin Hook Trigger Game" in ev["title"] for ev in sum_data["events"]))

        # Plugin config saves & redacts secret/token/webhook keys in backup export!
        st_cfg, _, _ = self.req("PUT", "/api/plugins/activity-journal/config", {
            "config": {"track_updates": False, "max_events": 50, "discord_webhook": "https://secret.hook/123"}
        })
        self.assertEqual(st_cfg, 200)
        _, _, bkp_raw = self.req("GET", "/api/export")
        bkp_pl_cfg = json.loads(bkp_raw)["settings"]["plugin_cfg:activity-journal"]
        self.assertEqual(bkp_pl_cfg["max_events"], 50)
        self.assertEqual(bkp_pl_cfg["discord_webhook"], "")

        # 5. Safe ZIP installer rejects path traversal (../evil.txt) & installs valid Python zip plugin cleanly
        bad_buf = io.BytesIO()
        with zipfile.ZipFile(bad_buf, "w") as zf:
            zf.writestr("../evil.txt", "boom")
            zf.writestr("plugin.json", json.dumps({"id": "evil", "name": "Evil", "type": "cosmetic"}))
        st_bad_zip, _, _ = req_allow_err("POST", "/api/plugins/install", {
            "filename": "evil.zip",
            "content_base64": base64.b64encode(bad_buf.getvalue()).decode("ascii"),
        })
        self.assertEqual(st_bad_zip, 400)

        good_buf = io.BytesIO()
        with zipfile.ZipFile(good_buf, "w") as zf:
            zf.writestr("my-zip-py/plugin.json", json.dumps({
                "id": "zip-greeter",
                "name": "Zip Greeter",
                "version": "1.2.0",
                "type": "python",
                "entry": "main.py",
            }))
            zf.writestr("my-zip-py/main.py", (
                "def on_load(ctx):\n"
                "    ctx.register_route('GET', '/ping', lambda qs, body, c: {'ok': True, 'pong': 'zip-works'})\n"
            ))
        st_good_zip, _, gz_raw = self.req("POST", "/api/plugins/install", {
            "filename": "zip-greeter.zip",
            "content_base64": base64.b64encode(good_buf.getvalue()).decode("ascii"),
        })
        self.assertEqual(st_good_zip, 201)
        self.assertEqual(json.loads(gz_raw)["plugin_id"], "zip-greeter")

        # Trust & enable installed zip plugin -> invoke its custom route!
        self.req("POST", "/api/plugins/zip-greeter/toggle", {"enabled": True, "trust": True})
        st_ping, _, ping_raw = self.req("GET", "/api/plugins/zip-greeter/custom/ping")
        self.assertEqual(st_ping, 200)
        self.assertEqual(json.loads(ping_raw)["pong"], "zip-works")

        # Built-in plugin cannot be deleted (400); user plugins delete cleanly (200)!
        st_del_bi, _, _ = req_allow_err("DELETE", "/api/plugins/sakura-bloom")
        self.assertEqual(st_del_bi, 400)

        st_del_u1, _, _ = self.req("DELETE", "/api/plugins/zip-greeter")
        self.assertEqual(st_del_u1, 200)
        st_del_u2, _, _ = self.req("DELETE", "/api/plugins/custom-emerald")
        self.assertEqual(st_del_u2, 200)
        self.req("POST", "/api/plugins/activity-journal/toggle", {"enabled": False})
        self.req("POST", "/api/plugins/cyber-crt/toggle", {"enabled": False})
        self.assertFalse((config.PLUGINS_USER_DIR / "custom-emerald.json").exists())
        plugins.unload_all_plugins()


if __name__ == "__main__":
    unittest.main()
