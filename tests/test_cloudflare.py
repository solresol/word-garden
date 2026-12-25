"""Tests for the non-production Cloudflare build preparation."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build
import prepare_cloudflare
import verify_cloudflare


class CloudflarePreparationTests(unittest.TestCase):
    def test_four_small_static_isolated_canaries(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = Path(directory) / "dist"
            build.build(dist, date(2026, 12, 25))
            results = prepare_cloudflare.prepare(dist)
            self.assertEqual(set(results), set(build.SITE_KEYS))
            for site, result in results.items():
                with self.subTest(site=site):
                    config = json.loads((ROOT / "infra/cloudflare" / f"{site}.json").read_text())
                    self.assertTrue(config["workers_dev"])
                    self.assertNotIn("routes", config)
                    self.assertNotIn("main", config)
                    self.assertEqual(config["assets"]["not_found_handling"], "404-page")
                    self.assertLessEqual(result["files"], prepare_cloudflare.FREE_FILE_LIMIT)
                    self.assertLessEqual(result["largest_asset_bytes"], prepare_cloudflare.FREE_ASSET_LIMIT)
                    self.assertIn("noindex", (dist / site / "_headers").read_text())
                    self.assertEqual(result["build"]["site"], site)

    def test_production_configs_keep_dashboard_routes_and_disable_alternate_urls(self):
        prepare_cloudflare.validate_production_configs()
        for site in build.SITE_KEYS:
            config = json.loads((ROOT / "infra/cloudflare/production" / f"{site}.json").read_text())
            self.assertFalse(config["workers_dev"])
            self.assertFalse(config["preview_urls"])
            self.assertNotIn("routes", config)
            self.assertNotIn("route", config)

    def test_production_headers_keep_mime_without_noindex(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = Path(directory) / "dist"
            build.build(dist, date(2026, 12, 25))
            prepare_cloudflare.prepare(dist, production=True)
            for key in build.SITE_KEYS:
                headers = (dist / key / "_headers").read_text()
                self.assertNotIn("noindex", headers)
                self.assertIn("Content-Type: application/rss+xml", headers)
                self.assertIn("X-Content-Type-Options: nosniff", headers)

    def test_public_html_allows_only_known_cloudflare_analytics_transform(self):
        local = b"<body>test</body>"
        beacon = (b'<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js/v123" '
                  b'integrity="sha512-ABC+xyz=" data-cf-beacon=\'{"version":"example"}\' '
                  b'crossorigin="anonymous"></script>\n')
        remote = local.replace(b"</body>", beacon + b"</body>")
        self.assertTrue(verify_cloudflare.compare_asset(remote, local, public_html=True))
        self.assertFalse(verify_cloudflare.compare_asset(remote, local))
        self.assertFalse(verify_cloudflare.compare_asset(remote.replace(b"test", b"changed"), local, public_html=True))
        self.assertFalse(verify_cloudflare.compare_asset(remote.replace(b"cloudflareinsights.com", b"unexpected.example"), local, public_html=True))

    def test_propagation_retry_is_narrow(self):
        self.assertTrue(verify_cloudflare.may_be_propagating(ValueError("/archive/: SHA-256 differs from the local build abc")))
        self.assertTrue(verify_cloudflare.may_be_propagating(ValueError("/graphs/a.svg: expected indexable production headers")))
        for message in ("/: expected HTTP 200, got HTTP 403", "/: expected HTTP 200, got HTTP 401", "/feed.xml: expected application/rss+xml, got text/html"):
            self.assertFalse(verify_cloudflare.may_be_propagating(ValueError(message)))

    def test_hidden_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = Path(directory) / "dist"
            build.build(dist, date(2026, 12, 25))
            # Synthetic filename only; no real secrets are created.
            (dist / "pie" / ".unwanted").touch()
            with self.assertRaisesRegex(ValueError, "unexpected hidden file"):
                prepare_cloudflare.prepare(dist)


if __name__ == "__main__":
    unittest.main()
