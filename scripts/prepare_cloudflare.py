#!/usr/bin/env python3
"""Prepare a verified, static-only Word Garden build for Workers canaries."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from verify import SITE_KEYS, verify

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "infra" / "cloudflare"
FREE_FILE_LIMIT = 20_000
FREE_ASSET_LIMIT = 25 * 1024 * 1024


def validate_production_configs() -> None:
    """Check exact immutable Workers and leave routes under dashboard control."""
    for key in SITE_KEYS:
        canary = json.loads((CONFIG_DIR / f"{key}.json").read_text())
        expected = dict(canary)
        expected["workers_dev"] = False
        expected["assets"] = dict(canary["assets"], directory=f"../../../dist/{key}")
        production = json.loads((CONFIG_DIR / "production" / f"{key}.json").read_text())
        if production != expected or "route" in production or "routes" in production:
            raise ValueError(f"{key}: unexpected production configuration or route")


def prepare(dist: Path, *, production: bool = False) -> dict:
    errors = verify(dist)
    if errors:
        raise ValueError("\n".join(errors))
    stats = {}
    for key in SITE_KEYS:
        site = dist / key
        config = json.loads((CONFIG_DIR / f"{key}.json").read_text())
        if config != {
            "name": f"word-garden-{key}-canary",
            "compatibility_date": "2026-11-01",
            "workers_dev": True,
            "preview_urls": False,
            "assets": {
                "directory": f"../../dist/{key}",
                "html_handling": "auto-trailing-slash",
                "not_found_handling": "404-page",
            },
        }:
            raise ValueError(f"{key}: unexpectedly unsafe canary configuration")
        # Only the generated, verified tree is uploaded. Never copy repository root or secrets.
        for path in site.rglob("*"):
            if path.is_symlink() or any(part.startswith(".") for part in path.relative_to(site).parts):
                raise ValueError(f"{key}: unexpected hidden file or symlink {path}")
        headers = (CONFIG_DIR / ("production.headers" if production else "canary.headers")).read_text(encoding="utf-8")
        (site / "_headers").write_text(headers, encoding="utf-8")
        # Do not include Cloudflare's control file as a served asset in the limit calculation.
        files = [p for p in site.rglob("*") if p.is_file() and p.name != "_headers"]
        sizes = [p.stat().st_size for p in files]
        if len(files) > FREE_FILE_LIMIT or max(sizes, default=0) > FREE_ASSET_LIMIT:
            raise ValueError(f"{key}: exceeds the Workers Free static asset limits")
        build_info = json.loads((site / "build.json").read_text())
        current = json.loads((site / "api/today.json").read_text())
        stats[key] = {
            "files": len(files),
            "total_bytes": sum(sizes),
            "largest_asset_bytes": max(sizes, default=0),
            "build": build_info,
            "published": current["published"],
            "headword": current["headword"],
            "feed_sha256": hashlib.sha256((site / "feed.xml").read_bytes()).hexdigest(),
        }
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dist", type=Path, nargs="?", default=ROOT / "dist")
    parser.add_argument("--production", action="store_true", help="use indexable production headers")
    parser.add_argument("--validate-production-configs", action="store_true", help="also check the four route-preserving production configs")
    args = parser.parse_args()
    if args.validate_production_configs:
        validate_production_configs()
    print(json.dumps(prepare(args.dist.resolve(), production=args.production), indent=2, ensure_ascii=False))
