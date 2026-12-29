"""The published website is the content of marketing/site. Every own link must exist in it."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urljoin

import pytest

SITE = Path(__file__).resolve().parents[2] / "marketing" / "site"
BASE = "https://igorganapolsky.github.io/Random-Timer/"


def published(url: str) -> bool:
    path = url.removeprefix(BASE).split("#")[0].split("?")[0]
    target = SITE / path
    return target.is_file() or (target / "index.html").is_file()


def test_sitemap_lists_the_home_page_and_only_pages_that_exist() -> None:
    urls = re.findall(r"<loc>(.*?)</loc>", (SITE / "sitemap.xml").read_text(encoding="utf-8"))
    assert BASE in urls
    assert [u for u in urls if not published(u)] == []


def test_robots_points_to_the_published_sitemap() -> None:
    assert f"Sitemap: {BASE}sitemap.xml" in (SITE / "robots.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "page", sorted(p.relative_to(SITE).as_posix() for p in SITE.rglob("*.html"))
)
def test_own_links_on_each_page_exist(page: str) -> None:
    html = (SITE / page).read_text(encoding="utf-8")
    links = re.findall(r'(?:href|src|content)="([^"${}]+)"', html)
    own = {urljoin(BASE + page, x) for x in links if "://" in x or re.match(r"[\w./-]+\.\w+$|\.{0,2}[\w-]*/", x)}
    assert [u for u in sorted(own) if u.startswith(BASE) and not published(u)] == []


def test_home_page_sells_the_app() -> None:
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "apps.apple.com/us/app/random-tactical-timer/id6758355312" in html
    assert "play.google.com/store/apps/details?id=com.iganapolsky.randomtimer" in html
    assert "Engineering Blog" not in re.search(r"<title>(.*?)</title>", html).group(1)
