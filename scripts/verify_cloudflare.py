#!/usr/bin/env python3
"""Check one Word Garden canary or live site against locally built artifacts."""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit

from verify import SITE_KEYS


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never mistake a redirect back to Merah for a working Cloudflare site.
        return None


def fetch(base: str, path: str, allowed_types: set[str], expected_status: int = 200, noindex: bool | None = None) -> bytes:
    opener = urllib.request.build_opener(NoRedirect())
    # Cloudflare's workers.dev integrity check rejects some default library agents.
    # Identify this automated verifier truthfully; do not impersonate a browser.
    request = urllib.request.Request(
        base.rstrip("/") + path,
        headers={"Cache-Control": "no-cache", "User-Agent": "WordGarden-Deployment-Check/1.0 (+https://github.com/solresol/word-garden)"},
    )
    try:
        response = opener.open(request, timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code != expected_status:
            raise ValueError(f"{path}: expected HTTP {expected_status}, got HTTP {exc.code}") from exc
        response = exc
    with response:
        if response.status != expected_status:
            raise ValueError(f"{path}: expected status {expected_status}, got {response.status}")
        media_type = response.headers.get_content_type()
        if media_type not in allowed_types:
            raise ValueError(f"{path}: expected one of {allowed_types}, got {media_type}")
        if noindex is not None:
            prevented = "noindex" in response.headers.get("X-Robots-Tag", "").lower()
            if noindex != prevented:
                raise ValueError(f"{path}: expected {'non-indexable canary' if noindex else 'indexable production'} headers")
        return response.read()


# Cloudflare's existing zone-level Web Analytics option injects one beacon into
# HTML responses at the public custom hostname. Accept only this exact provider
# transform and only immediately before the closing body; do not ignore other
# differences or weaken the byte-exact verification of non-HTML assets.
CLOUDFLARE_BEACON = re.compile(
    rb'<script type="module" src="https://static\.cloudflareinsights\.com/beacon\.min\.js/[A-Za-z0-9]+" '
    rb'integrity="sha512-[A-Za-z0-9+/=]+" data-cf-beacon=\'[^\'\r\n]+\' '
    rb'crossorigin="anonymous"></script>\n(?=</body>)'
)


def compare_asset(remote: bytes, local: bytes, *, public_html: bool = False) -> bool:
    if remote == local:
        return True
    if not public_html:
        return False
    normalized, count = CLOUDFLARE_BEACON.subn(b"", remote)
    return count == 1 and normalized == local


def check_site(site: Path, base: str, canary: bool = False) -> int:
    target = urlsplit(base)
    if target.scheme != "https" and not (target.scheme == "http" and target.hostname in {"localhost", "127.0.0.1"}):
        raise ValueError("Require HTTPS (or localhost for local smoke testing)")
    if not target.hostname or target.username or target.password or target.path not in {"", "/"} or target.query or target.fragment:
        raise ValueError("Base URL must be an origin only")
    build = json.loads((site / "build.json").read_text())
    today = json.loads((site / "api/today.json").read_text())
    rev = build["revision"][:12]
    is_production_hostname = not canary and target.hostname == f"{build['site']}.symmachus.org"
    entries = [
        ("/", "index.html", {"text/html"}),
        ("/archive/", "archive/index.html", {"text/html"}),
        ("/about/", "about/index.html", {"text/html"}),
        ("/rootle/", "rootle/index.html", {"text/html"}),
        ("/build.json", "build.json", {"application/json"}),
        ("/api/today.json", "api/today.json", {"application/json"}),
        ("/feed.xml", "feed.xml", {"application/rss+xml"}),
        ("/feed.json", "feed.json", {"application/json"}),
        ("/sitemap.xml", "sitemap.xml", {"application/xml"}),
        (f"/assets/favicon.svg?v={rev}", "assets/favicon.svg", {"image/svg+xml"}),
        (f"/assets/site.css?v={rev}", "assets/site.css", {"text/css"}),
        (f"/assets/rootle.js?v={rev}", "assets/rootle.js", {"application/javascript", "text/javascript"}),
        (f"/assets/rootle-engine.js?v={rev}", "assets/rootle-engine.js", {"application/javascript", "text/javascript"}),
    ]
    # Current archived word, every current PIE graph, and Solresol game data must work.
    archive = urlsplit(today["url"]).path
    entries.append((archive, unquote(archive.strip("/")) + "/index.html", {"text/html"}))
    for graph in sorted((site / "graphs").glob("*.svg")):
        entries.append((f"/graphs/{graph.name}?v={rev}", f"graphs/{graph.name}", {"image/svg+xml"}))
    if build["site"] == "solresol":
        entries.extend([
            (f"/assets/solresol.js?v={rev}", "assets/solresol.js", {"application/javascript", "text/javascript"}),
            ("/api/solresol-lexicon.json", "api/solresol-lexicon.json", {"application/json"}),
        ])
    for request_path, file_path, mime in entries:
        remote = fetch(base, request_path, mime, noindex=canary)
        local = (site / file_path).read_bytes()
        if not compare_asset(remote, local, public_html=(is_production_hostname and mime == {"text/html"})):
            raise ValueError(f"{request_path}: SHA-256 differs from the local build {build['revision']}")
    missing = fetch(base, "/__word_garden_canary_missing__", {"text/html"}, expected_status=404, noindex=canary)
    if not compare_asset(missing, (site / "404.html").read_bytes(), public_html=is_production_hostname):
        raise ValueError("404 did not return the generated custom error page")
    print(f"{build['site']}: {len(entries) + 1} exact responses verified (allowing only the known Cloudflare HTML beacon for custom domains); revision {build['revision']}, built {build['built_for']}, word {today['headword']} ({today['published']})")
    return len(entries) + 1


def may_be_propagating(error: ValueError) -> bool:
    message = str(error)
    return any(fragment in message for fragment in (
        "SHA-256 differs from the local build", "expected indexable production headers",
        "expected non-indexable canary headers", "404 did not return the generated custom error page",
    ))


def check_with_propagation_window(site: Path, base: str, canary: bool, wait_seconds: int) -> int:
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            return check_site(site, base, canary)
        except ValueError as error:
            # Do not retry denied requests, bad MIME types, network failures or other unexpected errors.
            if not may_be_propagating(error) or time.monotonic() >= deadline:
                raise
            print(f"Waiting for version propagation: {error}", flush=True)
            time.sleep(min(10, max(0, deadline - time.monotonic())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site", choices=SITE_KEYS)
    parser.add_argument("base_url")
    parser.add_argument("--dist", type=Path, default=Path(__file__).resolve().parents[1] / "dist")
    parser.add_argument("--canary", action="store_true", help="require noindex response headers")
    parser.add_argument("--wait-seconds", type=int, default=0, choices=range(0, 121), metavar="0-120", help="bounded retry for stale version or headers only")
    args = parser.parse_args()
    check_with_propagation_window(args.dist / args.site, args.base_url, args.canary, args.wait_seconds)
