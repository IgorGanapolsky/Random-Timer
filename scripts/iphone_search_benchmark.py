"""Run python3 scripts/iphone_search_benchmark.py for a US iPhone web snapshot.

Only the initial HTML results count. Their order can differ from the iPhone
app and Apple's catalog API. No login, API key, or store changes are needed.
"""

from __future__ import annotations

import argparse
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

APP_ID = "6758355312"
TERMS = ("random timer", "random interval timer", "tactical timer")
APP_PATH = re.compile(r"/us/app/(?:[^/]+/)?id([0-9]+)/?")


class SearchResults(HTMLParser):
    """Read unique US app links in order, within Apple's search shelf only."""

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.ids: dict[str, None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "section":
            if self.depth or attributes.get("id") == "SearchResults.shelfId":
                self.depth += 1
        elif self.depth and tag == "a":
            url = urlsplit(attributes.get("href") or "")
            if url.netloc not in ("", "apps.apple.com") or url.scheme not in ("", "https"):
                return
            match = APP_PATH.fullmatch(url.path)
            if match:
                self.ids[match.group(1)] = None

    def handle_endtag(self, tag: str) -> None:
        if tag == "section" and self.depth:
            self.depth -= 1


def position(html: str) -> str:
    results = SearchResults()
    results.feed(html)
    results.close()
    if results.depth or not results.ids:
        raise ValueError("missing, empty or incomplete search results")
    ids = list(results.ids)
    if APP_ID not in results.ids:
        return f"absent from first {len(ids)}"
    return f"#{ids.index(APP_ID) + 1} of {len(ids)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--term", choices=TERMS, help="Check just one phrase (default: all three)")
    term = parser.parse_args(argv).term
    queries = (term,) if term else TERMS
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"Random Tactical Timer ({APP_ID}) | US iPhone web | initial results | {timestamp}")
    status = 0
    for index, term in enumerate(queries):
        if index:
            time.sleep(2)
        url = f"https://apps.apple.com/us/iphone/search?term={quote(term)}"
        try:
            with urlopen(url, timeout=12) as response:
                result = position(response.read().decode("utf-8"))
        except (HTTPException, OSError, ValueError) as exc:
            if isinstance(exc, HTTPError) and exc.code == 429:
                print(f"{term} | unavailable (HTTP 429, rate limited) | {url}")
                for skipped in queries[index + 1:]:
                    print(f"{skipped} | skipped (rate limit)")
                return 1
            result = f"unavailable ({exc})"
            status = 1
        print(f"{term} | {result} | {url}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
