#!/usr/bin/env python3
"""Budget-guarded Apify viral video & B2B gym intelligence runner for Random Tactical Timer.

Uses Igor's Apify free-tier monthly credits ($5/mo) with strict hard caps
(--max-items <= 25, --max-usd <= 0.25) so runs never trigger paid overages.

Supported presets:
  - tiktok-hooks:     clockworks/tiktok-scraper       (boxing/MMA/BJJ/reaction timer viral hooks)
  - instagram-reels:  apify/instagram-scraper         (combat sports training Reels & hashtags)
  - youtube-shorts:   streamers/youtube-scraper       (high-retention reaction drill Shorts)
  - gym-leads:        compass/crawler-google-places   (local boxing/MMA/BJJ/CrossFit B2B leads)
  - competitor-crawl: apify/website-content-crawler   (competitor timer positioning & AEO gaps)

Reads APIFY_TOKEN from environment (never prints or commits tokens).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
import urllib.error
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "marketing" / "data" / "viral_video_hooks.json"
APIFY_API_BASE = "https://api.apify.com/v2"
HARD_MAX_USD = 0.25
HARD_MAX_ITEMS = 25

ACTOR_PRESETS: Dict[str, Dict[str, Any]] = {
    "tiktok-hooks": {
        "actor_id": "clockworks~tiktok-scraper",
        "purpose": "Extract top combat-sports reaction timer & boxing drill TikTok hooks, views, and hashtags",
        "default_input": {
            "hashtags": ["boxingdrills", "mmadrills", "reactiontraining", "shadowboxing", "bjjdrills"],
            "resultsPerPage": 10,
            "shouldDownloadVideos": False,
            "shouldDownloadCovers": False,
        },
    },
    "instagram-reels": {
        "actor_id": "apify~instagram-scraper",
        "purpose": "Extract high-engagement boxing/MMA/HIIT Reels captions, audio trends, and view counts",
        "default_input": {
            "search": "boxing reaction drill",
            "searchType": "hashtag",
            "resultsType": "posts",
            "resultsLimit": 15,
        },
    },
    "youtube-shorts": {
        "actor_id": "streamers~youtube-scraper",
        "purpose": "Extract top YouTube Shorts for random timer, boxing reflexes, and sparring drills",
        "default_input": {
            "searchQueries": [
                "random reaction timer boxing drill shorts",
                "boxing reflex training timer shorts",
                "mma sparring reaction drill shorts",
            ],
            "maxResults": 0,
            "maxResultsShorts": 15,
            "maxResultStreams": 0,
        },
    },
    "gym-leads": {
        "actor_id": "compass~crawler-google-places",
        "purpose": "Extract local boxing, MMA, BJJ, Muay Thai, and CrossFit gyms for B2B coach partnerships",
        "default_input": {
            "searchStringsArray": [
                "boxing gym",
                "MMA gym",
                "Brazilian Jiu Jitsu gym",
                "Muay Thai gym",
            ],
            "locationQuery": "Broward County, Florida, USA",
            "maxCrawledPlacesPerSearch": 10,
            "language": "en",
        },
    },
    "competitor-crawl": {
        "actor_id": "apify~website-content-crawler",
        "purpose": "Crawl competitor combat/HIIT timer landing pages for SEO/AEO and messaging gaps",
        "default_input": {
            "startUrls": [
                {"url": "https://igorganapolsky.github.io/Random-Timer/"},
            ],
            "maxCrawlPages": 10,
            "crawlerType": "cheerio",
        },
    },
}


def build_run_request(preset_name: str, max_items: int, max_usd: float, location: Optional[str] = None) -> Dict[str, Any]:
    if preset_name not in ACTOR_PRESETS:
        raise ValueError(f"Unknown preset: {preset_name}")
    if max_items < 1 or max_items > HARD_MAX_ITEMS:
        raise ValueError(f"max_items must be between 1 and {HARD_MAX_ITEMS} (got {max_items})")
    if max_usd <= 0 or max_usd > HARD_MAX_USD:
        raise ValueError(f"max_usd must be in (0, {HARD_MAX_USD}] to protect $0 free-tier budget (got {max_usd})")

    preset = ACTOR_PRESETS[preset_name]
    payload = json.loads(json.dumps(preset["default_input"]))
    if preset_name == "tiktok-hooks":
        payload["resultsPerPage"] = min(max_items, 15)
    elif preset_name == "instagram-reels":
        payload["resultsLimit"] = max_items
    elif preset_name == "youtube-shorts":
        payload["maxResultsShorts"] = max_items
    elif preset_name == "gym-leads":
        payload["maxCrawledPlacesPerSearch"] = min(max_items, 10)
        if location:
            payload["locationQuery"] = location
    elif preset_name == "competitor-crawl":
        payload["maxCrawlPages"] = min(max_items, 10)

    actor_id = preset["actor_id"]
    query = urllib.parse.urlencode(
        {
            "maxItems": max_items,
            "maxTotalChargeUsd": f"{max_usd:.2f}",
            "timeout": 90,
            "memory": 512,
            "format": "json",
        }
    )
    url = f"{APIFY_API_BASE}/acts/{actor_id}/run-sync-get-dataset-items?{query}"
    return {
        "preset": preset_name,
        "actor_id": actor_id,
        "purpose": preset["purpose"],
        "url": url,
        "max_items": max_items,
        "max_usd": max_usd,
        "payload": payload,
    }


def summarize_viral_items(preset_name: str, items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalize raw Apify items into compact, auditable viral hook or gym lead records."""
    normalized: List[Dict[str, Any]] = []
    for raw in items:
        if preset_name == "gym-leads":
            normalized.append(
                {
                    "name": raw.get("title") or raw.get("name") or "",
                    "category": raw.get("categoryName") or "",
                    "city": raw.get("city") or "",
                    "rating": raw.get("totalScore"),
                    "reviews": raw.get("reviewsCount"),
                    "website": raw.get("website") or "",
                    "url": raw.get("url") or "",
                }
            )
            continue

        title = (
            raw.get("title")
            or raw.get("text")
            or raw.get("caption")
            or (raw.get("metadata") or {}).get("title")
            or ""
        )
        views = (
            raw.get("viewCount")
            or raw.get("playCount")
            or raw.get("videoViewCount")
            or raw.get("likesCount")
            or 0
        )
        likes = raw.get("likes") or raw.get("diggCount") or raw.get("likesCount") or 0
        comments = raw.get("commentsCount") or raw.get("commentCount") or 0
        url = raw.get("url") or raw.get("webVideoUrl") or ""
        normalized.append(
            {
                "platform": preset_name,
                "hook_or_title": str(title).strip().replace("\n", " ")[:180],
                "views": int(views or 0),
                "likes": int(likes or 0),
                "comments": int(comments or 0),
                "url": str(url),
            }
        )
    if preset_name != "gym-leads":
        normalized.sort(key=lambda r: (r["views"], r["likes"]), reverse=True)
    return normalized


def execute_apify_run(req_spec: Dict[str, Any], token: str) -> List[Dict[str, Any]]:
    body = json.dumps(req_spec["payload"]).encode("utf-8")
    req = urllib.request.Request(
        req_spec["url"],
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=110) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, list):
            raise RuntimeError(f"Unexpected Apify response shape: {type(data).__name__}")
        return data


ALLOWED_OUT_DIR = (Path(__file__).resolve().parents[1] / "marketing" / "data").resolve()


def resolve_safe_output_path(out_path: Path) -> Path:
    """Restrict writes strictly under marketing/data to prevent path traversal."""
    resolved = out_path.resolve()
    try:
        resolved.relative_to(ALLOWED_OUT_DIR)
    except ValueError as exc:
        raise ValueError(f"Output path must stay inside {ALLOWED_OUT_DIR}: {out_path}") from exc
    if resolved.suffix.lower() != ".json":
        raise ValueError("Output file must have a .json extension")
    return resolved


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Budget-guarded Apify viral hook & gym intel runner ($0 free tier).")
    parser.add_argument("preset", choices=sorted(ACTOR_PRESETS.keys()))
    parser.add_argument("--max-items", type=int, default=15)
    parser.add_argument("--max-usd", type=float, default=0.10)
    parser.add_argument("--location", type=str, default=None, help="Override locationQuery for gym-leads preset.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--dry-run", action="store_true", help="Print validated request spec without calling Apify.")
    args = parser.parse_args(argv)

    safe_out = resolve_safe_output_path(args.out)
    spec = build_run_request(args.preset, args.max_items, args.max_usd, location=args.location)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "out": str(safe_out), **spec}, indent=2))
        return 0

    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "APIFY_TOKEN not set in environment",
                    "hint": "Export APIFY_TOKEN from https://console.apify.com/settings/integrations (never commit or print it).",
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2

    try:
        raw_items = execute_apify_run(spec, token)
    except urllib.error.HTTPError as exc:
        print(json.dumps({"ok": False, "http_status": exc.code, "reason": str(exc.reason)}, indent=2), file=sys.stderr)
        return 1

    records = summarize_viral_items(args.preset, raw_items)
    snapshot = {
        "updated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "preset": args.preset,
        "actor_id": spec["actor_id"],
        "max_usd_cap": spec["max_usd"],
        "count": len(records),
        "records": records,
    }
    safe_out.parent.mkdir(parents=True, exist_ok=True)
    safe_out.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(safe_out), "count": len(records), "top": records[:3]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
