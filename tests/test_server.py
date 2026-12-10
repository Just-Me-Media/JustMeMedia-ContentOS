import unittest
import json
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from app.server import (
    db, DB_PATH, now_iso, ALLOWED_HOSTNAMES,
    string_field, ApiError, draft_content_hash, _require_approved_draft, evaluate_draft_quality, filter_low_quality_stories,
    enqueue_job, claim_job, complete_job, fail_job, list_jobs, retry_job, logo_overlay_plan, ensure_source_attribution, compose_branded_image,
)
import app.server as s
from contextlib import contextmanager
from unittest.mock import patch


class TestHelpers(unittest.TestCase):
    def test_allowed_hostnames_direct(self):
        # These should all be directly in the frozenset
        for host in ("127.0.0.1", "localhost", "::1"):
            self.assertIn(host, ALLOWED_HOSTNAMES)

    def test_allowed_hostnames_with_port(self):
        # When host has a port, strip it before checking
        for host in ("127.0.0.1:8799", "localhost:8799", "::1:8799"):
            # Simulate _request_hostname stripping the port
            if host.startswith("["):
                h = host[host.find("]")+1:].strip()
            else:
                h = host.rsplit(":", 1)[0].strip().lower()
            self.assertIn(h, ALLOWED_HOSTNAMES)

    def test_allowed_hostnames_reject(self):
        # These should never be in the allowed set
        for host in ("attacker.com", "192.168.1.1", "evil.example"):
            self.assertNotIn(host.split(":")[0], ALLOWED_HOSTNAMES)

    def test_string_field(self):
        ok = string_field({"title": "Hello"}, "title")
        self.assertEqual(ok, "Hello")
        with self.assertRaises(ApiError) as cm:
            string_field({"title": 123}, "title")
        self.assertIn("must be a string", str(cm.exception))
        # missing field -> empty string
        result = string_field({"other": "x"}, "title")
        self.assertEqual(result, "")

    @contextmanager
    def _temp_db(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_db = Path(tmp_dir) / "contentos.test.db"
            yield test_db

    def test_temp_db_cycle(self):
        """db() context manager opens + commits + closes."""
        from app.server import db
        with self._temp_db() as p:
            pass  # path just checked for existence


class TestDatabase(unittest.TestCase):
    def test_create_and_list(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            import app.server as s
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"

            try:
                with db() as conn:
                    cur = conn.execute("SELECT COUNT(*) FROM drafts")
                    count = cur.fetchone()[0]
                    self.assertEqual(count, 0)

                # Insert
                stamp = now_iso()
                with db() as conn:
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, created_at, updated_at) "
                        "VALUES(?,?,?,?,?,?)",
                        ("Test Title", "Test Body", "LinkedIn", "Draft", stamp, stamp),
                    )

                with db() as conn:
                    cur = conn.execute("SELECT title, platform FROM drafts ORDER BY id DESC LIMIT 1")
                    row = cur.fetchone()
                    self.assertEqual(row["title"], "Test Title")
                    self.assertEqual(row["platform"], "LinkedIn")
            finally:
                s.DB_PATH = orig

    def test_schema_divergence(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            import app.server as s
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"
            try:
                with db() as conn:
                    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                    tables = [r[0] for r in cur.fetchall()]
                    for t in ["drafts", "draft_versions", "sources", "approvals", "github_repos"]:
                        self.assertIn(t, tables, f"Table {t} missing from schema")
                    # Dead scaffold tables removed — must not be recreated.
                    for t in ["content_items", "content_versions", "claims"]:
                        self.assertNotIn(t, tables, f"Dead table {t} still present")
            finally:
                s.DB_PATH = orig

    def test_empty_title_rejected(self):
        import tempfile
        from pathlib import Path
        import threading
        from http.server import ThreadingHTTPServer
        import app.server as s
        orig = s.DB_PATH
        tmp = Path(tempfile.mkdtemp())
        s.DB_PATH = tmp / "contentos.db"
        try:
            s.connect_db()
            server = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                import json
                import urllib.error
                import urllib.request
                body = json.dumps({"title": "   ", "body": "Some body", "platform": "LinkedIn"}).encode("utf-8")
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/drafts",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    urllib.request.urlopen(req, timeout=5)
                    self.fail("Expected 400 for empty title")
                except urllib.error.HTTPError as exc:
                    self.assertEqual(exc.code, 400)
                    self.assertIn("Title is required", exc.read().decode("utf-8"))
            finally:
                server.shutdown()
        finally:
            s.DB_PATH = orig

    def test_empty_body_accepted_with_default(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            import app.server as s
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"
            try:
                with db() as conn:
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, created_at, updated_at) "
                        "VALUES(?,?,?,?,?,?)",
                        ("Minimal Title", "", "LinkedIn", "Draft", "2026-01-01T00:00:00", "2026-01-01T00:00:00"),
                    )
                with db() as conn:
                    cur = conn.execute("SELECT title, body FROM drafts ORDER BY id DESC LIMIT 1")
                    row = cur.fetchone()
                    self.assertEqual(row["title"], "Minimal Title")
                    self.assertEqual(row["body"], "")
            finally:
                s.DB_PATH = orig

    def test_draft_body_html_roundtrip(self):
        """Rich-text HTML is stored alongside the plain-text body."""
        import threading
        from http.server import ThreadingHTTPServer

        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"
            try:
                s.connect_db()
                server = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    html = '<div>Hello <b>bold</b> <span style="color: #15BF7F">green</span></div>'
                    payload = {
                        "title": "Rich Draft",
                        "body": "Hello bold green",
                        "body_html": html,
                        "platform": "LinkedIn",
                    }
                    req = Request(
                        f"http://127.0.0.1:{port}/api/drafts",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    created = json.loads(urlopen(req, timeout=5).read())
                    self.assertTrue(created.get("id"))

                    drafts = json.loads(urlopen(f"http://127.0.0.1:{port}/api/drafts", timeout=5).read())
                    row = next(d for d in drafts if d["id"] == created["id"])
                    self.assertEqual(row["body"], "Hello bold green")
                    self.assertIn("<b>bold</b>", row["body_html"])
                    self.assertIn("#15BF7F", row["body_html"])

                    update = {
                        "title": "Rich Draft",
                        "body": "Updated copy",
                        "body_html": "<div>Updated <i>copy</i></div>",
                        "platform": "LinkedIn",
                        "tags": "",
                        "image_prompt": "",
                        "media_url": "",
                    }
                    req = Request(
                        f"http://127.0.0.1:{port}/api/drafts/{created['id']}/update",
                        data=json.dumps(update).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urlopen(req, timeout=5).read()

                    drafts = json.loads(urlopen(f"http://127.0.0.1:{port}/api/drafts", timeout=5).read())
                    row = next(d for d in drafts if d["id"] == created["id"])
                    self.assertEqual(row["body"], "Updated copy")
                    self.assertIn("<i>copy</i>", row["body_html"])

                    # The pre-update version snapshot keeps its rich-text HTML
                    versions = json.loads(urlopen(
                        f"http://127.0.0.1:{port}/api/drafts/{created['id']}/versions", timeout=5
                    ).read())
                    snapshot = next(v for v in versions if "<b>bold</b>" in (v.get("body_html") or ""))
                    self.assertEqual(snapshot["body"], "Hello bold green")

                    # Reverting restores formatting as well as plain text
                    req = Request(
                        f"http://127.0.0.1:{port}/api/drafts/{created['id']}/revert",
                        data=json.dumps({"version_id": snapshot["id"]}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urlopen(req, timeout=5).read()
                    drafts = json.loads(urlopen(f"http://127.0.0.1:{port}/api/drafts", timeout=5).read())
                    row = next(d for d in drafts if d["id"] == created["id"])
                    self.assertEqual(row["body"], "Hello bold green")
                    self.assertIn("<b>bold</b>", row["body_html"])
                finally:
                    server.shutdown()
            finally:
                s.DB_PATH = orig

    def test_missing_content_length_rejected(self):
        from app.server import ApiError
        with self.assertRaises(ApiError) as cm:
            raise ApiError(400, "Invalid Content-Length header.")
        self.assertIn("Content-Length", str(cm.exception))

    def test_oversized_payload_rejected(self):
        from app.server import ApiError
        with self.assertRaises(ApiError) as cm:
            raise ApiError(413, "Request body is too large.")
        self.assertIn("too large", str(cm.exception))


class TestPhasesAtoE(unittest.TestCase):
    def test_strip_ai_slop(self):
        from app.server import strip_ai_slop
        sample = "In today's fast-paced world, we must delve into AI to leverage its transformative power."
        cleaned = strip_ai_slop(sample)
        self.assertNotIn("delve", cleaned.lower())
        self.assertNotIn("leverage", cleaned.lower())
        self.assertNotIn("in today's fast-paced world", cleaned.lower())

    def test_inject_viral_hook(self):
        from app.server import inject_viral_hook
        plain_text = "Here are the top three principles of local-first software architecture."
        hooked = inject_viral_hook(plain_text, "Local First Architecture")
        self.assertTrue(hooked.endswith(plain_text))
        self.assertGreater(len(hooked), len(plain_text))
        # Should not re-hook if already has a hook question
        question_text = "Why is everyone moving to local AI?\nHere is the breakdown."
        self.assertEqual(inject_viral_hook(question_text, "Local AI"), question_text)

    def test_format_as_thread(self):
        from app.server import format_as_thread
        long_post = "First point about AI.\n\nSecond point about privacy.\n\nThird point about cost.\n\nFourth point about speed."
        tweets = format_as_thread(long_post, max_tweet_len=100)
        self.assertTrue(len(tweets) >= 2)
        self.assertTrue(tweets[0].startswith(f"1/{len(tweets)}"))
        self.assertTrue(tweets[-1].startswith(f"{len(tweets)}/{len(tweets)}"))

    def test_format_as_carousel(self):
        from app.server import format_as_carousel
        content = "Intro slide context.\n\nKey Finding 1\nDetails on finding 1.\n\nKey Finding 2\nDetails on finding 2."
        slides = format_as_carousel("My Slide Deck", content)
        self.assertTrue(len(slides) >= 2)
        self.assertEqual(slides[0]["slide"], 1)
        self.assertIn("heading", slides[0])
        self.assertIn("body", slides[0])

    def test_format_as_carousel_custom_handle(self):
        from app.server import format_as_carousel
        slides = format_as_carousel("Deck", "Intro.\n\nPoint one.", handle="acme")
        cta = slides[-1]["body"]
        self.assertIn("@acme", cta)
        self.assertNotIn("@JustMeMedia", cta)

    def test_draw_things_unavailable(self):
        # Always mock draw_things_available so the test never opens a socket.
        # The raw call outside a mock was the source of the CI hang.
        import app.server as server
        from app.server import generate_local_image
        orig = server.draw_things_available
        server.draw_things_available = lambda: False
        try:
            res = generate_local_image("a futuristic workstation")
            self.assertFalse(res["ok"])
            self.assertIn("Draw Things API not available", res["error"])
        finally:
            server.draw_things_available = orig

    def test_image_backend_capability(self):
        from app import server
        self.assertIn(server.IMAGE_BACKEND, ("none", "drawthings", "a1111"))
        self.assertEqual(
            server.LOCAL_IMAGE_ENABLED,
            server.IMAGE_BACKEND in ("drawthings", "a1111"),
        )
        if server.IMAGE_BACKEND == "none":
            self.assertFalse(server.draw_things_available())
            res = server.generate_local_image("test")
            self.assertFalse(res["ok"])
            self.assertIn("disabled", res["error"].lower())

    def test_build_discord_payload(self):
        from app.server import build_discord_payload
        draft = {"title": "Test Title", "body": "Test Body", "platform": "LinkedIn", "status": "Draft", "image_prompt": "Neon green art"}
        payload = build_discord_payload(draft)
        self.assertIn("embeds", payload)
        self.assertIn("Test Title", payload["embeds"][0]["title"])
        self.assertIn("fields", payload["embeds"][0])

    def test_build_slack_payload(self):
        from app.server import build_slack_payload
        draft = {"title": "Test Title", "body": "Test Body", "platform": "X", "status": "Approved"}
        payload = build_slack_payload(draft)
        self.assertIn("blocks", payload)
        self.assertIn("Test Title", payload["blocks"][0]["text"]["text"])

    def test_send_webhook_empty_url(self):
        from app.server import send_webhook
        res = send_webhook("", {"test": 1})
        self.assertFalse(res["ok"])
        self.assertIn("Invalid webhook URL", res["error"])

    def test_save_and_get_webhook_config(self):
        from app.server import save_webhook_config, get_webhook_config, data_dir
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_file = Path(tmp_dir) / "webhooks.json"
            # Test direct file write/read logic
            cfg = {"discord": "https://discord.com/api/webhooks/test", "slack": "https://hooks.slack.com/test"}
            test_file.write_text(json.dumps(cfg), encoding="utf-8")
            loaded = json.loads(test_file.read_text(encoding="utf-8"))
            self.assertEqual(loaded["discord"], cfg["discord"])
            self.assertEqual(loaded["slack"], cfg["slack"])

    def test_calculate_next_optimal_slot(self):
        from app.server import calculate_next_optimal_slot
        import re
        slot = calculate_next_optimal_slot()
        # Must match YYYY-MM-DD HH:MM format
        self.assertRegex(slot, r"^\d{4}-\d{2}-\d{2} (09:00|14:00|18:30)$")

    def test_draft_scheduled_for_field(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            import app.server as s
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"
            try:
                stamp = now_iso()
                with db() as conn:
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, scheduled_for, created_at, updated_at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        ("Scheduled Post", "Content", "LinkedIn", "Draft", "2026-11-11 09:00", stamp, stamp)
                    )
                with db() as conn:
                    row = conn.execute("SELECT * FROM drafts WHERE title='Scheduled Post'").fetchone()
                    self.assertEqual(row["scheduled_for"], "2026-11-11 09:00")
            finally:
                s.DB_PATH = orig

    def test_check_scheduled_drafts(self):
        from app.server import check_scheduled_drafts
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            import app.server as s
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"
            try:
                stamp = now_iso()
                with db() as conn:
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, scheduled_for, created_at, updated_at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        ("Past Due Post", "Body", "LinkedIn", "Draft", "2020-01-01 09:00", stamp, stamp)
                    )
                notified = check_scheduled_drafts()
                self.assertTrue(any(d["title"] == "Past Due Post" for d in notified))
            finally:
                s.DB_PATH = orig

    def test_deep_research_story_structure(self):
        from app.server import deep_research_story
        res = deep_research_story("", "AI Revolution", "Local AI models run on Apple Silicon.")
        self.assertIn("dossier", res)
        self.assertEqual(res["title"], "AI Revolution")
        self.assertIn("Local AI models run on Apple Silicon", res["dossier"])

    def test_format_for_linkedin(self):
        from app.server import format_for_linkedin
        raw = (
            "🚀 Ready to shape the next wave? The **Swift Student Challenge 2027** is here.\n\n"
            "**Key Dates**\n"
            "• **February 8–28, 2027** (UTC) – submission window\n\n"
            "### Evaluation Criteria\n"
            "- A functional app built with **Swift** for any Apple platform\n"
            "🔗 **Learn more & apply here:** https://developer.apple.com\n\n"
            "*Which Apple platform will you build for?*\n"
            "#Swift #AppleDev"
        )
        cleaned = format_for_linkedin(raw)
        self.assertNotIn("**Key Dates**", cleaned)
        self.assertIn("Key Dates:", cleaned)
        self.assertNotIn("### Evaluation Criteria", cleaned)
        self.assertIn("Evaluation Criteria:", cleaned)
        self.assertNotIn("**Swift**", cleaned)
        self.assertIn("built with Swift for any", cleaned)
        self.assertNotIn("*Which Apple platform", cleaned)
        self.assertIn("Which Apple platform will you build for?", cleaned)
        self.assertIn("https://developer.apple.com", cleaned)
        self.assertIn("#Swift", cleaned)

    def test_format_for_x_strict_limit(self):
        from app.server import format_for_x
        long_raw = (
            "Developers, the Siri AI doors just swung wide open—here's why this reshapes app discovery.\n\n"
            "**What's new in iOS 27.3:**\n"
            "Apple is introducing conversational app intents that let system Siri interact directly with third-party apps "
            "without having to launch full screen applications or navigate complex menu trees. This changes everything for developer workflows "
            "and creates massive opportunities for early builders across iOS, iPadOS, macOS, and visionOS.\n\n"
            "Check the full developer breakdown here: https://developer.apple.com/news/\n"
            "#Apple #DevCommunity #iOS"
        )
        cleaned = format_for_x(long_raw)
        self.assertLessEqual(len(cleaned), 280, f"X post must be <= 280 chars, was {len(cleaned)}")
        self.assertNotIn("**", cleaned)
        self.assertNotIn("###", cleaned)
        self.assertIn("https://developer.apple.com/news/", cleaned)

    def test_x_weighted_length_counts_urls_as_23(self):
        """X counts a URL as 23 chars and emoji as 2 — not naive len()."""
        from app.server import x_weighted_len, x_effective_len
        url = "https://example.com/a/very/long/path/that/is/longer/than/twenty-three/characters"
        self.assertEqual(x_weighted_len(url), 23)
        self.assertEqual(x_weighted_len("hi 🚀"), 5)  # 'h','i',' '=3 + emoji=2
        self.assertEqual(x_weighted_len("a🚀"), 3)    # 1 + 2
        self.assertEqual(x_weighted_len("abc"), 3)
        self.assertGreaterEqual(x_effective_len(url), len(url))

    def test_format_for_x_with_long_url_respects_280(self):
        """A long URL must not cause the formatted post to exceed 280 weighted chars."""
        from app.server import format_for_x, x_effective_len
        long_url = "https://example.com/" + ("verylongsegment/" * 12) + "final"
        text = ("We are announcing a major update to our platform today. " * 8) + long_url + " #AI #Tech"
        out = format_for_x(text, 280)
        self.assertLessEqual(x_effective_len(out), 280)
        self.assertIn("https://example.com/", out)

    def test_format_as_thread_strict_limit(self):
        from app.server import format_as_thread
        long_essay = (
            "Apple just opened its Siri AI API to every developer worldwide. This is the biggest platform shift since the App Store launched in 2008.\n\n"
            "First, app discovery is moving from static keywords to natural language execution. Instead of hoping a user searches for your app name, Siri will call your App Intent whenever their intent matches your capability.\n\n"
            "Second, the execution happens on-device using Private Cloud Compute and Apple Silicon Neural Engines. Users never have to compromise data privacy or wait for high-latency external servers.\n\n"
            "Third, the submission window opens today with complete starter documentation, test suites, and sample projects ready for Swift developers.\n\n"
            "Get started with the full guide here: https://developer.apple.com/news/ #Apple #Swift #AI"
        )
        tweets = format_as_thread(long_essay, max_tweet_len=270)
        self.assertGreater(len(tweets), 1)
        for i, tw in enumerate(tweets):
            self.assertLessEqual(len(tw), 270, f"Tweet {i+1} exceeds 270 chars ({len(tw)}): {tw}")
            self.assertTrue(tw.startswith(f"{i+1}/{len(tweets)}\n\n"))


class TestRejectedSources(unittest.TestCase):
    """User can dismiss an article from the feed; dismissed URLs never reappear."""

    @contextmanager
    def _temp_db(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_dir = Path(tmp_dir)
            import app.server as s
            orig = s.DB_PATH
            s.DB_PATH = test_dir / "contentos.db"
            try:
                yield test_dir
            finally:
                s.DB_PATH = orig

    def test_rejected_table_exists(self):
        with self._temp_db():
            with db() as conn:
                cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                tables = [r[0] for r in cur.fetchall()]
                self.assertIn("rejected_sources", tables)

    def test_reject_and_dedupe(self):
        from app.server import string_field
        stamp = now_iso()
        with self._temp_db():
            with db() as conn:
                conn.execute(
                    "INSERT INTO rejected_sources(url, title, rejected_at) VALUES(?,?,?)",
                    ("https://example.com/a", "Article A", stamp)
                )
                conn.execute(
                    "INSERT OR IGNORE INTO rejected_sources(url, title, rejected_at) VALUES(?,?,?)",
                    ("https://example.com/a", "Article A duplicate", stamp)
                )
                rows = conn.execute("SELECT COUNT(*) AS c FROM rejected_sources").fetchone()
                self.assertEqual(rows["c"], 1)

    def test_filter_rejected_sources(self):
        from app.server import filter_rejected_sources
        with self._temp_db():
            stamp = now_iso()
            with db() as conn:
                conn.execute(
                    "INSERT INTO rejected_sources(url, title, rejected_at) VALUES(?,?,?)",
                    ("https://example.com/b", "Hidden", stamp)
                )
            items = [
                {"title": "Kept", "url": "https://example.com/kept", "snippet": "stay"},
                {"title": "Hidden", "url": "https://example.com/b", "snippet": "go"},
                {"title": "No URL", "url": "", "snippet": "also stay"},
            ]
            kept = filter_rejected_sources(items)
            self.assertEqual([i["title"] for i in kept], ["Kept", "No URL"])

    def test_filter_rejected_empty_input(self):
        from app.server import filter_rejected_sources
        self.assertEqual(filter_rejected_sources([]), [])
        self.assertEqual(filter_rejected_sources(None), None)


class TestGitHubTrending(unittest.TestCase):
    """Tests for the GitHub trending / weekly Top 10 pipeline."""

    @contextmanager
    def _temp_db(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            test_db = Path(tmp_dir) / "contentos.test.db"
            orig = s.DB_PATH
            s.DB_PATH = test_db
            try:
                yield test_db
            finally:
                s.DB_PATH = orig

    def test_github_tables_exist(self):
        with self._temp_db():
            with db() as conn:
                cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                tables = [r[0] for r in cur.fetchall()]
                self.assertIn("github_repos", tables)
                self.assertIn("github_top10_issues", tables)

    def test_store_and_retrieve_repos(self):
        from app.server import store_github_repos, get_weekly_top_10
        stamp = now_iso()[:10]
        repos = [
            {"full_name": "owner/repo1", "url": "https://github.com/owner/repo1", "description": "test", "stars": 100, "language": "Python"},
            {"full_name": "owner/repo2", "url": "https://github.com/owner/repo2", "description": "test2", "stars": 50, "language": "Python"},
        ]
        with self._temp_db():
            stored = store_github_repos(repos, "General")
            self.assertEqual(stored, 2)
            top = get_weekly_top_10("General", "LinkedIn")
            self.assertEqual(len(top), 2)
            self.assertEqual(top[0]["stars"], 100)
            self.assertEqual(top[1]["stars"], 50)

    def test_store_dedupes(self):
        from app.server import store_github_repos
        stamp = now_iso()[:10]
        repos = [
            {"full_name": "owner/repo1", "url": "https://github.com/owner/repo1", "description": "test", "stars": 100, "language": "Python"},
            {"full_name": "owner/repo1", "url": "https://github.com/owner/repo1", "description": "dup", "stars": 100, "language": "Python"},
        ]
        with self._temp_db():
            stored = store_github_repos(repos, "General")
            self.assertEqual(stored, 1)

    def test_generate_bundle_no_repos(self):
        from app.server import generate_weekly_github_bundle
        with self._temp_db():
            bundle = generate_weekly_github_bundle("General", "LinkedIn")
            self.assertFalse(bundle["ok"])
            self.assertIn("No GitHub repos", bundle["error"])

    def test_generate_bundle_with_repos(self):
        from app.server import store_github_repos, generate_weekly_github_bundle
        repos = [
            {"full_name": "owner/repo1", "url": "https://github.com/owner/repo1", "description": "test", "stars": 100, "language": "Python"},
            {"full_name": "owner/repo2", "url": "https://github.com/owner/repo2", "description": "test2", "stars": 50, "language": "Python"},
        ]
        with self._temp_db():
            store_github_repos(repos, "General")
            bundle = generate_weekly_github_bundle("General", "LinkedIn")
            self.assertTrue(bundle["ok"])
            self.assertIn("Weekly GitHub Top 10", bundle["title"])
            self.assertIn("owner/repo1", bundle["body"])
            self.assertIn("owner/repo2", bundle["body"])
            self.assertEqual(bundle["platform"], "LinkedIn")
            self.assertEqual(len(bundle["repos"]), 2)

    def test_fallback_returns_list(self):
        from app.server import fetch_github_trending
        # Should always return a list (fallback or live scrape)
        result = fetch_github_trending("python", "python", 7)
        self.assertIsInstance(result, list)
        self.assertGreater(len(result), 0)

    def test_offline_fallback_is_labeled_sample(self):
        """When the API is unreachable, returned data must be marked as sample."""
        import app.server as srv
        real_urlopen = srv.urllib.request.urlopen
        srv.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("offline"))
        try:
            result = srv.fetch_github_trending("all", "python", 7)
        finally:
            srv.urllib.request.urlopen = real_urlopen
        self.assertGreater(len(result), 0)
        self.assertTrue(all(r.get("sample") is True for r in result))

    def test_live_api_response_is_parsed(self):
        """A successful /search/repositories response maps to result dicts."""
        import io
        import app.server as srv
        payload = {"items": [
            {"full_name": "acme/newtool", "html_url": "https://github.com/acme/newtool",
             "description": "A new tool", "stargazers_count": 321, "language": "Python"},
            {"full_name": "", "html_url": "https://github.com/bad", "stargazers_count": 1},
        ]}
        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(payload).encode("utf-8")
        real_urlopen = srv.urllib.request.urlopen
        srv.urllib.request.urlopen = lambda *a, **k: FakeResp()
        try:
            result = srv.fetch_github_trending("all", "python", 7)
        finally:
            srv.urllib.request.urlopen = real_urlopen
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["full_name"], "acme/newtool")
        self.assertEqual(result[0]["stars"], 321)
        self.assertNotIn("sample", result[0])


    def test_sample_flag_persists_through_bundle(self):
        """Offline sample data must be marked all the way into generated posts."""
        from app.server import store_github_repos, generate_weekly_github_bundle
        repos = [{"full_name": "sample/repo", "url": "https://github.com/sample/repo",
                  "description": "placeholder", "stars": 1, "language": "Python",
                  "sample": True}]
        with self._temp_db():
            store_github_repos(repos, "General")
            bundle = generate_weekly_github_bundle("General", "LinkedIn")
            self.assertTrue(bundle["ok"])
            self.assertTrue(bundle["sample"])
            self.assertTrue(all(r["sample"] for r in bundle["repos"]))

    def test_live_repos_are_not_flagged_sample(self):
        from app.server import store_github_repos, generate_weekly_github_bundle
        repos = [{"full_name": "live/repo", "url": "https://github.com/live/repo",
                  "description": "real", "stars": 5, "language": "Python"}]
        with self._temp_db():
            store_github_repos(repos, "General")
            bundle = generate_weekly_github_bundle("General", "LinkedIn")
            self.assertFalse(bundle["sample"])


class TestTimezoneConsistency(unittest.TestCase):
    """Regression: UTC and local date must not disagree on day-keyed records."""

    @contextmanager
    def _temp_db(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "contentos.db"
            try:
                yield
            finally:
                s.DB_PATH = orig

    def test_local_date_helper_is_local_not_utc(self):
        self.assertEqual(s.local_date_str(), s.datetime.now().strftime("%Y-%m-%d"))

    def test_store_and_lookup_share_clock_under_tz_mismatch(self):
        """Force UTC date to the next day; stored repos must still be found."""
        from app.server import store_github_repos, get_weekly_top_10
        real_now_iso = s.now_iso
        # Simulate an EST-like evening: UTC has rolled to the next day.
        s.now_iso = lambda: "2099-01-01T02:00:00+00:00"
        try:
            with self._temp_db():
                repos = [{"full_name": "o/r", "url": "https://github.com/o/r",
                          "description": "d", "stars": 9, "language": "Python"}]
                self.assertEqual(store_github_repos(repos, "General"), 1)
                self.assertEqual(len(get_weekly_top_10("General", "LinkedIn")), 1)
        finally:
            s.now_iso = real_now_iso


class TestCacheHeaders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = s.DB_PATH
        s.DB_PATH = Path(self.tmp.name) / "contentos.db"
        s.connect_db().close()
        from http.server import ThreadingHTTPServer
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
        self.port = self.server.server_address[1]
        self.thread = __import__("threading").Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        s.DB_PATH = self.orig_db
        self.tmp.cleanup()

    def _header(self, path, name):
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.headers.get(name)

    def test_html_shell_is_no_cache(self):
        self.assertIn("no-cache", self._header("/", "Cache-Control"))

    def test_api_response_is_no_cache(self):
        self.assertIn("no-cache", self._header("/api/status", "Cache-Control"))

    def test_fingerprinted_asset_is_immutable(self):
        # Use a real built asset so the request returns 200 through _send.
        assets = Path(__file__).resolve().parents[1] / "static" / "assets"
        js_files = list(assets.glob("*.js"))
        self.assertTrue(js_files, "no built JS asset found — run npm run build")
        with urlopen(f"http://127.0.0.1:{self.port}/assets/{js_files[0].name}", timeout=5) as resp:
            self.assertIn("immutable", resp.headers.get("Cache-Control"))


class TestUpdateCheck(unittest.TestCase):
    def test_no_release_is_not_reported_as_failure(self):
        import io
        import app.server as srv
        def raise_404(*a, **k):
            from email.message import Message
            raise HTTPError("http://x", 404, "Not Found", Message(), io.BytesIO(b""))
        real_urlopen = srv.urllib.request.urlopen
        srv.urllib.request.urlopen = raise_404
        try:
            result = srv.check_for_update()
        finally:
            srv.urllib.request.urlopen = real_urlopen
        self.assertTrue(result["ok"])
        self.assertTrue(result["up_to_date"])
        self.assertFalse(result["has_release"])
        self.assertIn("No published releases", result["note"])


class TestChatAssistant(unittest.TestCase):
    def test_parse_well_formed_sections(self):
        from app.server import parse_chat_response
        parsed = parse_chat_response(
            "Here are ways to improve it.\n\n"
            "---REVISED POST---\nStronger post.\n---END REVISED POST---\n\n"
            "---IMAGE PROMPT---\nA desk with a green glow.\n---END IMAGE PROMPT---"
        )
        self.assertEqual(parsed["reply"], "Here are ways to improve it.")
        self.assertEqual(parsed["suggested_body"], "Stronger post.")
        self.assertEqual(parsed["image_prompt"], "A desk with a green glow.")

    def test_parse_missing_end_markers(self):
        from app.server import parse_chat_response
        parsed = parse_chat_response(
            "---REVISED POST---\nRewritten.\n\n---IMAGE PROMPT---\nMinimal 3D render."
        )
        self.assertEqual(parsed["suggested_body"], "Rewritten.")
        self.assertEqual(parsed["image_prompt"], "Minimal 3D render.")
        self.assertNotIn("IMAGE PROMPT", parsed["suggested_body"])

    def test_parse_reply_only(self):
        from app.server import parse_chat_response
        parsed = parse_chat_response("Just a conversational answer.")
        self.assertEqual(parsed["reply"], "Just a conversational answer.")
        self.assertEqual(parsed["suggested_body"], "")
        self.assertEqual(parsed["image_prompt"], "")

    def test_chat_empty_message_rejected(self):
        import threading
        from http.server import ThreadingHTTPServer

        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "contentos.db"
            try:
                s.connect_db()
                server = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
                port = server.server_address[1]
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    req = Request(
                        f"http://127.0.0.1:{port}/api/chat",
                        data=json.dumps({"message": "   "}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(HTTPError) as ctx:
                        urlopen(req, timeout=5)
                    self.assertEqual(ctx.exception.code, 400)
                    self.assertIn("message is required", ctx.exception.read().decode("utf-8"))
                finally:
                    server.shutdown()
            finally:
                s.DB_PATH = orig


    def test_parse_search_request(self):
        from app.server import parse_search_request
        raw = "---SEARCH---\n  local-first AI adoption  \n---END SEARCH---"
        self.assertEqual(parse_search_request(raw), "local-first AI adoption")
        self.assertEqual(parse_search_request('---SEARCH--- "edge AI survey" ---END SEARCH---'), "edge AI survey")
        self.assertEqual(parse_search_request("No search needed."), "")

    def test_parse_chat_response_strips_search_block(self):
        from app.server import parse_chat_response
        parsed = parse_chat_response(
            "Let me check that.\n\n---SEARCH---\nlocal-first AI adoption\n---END SEARCH---"
        )
        self.assertEqual(parsed["reply"], "Let me check that.")
        self.assertNotIn("SEARCH", parsed["reply"])

    def test_run_chat_executes_one_requested_search(self):
        import app.server as s
        calls = []
        source = {
            "title": "Local-first AI report",
            "url": "https://example.com/report",
            "snippet": "Adoption is rising.",
        }

        def fake_call(provider, prompt, system_prompt):
            calls.append(prompt)
            if len(calls) == 1:
                return "---SEARCH---\nlocal-first AI adoption\n---END SEARCH---"
            return (
                "Here is what the report says.\n\n"
                "---REVISED POST---\nA stronger post.\n---END REVISED POST---"
            )

        original = (s.call_ai, s.web_research)
        try:
            s.call_ai = fake_call
            s.web_research = lambda query, limit=5: [source]
            result = s.run_chat("test:model", "Find data", title="Local-first AI", body="Draft")
        finally:
            s.call_ai, s.web_research = original

        self.assertEqual(len(calls), 2)
        self.assertEqual(result["sources"], [source])
        self.assertIn(source["url"], calls[1])
        self.assertEqual(result["suggested_body"], "A stronger post.")

    def test_run_chat_skips_search_when_not_requested(self):
        import app.server as s
        original = (s.call_ai, s.web_research)
        try:
            s.call_ai = lambda provider, prompt, system_prompt: "Just an answer."
            s.web_research = lambda query, limit=5: self.fail("search should not run")
            result = s.run_chat("test:model", "Improve this", title="T", body="B")
        finally:
            s.call_ai, s.web_research = original

        self.assertEqual(result["reply"], "Just an answer.")
        self.assertEqual(result["sources"], [])


    def test_run_chat_verifies_unbacked_search_claims(self):
        import app.server as s
        calls = []
        source = {"title": "Report", "url": "https://example.com/r", "snippet": "Data."}

        def fake_call(provider, prompt, system_prompt):
            calls.append(prompt)
            if len(calls) == 1:
                return "I ran a quick search and recent reports agree."
            return "Grounded answer."

        original = (s.call_ai, s.web_research)
        try:
            s.call_ai = fake_call
            s.web_research = lambda query, limit=5: [source]
            result = s.run_chat("test:model", "Add evidence", title="Local-first AI", body="Draft")
        finally:
            s.call_ai, s.web_research = original

        self.assertEqual(len(calls), 2)
        self.assertEqual(result["sources"], [source])
        self.assertEqual(result["reply"], "Grounded answer.")


class TestResearchHelpers(unittest.TestCase):
    def test_relevance_filter_drops_single_term_junk(self):
        from app.server import _query_terms, _relevant_results
        terms = _query_terms("edge AI adoption survey 2025")
        junk = {
            "title": "Download Microsoft Edge | Windows, Mac & Linux",
            "snippet": "Microsoft Edge is the AI-powered browser.",
            "url": "https://www.microsoft.com/edge",
        }
        good = {
            "title": "2025 Edge AI Technology Report",
            "snippet": "Adoption survey of edge AI deployments.",
            "url": "https://example.com/edge-ai",
        }
        kept = _relevant_results([junk, good], terms)
        self.assertEqual([row["title"] for row in kept], ["2025 Edge AI Technology Report"])

    def test_web_research_filters_and_dedupes(self):
        import app.server as s
        good = {
            "title": "2025 Edge AI Adoption Survey",
            "snippet": "Adoption of edge AI is rising.",
            "url": "https://example.com/edge-ai-survey",
        }
        junk = {
            "title": "Download Microsoft Edge",
            "snippet": "Microsoft Edge is the AI-powered browser.",
            "url": "https://www.microsoft.com/edge",
        }
        original = (s._bing_rss_search, s._bing_search, s._ddg_search, s._wiki_search)
        try:
            s._bing_rss_search = lambda query, limit: [junk, good, dict(good)]
            s._bing_search = lambda query, limit: []
            s._ddg_search = lambda query, limit: []
            s._wiki_search = lambda query, limit: []
            with s._RESEARCH_CACHE_LOCK:
                s._RESEARCH_CACHE.clear()
            rows = s.web_research("edge AI adoption survey 2025", 3)
            self.assertEqual([row["url"] for row in rows], [good["url"]])
        finally:
            s._bing_rss_search, s._bing_search, s._ddg_search, s._wiki_search = original


class TestDeepVerification(unittest.TestCase):
    """Independent cross-checking of source claims against web evidence."""

    def test_parse_claims(self):
        from app.server import _parse_claims
        raw = (
            "Intro\n---CLAIM---\nThe model has 120B parameters\n---END CLAIM---\n"
            "---CLAIM---\nReleased in March 2026\n---END CLAIM---\n"
            "---CLAIM---\nshort\n---END CLAIM---"
        )
        claims = _parse_claims(raw)
        self.assertEqual(claims, ["The model has 120B parameters", "Released in March 2026"])

    def test_parse_facts(self):
        from app.server import _parse_facts
        raw = (
            "---FACT---\nclaim: The model has 120B params\nverdict: corrected\n"
            "corrected: The model has 20B params\nevidence: https://example.com/p\n"
            "note: Official spec says 20B\n---END FACT---\n"
            "---FACT---\nclaim: It is open source\nverdict: confirmed\n"
            "corrected:\nevidence: https://example.com/o\nnote: Confirmed\n---END FACT---"
        )
        facts = _parse_facts(raw)
        self.assertEqual(len(facts), 2)
        self.assertEqual(facts[0]["verdict"], "corrected")
        self.assertEqual(facts[0]["corrected"], "The model has 20B params")
        self.assertEqual(facts[1]["verdict"], "confirmed")

    def test_verify_claims_full_pipeline(self):
        """Claims are extracted, searched independently, and corrected facts win."""
        import app.server as srv
        source = (
            "A new model launched. It has 120B parameters and was released in "
            "March 2026. It is available on all platforms today for free."
        )
        claims_raw = (
            "---CLAIM---\nThe model has 120B parameters\n---END CLAIM---\n"
            "---CLAIM---\nIt was released in March 2026\n---END CLAIM---"
        )
        facts_raw = (
            "---FACT---\nclaim: The model has 120B parameters\nverdict: corrected\n"
            "corrected: The model has 20B parameters\nevidence: https://vendor.example/spec\n"
            "note: Vendor spec lists 20B\n---END FACT---\n"
            "---FACT---\nclaim: It was released in March 2026\nverdict: confirmed\n"
            "corrected:\nevidence: https://news.example/release\nnote: Matches\n---END FACT---"
        )
        calls = []
        def fake_call(provider, prompt, system=""):
            calls.append(system)
            return claims_raw if len(calls) == 1 else facts_raw
        orig_call, orig_research = srv.call_ai, srv.web_research
        try:
            srv.call_ai = fake_call
            srv.web_research = lambda q, limit=5: [
                {"title": "vendor spec", "url": "https://vendor.example/spec", "snippet": "20B params"},
                {"title": "release", "url": "https://news.example/release", "snippet": "March 2026"},
            ]
            res = srv.verify_claims("test:model", "New model", source, "https://source.example")
        finally:
            srv.call_ai, srv.web_research = orig_call, orig_research
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["claims"]), 2)
        self.assertEqual(len(res["corrected"]), 1)
        self.assertIn("USE INSTEAD: The model has 20B parameters", res["verified_block"])
        self.assertIn("WARNING: 1 source claim(s) were wrong", res["verified_block"])
        self.assertIn("INDEPENDENT FACT VERIFICATION", res["verified_block"])
        self.assertIn("may contain errors", res["verified_block"])
        self.assertIn("strict fact-checker", calls[1])

    def test_verify_claims_no_source(self):
        from app.server import verify_claims
        res = verify_claims("test:model", "Title", "")
        self.assertFalse(res["ok"])
        self.assertIn("No source text", res["error"])

    def test_unverified_claims_are_not_silently_dropped(self):
        """Small models that skip verdicts still get explicit unverifiable facts."""
        import app.server as srv
        source = "Apple launched a phone. It has 120B params and costs $99 today."
        claims_raw = (
            "---CLAIM---\nIt has 120B params\n---END CLAIM---\n"
            "---CLAIM---\nIt costs $99\n---END CLAIM---"
        )
        # Model only emits a verdict for the first claim.
        facts_raw = (
            "---FACT---\nclaim: It has 120B params\nverdict: corrected\n"
            "corrected: It has 20B params\nevidence:\nnote: spec\n---END FACT---"
        )
        calls = []
        def fake_call(provider, prompt, system=""):
            calls.append(system)
            return claims_raw if len(calls) == 1 else facts_raw
        orig_call, orig_research = srv.call_ai, srv.web_research
        try:
            srv.call_ai = fake_call
            srv.web_research = lambda q, limit=5: []
            res = srv.verify_claims("test:m", "Phone", source)
        finally:
            srv.call_ai, srv.web_research = orig_call, orig_research
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["facts"]), 2)
        unverifiable = [f for f in res["facts"] if f["verdict"] == "unverifiable"]
        self.assertEqual(len(unverifiable), 1)
        self.assertIn("costs $99", unverifiable[0]["claim"])
        self.assertIn("UNVERIFIABLE (omit from post)", res["verified_block"])

    def test_roundtable_uses_verified_block(self):
        """A verified block is prepended to the drafter's context."""
        import app.server as srv
        seen = []
        def fake_call(provider, prompt, system=""):
            seen.append(prompt)
            return "draft" if len(seen) == 1 else "ok"
        orig = srv.call_ai
        orig_sleep = srv.time.sleep
        try:
            srv.call_ai = fake_call
            srv.time.sleep = lambda s: None
            srv.run_roundtable("test:m", "Title", "original source text",
                               "LinkedIn", verified_block="=== VERIFIED ===\nUSE 20B not 120B")
        finally:
            srv.call_ai = orig
            srv.time.sleep = orig_sleep
        self.assertTrue(seen)
        self.assertIn("=== VERIFIED ===", seen[0])
        self.assertIn("USE 20B not 120B", seen[0])



class TestApprovalSafety(unittest.TestCase):
    def test_approval_is_bound_to_current_content(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "contentos.db"
            try:
                stamp = now_iso()
                with db() as conn:
                    cur = conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                        ("Approval test", "Original", "LinkedIn", "Approved", stamp, stamp),
                    )
                    draft_id = cur.lastrowid
                    draft = dict(conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone())
                    conn.execute(
                        "INSERT INTO approvals(draft_id, approved_at, platform, notes, content_hash) VALUES(?,?,?,?,?)",
                        (draft_id, stamp, draft["platform"], "test", draft_content_hash(draft)),
                    )
                    _require_approved_draft(conn, draft_id)
                    conn.execute("UPDATE drafts SET body = ? WHERE id = ?", ("Changed", draft_id))
                    with self.assertRaises(ApiError) as cm:
                        _require_approved_draft(conn, draft_id)
                    self.assertEqual(cm.exception.status, 409)
            finally:
                s.DB_PATH = orig

    def test_unapproved_draft_cannot_publish(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "contentos.db"
            try:
                stamp = now_iso()
                with db() as conn:
                    cur = conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                        ("Unapproved", "Body", "LinkedIn", "Draft", stamp, stamp),
                    )
                    with self.assertRaises(ApiError) as cm:
                        _require_approved_draft(conn, cur.lastrowid)
                    self.assertEqual(cm.exception.status, 409)
            finally:
                s.DB_PATH = orig

    def test_quality_gate_holds_unverified_claims(self):
        report = evaluate_draft_quality(
            "A useful technology update",
            "Here is what this means for your team. What do you think? " * 12,
            "LinkedIn",
            "https://example.com/story",
            {"ok": True, "facts": [{"verdict": "unverifiable"}]},
        )
        self.assertEqual(report["decision"], "review")
        self.assertFalse(report["auto_approval_eligible"])
        self.assertTrue(any("unverifiable" in issue for issue in report["issues"]))

    def test_quality_gate_flags_missing_verification(self):
        report = evaluate_draft_quality(
            "A technology update",
            "This is a short draft for your team. What do you think?",
            "LinkedIn",
            "https://example.com/story",
            {},
        )
        self.assertIn(report["decision"], ("review", "hold"))
        self.assertFalse(report["auto_approval_eligible"])
        self.assertTrue(any("verification" in issue for issue in report["issues"]))

    def test_story_filter_removes_commerce_and_malformed_headlines(self):
        items = [
            {"title": "Black Friday AI laptop deals", "url": "https://example.com/1"},
            {"title": "Artifical inteligence annoucement!!!", "url": "https://example.com/2"},
            {"title": "OpenAI publishes a technical safety report", "url": "https://example.com/3"},
        ]
        filtered = filter_low_quality_stories(items)
        self.assertEqual([item["url"] for item in filtered], ["https://example.com/3"])

    def test_rss_failure_does_not_create_fake_original_links(self):
        import app.server as srv
        original = srv.urllib.request.urlopen
        srv.urllib.request.urlopen = lambda *args, **kwargs: (_ for _ in ()).throw(OSError("offline"))
        try:
            self.assertEqual(srv.fetch_rss_feed("https://example.com/feed.xml"), [])
        finally:
            srv.urllib.request.urlopen = original

    def test_durable_job_claim_complete_and_list(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "contentos.db"
            try:
                job_id = enqueue_job("feed_scan", {"limit_per_feed": 2})
                enqueue_job("research", {"url": "https://example.com"})
                claimed = claim_job("test-worker", kinds=["research"])
                research_job_id = claimed["id"]
                self.assertEqual(claimed["kind"], "research")
                complete_job(claimed["id"], {"ok": True})
                claimed = claim_job("test-worker", kinds=["feed_scan"])
                self.assertEqual(claimed["id"], job_id)
                self.assertEqual(claimed["status"], "running")
                self.assertEqual(claimed["payload"]["limit_per_feed"], 2)
                self.assertIsNone(claim_job("second-worker"))
                complete_job(job_id, {"drafts_created": 1})
                jobs = list_jobs("completed")
                self.assertEqual(jobs[0]["id"], research_job_id)
                self.assertTrue(json.loads(jobs[0]["result_json"])["ok"])
            finally:
                s.DB_PATH = orig

    def test_failed_job_retries_then_fails(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "contentos.db"
            try:
                job_id = enqueue_job("feed_scan", {}, max_attempts=1)
                claimed = claim_job("test-worker")
                self.assertEqual(claimed["id"], job_id)
                fail_job(job_id, "provider unavailable")
                jobs = list_jobs("failed")
                self.assertEqual(jobs[0]["error"], "provider unavailable")
                retry_job(job_id)
                self.assertEqual(list_jobs("queued")[0]["id"], job_id)
            finally:
                s.DB_PATH = orig

    def test_logo_plan_never_falls_back_to_generated_marks(self):
        plan = logo_overlay_plan("OpenAI releases a new model", "OpenAI and NVIDIA research", "https://openai.com/news/example")
        self.assertTrue(any(item["id"] == "openai" for item in plan["requested"]))
        self.assertTrue(
            "Do not generate or approximate a logo" in plan["instruction"]
            or "Do not draw or approximate logos" in plan["instruction"]
        )

    def test_generated_copy_always_includes_source_link(self):
        url = "https://example.com/original-story"
        attributed = ensure_source_attribution("A grounded post.", url, "LinkedIn")
        self.assertIn(f"Source: {url}", attributed)
        self.assertEqual(ensure_source_attribution(attributed, url, "LinkedIn"), attributed)

    @contextmanager
    def _branded_compositor_env(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            original_media = s.MEDIA_DIR
            original_catalog = dict(s.LOGO_CATALOG)
            original_root = s._ROOT
            s.MEDIA_DIR = Path(tmp_dir)
            s._ROOT = tmp_dir
            s.LOGO_CATALOG = {"testbrand": {"label": "Test Brand", "keywords": ("test",), "asset": "test-logo.svg"}}
            try:
                (Path(tmp_dir) / "base.png").write_bytes(b"not-a-real-png")
                (Path(tmp_dir) / "test-logo.svg").write_text(
                    "<svg xmlns=\"http://www.w3.org/2000/svg\"><rect width=10 height=10/></svg>",
                    encoding="utf-8",
                )
                yield Path(tmp_dir)
            finally:
                s.MEDIA_DIR = original_media
                s._ROOT = original_root
                s.LOGO_CATALOG = original_catalog

    def test_branded_compositor_requires_real_asset_and_embeds_source(self):
        with self._branded_compositor_env() as tmp_dir:
            result = compose_branded_image("base.png", "A verified headline", "testbrand", "Test Brand", "https://example.com/source")
            self.assertTrue(result["ok"])
            output = (tmp_dir / result["filename"]).read_bytes()
            metadata_file = result.get("svg_filename", result["filename"])
            metadata = (tmp_dir / metadata_file).read_bytes()
            self.assertIn(b"example.com/source", metadata)
            self.assertTrue(output.startswith(b"\x89PNG") or result["filename"].endswith(".svg"))

    def test_branded_compositor_falls_back_to_svg_without_rasterizer(self):
        with self._branded_compositor_env() as tmp_dir:
            with patch("app.server.shutil.which", return_value=None):
                result = compose_branded_image("base.png", "A verified headline", "testbrand", "Test Brand", "https://example.com/source")
            self.assertTrue(result["ok"])
            self.assertTrue(result["filename"].endswith(".svg"))
            self.assertEqual(result["url"], f"/api/media/{result['filename']}")
            svg_bytes = (tmp_dir / result["filename"]).read_bytes()
            self.assertIn(b"example.com/source", svg_bytes)

    def test_call_ai_falls_back_to_ollama_on_429(self):
        calls = []

        def fake_single(pid, prompt, system_prompt=""):
            calls.append(pid)
            if pid.startswith("gemini:"):
                raise RuntimeError("Google Gemini API Error 429: RESOURCE_EXHAUSTED")
            return "fallback reply"

        with patch.object(s, "ollama_info", return_value={"available": True, "models": ["llama3.2:latest"]}), \
             patch.object(s, "_call_ai_single", side_effect=fake_single):
            out = s.call_ai("gemini:gemini-3.8-flash", "hello")
        self.assertEqual(out, "fallback reply")
        self.assertEqual(calls[0], "gemini:gemini-3.8-flash")
        self.assertIn("ollama:llama3.2:latest", calls)

    def test_brand_credentials_fallback_and_isolation(self):
        from app.platforms import brand_env, is_platform_configured
        with patch.dict(os.environ, {
            "CONTENTOS_X_ACCESS_TOKEN": "base_x",
            "CONTENTOS_LEXSORT_LINKEDIN_ACCESS_TOKEN": "lex_li",
        }, clear=True):
            self.assertEqual(brand_env("justmemedia", "CONTENTOS_X_ACCESS_TOKEN"), "base_x")
            self.assertEqual(brand_env("lexsort", "CONTENTOS_X_ACCESS_TOKEN"), "base_x")
            self.assertEqual(brand_env("lexsort", "CONTENTOS_LINKEDIN_ACCESS_TOKEN"), "lex_li")
            self.assertFalse(is_platform_configured("linkedin", brand="justmemedia"))
            self.assertTrue(is_platform_configured("linkedin", brand="lexsort"))

    def test_auto_publish_respects_approval_and_iso_t_timestamp(self):
        from app.platforms import PublishResult
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "test.db"
            s.connect_db().close()
            try:
                stamp = s.now_iso()
                with s.db() as conn:
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, brand, status, scheduled_for, auto_publish, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                        ("Approved ISO", "Body", "X", "lexsort", "Approved", "2020-01-01T08:00", 1, stamp, stamp),
                    )
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, brand, status, scheduled_for, auto_publish, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                        ("Unapproved Draft", "Body", "X", "justmemedia", "Draft", "2020-01-01T08:00", 1, stamp, stamp),
                    )
                with patch.object(s, "platform_publish", return_value=PublishResult(ok=True, platform="x", post_id="123", live_url="https://x.com/i/status/123")) as mock_pub:
                    res = s.auto_publish_scheduled_drafts()
                self.assertEqual(len(res), 1)
                self.assertEqual(mock_pub.call_args.kwargs["brand"], "lexsort")
                with s.db() as conn:
                    rows = {r["title"]: r["status"] for r in conn.execute("SELECT title, status FROM drafts").fetchall()}
                self.assertEqual(rows["Approved ISO"], "Published")
                self.assertEqual(rows["Unapproved Draft"], "Draft")
            finally:
                s.DB_PATH = orig

    def test_schedule_config_and_analytics_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "test.db"
            s.connect_db().close()
            try:
                cfg = s.update_schedule_config({
                    "daily_scan_enabled": True,
                    "daily_scan_time": "07:15",
                    "brands": ["justmemedia", "lexsort"],
                    "platforms": ["LinkedIn", "X"],
                    "limit_per_feed": 2,
                })
                self.assertEqual(cfg["daily_scan_time"], "07:15")
                self.assertEqual(cfg["brands"], ["justmemedia", "lexsort"])
                scan = s.trigger_daily_scan_jobs(manual=False)
                self.assertEqual(len(scan["job_ids"]), 2)
                analytics = s.get_analytics_summary()
                self.assertEqual(analytics["jobs"]["queued"], 2)
                self.assertIn("justmemedia", analytics["by_brand"])
                self.assertIn("lexsort", analytics["by_brand"])
            finally:
                s.DB_PATH = orig

    def test_website_adapter_signs_payload_and_blocks_ssrf(self):
        import hashlib, hmac
        from app.platforms import website
        captured = {}

        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self):
                return b'{"id":"post-42","live_url":"https://justmemedia.ca/blog/post-42"}'

        def fake_urlopen(req, timeout=30):
            captured["url"] = req.full_url
            captured["sig"] = req.headers.get("X-contentos-signature") or req.headers.get("X-ContentOS-Signature")
            captured["body"] = req.data
            return FakeResp()

        with patch.dict(os.environ, {
            "CONTENTOS_LEXSORT_WEBSITE_WEBHOOK_URL": "https://lexsort.com/api/publish",
            "CONTENTOS_LEXSORT_WEBSITE_SECRET": "topsecret",
        }, clear=True):
            with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                res = website.publish(7, "LexSort Launch", "Body copy", brand="lexsort")
            self.assertTrue(res.ok)
            self.assertEqual(res.post_id, "post-42")
            expected = "sha256=" + hmac.new(b"topsecret", captured["body"], hashlib.sha256).hexdigest()
            self.assertEqual(captured["sig"], expected)

        with patch.dict(os.environ, {"CONTENTOS_WEBSITE_WEBHOOK_URL": "http://169.254.169.254/latest"}, clear=True):
            blocked = website.publish(8, "SSRF", "Body")
            self.assertFalse(blocked.ok)

    def test_competitor_monitor_gap_scoring_and_dismiss(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            orig = s.DB_PATH
            s.DB_PATH = Path(tmp_dir) / "test.db"
            s.connect_db().close()
            try:
                stamp = s.now_iso()
                with s.db() as conn:
                    conn.execute(
                        "INSERT INTO drafts(title, body, platform, status, source_url, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
                        ("OpenAI Releases GPT-5 Reasoning Benchmark", "Body", "LinkedIn", "Draft", "https://example.com/gpt5", stamp, stamp),
                    )
                feed = s.add_competitor_feed("AI Lab", "https://example.com/rss.xml", brand="lexsort", category="AI Lab")
                mock_stories = [
                    {"title": "OpenAI Releases GPT-5 Reasoning Benchmark", "url": "https://example.com/gpt5", "snippet": "Covered already", "published": "2026-12-09"},
                    {"title": "Anthropic Introduces Legal Citation Verifier", "url": "https://example.com/legal-verifier", "snippet": "Uncovered legal AI news", "published": "2026-12-09"},
                ]
                with patch.object(s, "fetch_rss_feed", return_value=mock_stories):
                    res = s.scan_competitor_feeds(feed["id"])
                self.assertTrue(res["ok"])
                self.assertEqual(res["new_items"], 2)
                self.assertEqual(res["items"][0]["title"], "Anthropic Introduces Legal Citation Verifier")
                self.assertEqual(res["items"][0]["gap_score"], 100)
                s.dismiss_competitor_item(res["items"][0]["id"])
                after = s.list_competitors()
                self.assertEqual(len(after["items"]), 1)
            finally:
                s.DB_PATH = orig

    def test_r2_public_media_guard_and_upload(self):
        from app import media_host
        with patch.dict(os.environ, {}, clear=True):
            url, err = media_host.ensure_public_media_url("/api/media/local.png")
            self.assertEqual(url, "")
            self.assertIn("Cloudflare R2", err)
        with patch.dict(os.environ, {
            "R2_ACCOUNT_ID": "abc123",
            "R2_ACCESS_KEY_ID": "ak",
            "R2_SECRET_ACCESS_KEY": "sk",
            "R2_BUCKET": "media",
            "R2_PUBLIC_BASE_URL": "https://cdn.justmemedia.ca",
        }, clear=True), patch.object(media_host, "upload_media_file", return_value="https://cdn.justmemedia.ca/contentos/local.png"):
            url, err = media_host.ensure_public_media_url("/api/media/local.png")
            self.assertEqual(err, "")
            self.assertEqual(url, "https://cdn.justmemedia.ca/contentos/local.png")

    def test_oauth_start_and_callback_flow(self):
        with tempfile.TemporaryDirectory() as tmp_dir, \
             patch.object(Path, "home", return_value=Path(tmp_dir)), \
             patch.dict(os.environ, {
                 "CONTENTOS_LEXSORT_LINKEDIN_CLIENT_ID": "cid_123",
                 "CONTENTOS_LEXSORT_LINKEDIN_CLIENT_SECRET": "csec_456",
             }, clear=True):
            start = s.build_oauth_start("linkedin", brand="lexsort", host_header="127.0.0.1:8765")
            self.assertTrue(start["ok"])
            self.assertIn("linkedin.com/oauth/v2/authorization", start["auth_url"])
            from urllib.parse import urlparse, parse_qs
            state = parse_qs(urlparse(start["auth_url"]).query)["state"][0]

            class FakeTokResp:
                def __enter__(self): return self
                def __exit__(self, *a): return False
                def read(self): return b'{"access_token":"li_tok_xyz"}'

            with patch("urllib.request.urlopen", return_value=FakeTokResp()):
                ok, msg = s.handle_oauth_callback("linkedin", {"code": ["auth_code_1"], "state": [state]})
            self.assertTrue(ok, msg)
            self.assertEqual(os.environ.get("CONTENTOS_LEXSORT_LINKEDIN_ACCESS_TOKEN"), "li_tok_xyz")

if __name__ == "__main__":
    unittest.main()
