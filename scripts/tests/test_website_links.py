"""The published website is the content of marketing/site. Every own link must exist in it."""

from __future__ import annotations

from html.parser import HTMLParser
import re
from pathlib import Path
from urllib.parse import urljoin

import pytest

from scripts.growth_content_pipeline import SITEMAP_PAGES

SITE = Path(__file__).resolve().parents[2] / "marketing" / "site"
BASE = "https://igorganapolsky.github.io/Random-Timer/"


class _UrlAttrParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if not value:
                continue
            attr = name.lower()
            v = value.strip()
            if attr in {"href", "src"}:
                if not v.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
                    self.urls.append(v)
            elif attr == "content":
                if v.startswith(("http://", "https://")):
                    self.urls.append(v)
                else:
                    m = re.search(r"url\s*=\s*([^\s;]+)", v, flags=re.IGNORECASE)
                    if m:
                        self.urls.append(m.group(1).strip("'\""))


def extract_own_urls(html: str, page: str) -> set[str]:
    parser = _UrlAttrParser()
    parser.feed(html)
    own: set[str] = set()
    for raw in parser.urls:
        resolved = urljoin(BASE + page, raw)
        if resolved.startswith(BASE):
            own.add(resolved)
    return own


def published(url: str) -> bool:
    path = url.removeprefix(BASE).split("#")[0].split("?")[0]
    target = SITE / path
    return target.is_file() or (target / "index.html").is_file()


def test_sitemap_lists_the_home_page_and_only_pages_that_exist() -> None:
    urls = re.findall(r"<loc>(.*?)</loc>", (SITE / "sitemap.xml").read_text(encoding="utf-8"))
    assert BASE in urls
    assert [u for u in urls if not published(u)] == []


def test_rebuilding_the_blog_keeps_every_page_in_the_sitemap() -> None:
    urls = re.findall(r"<loc>(.*?)</loc>", (SITE / "sitemap.xml").read_text(encoding="utf-8"))
    pages = {u.removeprefix(BASE) for u in urls}
    by_hand = {p for p in pages if not re.match(r"(posts|privacy-policy)/", p)}
    assert by_hand - set(SITEMAP_PAGES) == set()


def test_robots_points_to_the_published_sitemap() -> None:
    assert f"Sitemap: {BASE}sitemap.xml" in (SITE / "robots.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "page", sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob("*.html"))
)
def test_own_links_on_each_page_exist(page: str) -> None:
    html = (SITE / page).read_text(encoding="utf-8")
    own = extract_own_urls(html, page)
    assert [u for u in sorted(own) if not published(u)] == []


def test_extract_own_urls_catches_query_strings_and_single_quotes() -> None:
    html = """<script src="missing.js?v=2"></script><script src='also-missing.js'></script>"""
    own = extract_own_urls(html, "index.html")
    assert f"{BASE}missing.js?v=2" in own
    assert f"{BASE}also-missing.js" in own
    assert not published(f"{BASE}missing.js?v=2")
    assert not published(f"{BASE}also-missing.js")


def test_home_page_sells_the_app() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "apps.apple.com/us/app/random-tactical-timer/id6758355312" in html
    assert "play.google.com/store/apps/details?id=com.iganapolsky.randomtimer" in html
    assert "Engineering Blog" not in re.search(r"<title>(.*?)</title>", html).group(1)


def test_web_timer_page_can_be_found_and_sells_the_app() -> None:
    url = f"{BASE}random-interval-timer/"
    assert url in (SITE / "sitemap.xml").read_text(encoding="utf-8")
    assert url in (SITE / "llms.txt").read_text(encoding="utf-8")
    assert url in extract_own_urls((SITE / "index.html").read_text(encoding="utf-8"), "index.html")
    html = (SITE / "random-interval-timer" / "index.html").read_text(encoding="utf-8")
    assert f'<link rel="canonical" href="{url}">' in html
    assert "apps.apple.com/us/app/random-tactical-timer/id6758355312" in html
    assert "play.google.com/store/apps/details?id=com.iganapolsky.randomtimer" in html
