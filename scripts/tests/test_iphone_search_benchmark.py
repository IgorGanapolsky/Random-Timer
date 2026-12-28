"""Offline fixtures for the initial US iPhone web results."""

from io import BytesIO

import pytest

from scripts import iphone_search_benchmark as benchmark

START = '<section id="SearchResults.shelfId">'
OTHER = '<a href="https://apps.apple.com/us/app/example/id123">Example</a>'
TIMER = '<a href="/us/app/random-tactical-timer/id6758355312?platform=iphone">Timer</a>'


def test_distinct_apps_in_shelf_order_only():
    html = f"""
        <section>{TIMER}</section>
        {START}
            <a href="/us/story/id456">Editorial</a>
            <a href="/us/app/group/id789/see-all">Collection</a>
            <a href="https://example.org/us/app/foo/id321">Other site</a>
            <a href="/gb/app/test/id111">Other store</a>
            <section>{OTHER}</section>
            <a href="/us/app/renamed/id123#reviews">Same app</a>
            {TIMER}
            <a href="/us/app/id987">Another app</a>
        </section>
        <footer>{OTHER}</footer>
    """
    assert benchmark.position(html) == "#2 of 3"


def test_absent_only_when_valid_shelf_omits_exact_id():
    near_match = TIMER.replace("6758355312", "67583553120")
    html = f"{START}{near_match}{OTHER}</section>{TIMER}"
    assert benchmark.position(html) == "absent from first 2"


@pytest.mark.parametrize("html", [TIMER, START + "</section>", START + TIMER, ""])
def test_missing_empty_or_truncated_shelf_is_not_absence(html):
    with pytest.raises(ValueError):
        benchmark.position(html)


def test_command_reports_network_error_and_keeps_other_terms(monkeypatch, capsys):
    def fake_open(url, timeout):
        if "random%20timer" in url:
            raise TimeoutError("timed out")
        if "random%20interval" in url:
            return BytesIO(b"<html>Try again</html>")
        return BytesIO(f"{START}{TIMER}</section>".encode())

    monkeypatch.setattr(benchmark, "urlopen", fake_open)
    assert benchmark.main() == 1
    report = capsys.readouterr().out
    assert "random timer | unavailable (timed out)" in report
    assert "random interval timer | unavailable" in report
    assert "tactical timer | #1 of 1" in report
    assert "absent" not in report
