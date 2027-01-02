"""Shared agent memory: cited facts, replaced facts, two dates, honest gaps."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import agent_shared_memory as mem  # noqa: E402
from agent_rose_lite import autowire  # noqa: E402

TODAY = date(2026, 12, 29)


def _add(tmp_path: Path, text: str, **kw):
    args = {
        "kind": "lesson",
        "topics": ["ci"],
        "source": "https://github.com/IgorGanapolsky/Random-Timer/pull/1",
        "author": "test",
        "learned": "2026-12-20",
    }
    args.update(kw)
    return mem.remember(tmp_path, text, **args)


@pytest.fixture
def store(tmp_path: Path) -> Path:
    _add(tmp_path, "Merging the watch app needs an Apple App ID first", topics=["apple-watch", "signing"])
    _add(tmp_path, "Signing certificates are read with match in read-only mode", topics=["signing"])
    _add(tmp_path, "Gradle downloads can fail when Maven Central rate limits", topics=["gradle"])
    return tmp_path


def test_answer_carries_its_source_and_age(store: Path) -> None:
    answer = mem.ask(store, "can I merge the watch app?", today=TODAY)
    top = answer["results"][0]
    assert "App ID" in top["text"]
    assert top["source"].startswith("https://github.com/")
    assert top["age_days"] == 9
    assert answer["gap"] is None


def test_linked_fact_is_pulled_in_through_a_shared_topic(store: Path) -> None:
    answer = mem.ask(store, "merge the watch app", today=TODAY)
    linked = [r for r in answer["results"] if r["via"] == "link"]
    assert any("certificates" in r["text"] for r in linked)
    assert not any("Gradle" in r["text"] for r in answer["results"])


def test_unknown_question_is_reported_as_a_gap(store: Path) -> None:
    answer = mem.ask(store, "what is the refund policy in Brazil?", today=TODAY)
    assert answer["results"] == []
    assert answer["gap"]["kind"] == "no_match"
    assert "refund" in answer["gap"]["unknown_terms"]


def test_partial_match_is_marked_weak(store: Path) -> None:
    answer = mem.ask(store, "gradle passphrase", today=TODAY)
    assert answer["gap"]["kind"] == "weak_match"


def test_empty_store_says_nothing_is_recorded(tmp_path: Path) -> None:
    assert mem.ask(tmp_path, "anything", today=TODAY)["gap"]["kind"] == "empty_memory"


def test_replaced_fact_is_hidden_but_kept_in_the_timeline(store: Path) -> None:
    old = _add(store, "Pro costs 10 dollars", topics=["price"], learned="2026-12-01")
    _add(store, "Pro costs 12 dollars", topics=["price"], supersedes=[old["id"]])
    texts = [r["text"] for r in mem.ask(store, "what does Pro cost, dollars", today=TODAY)["results"]]
    assert "Pro costs 12 dollars" in texts
    assert "Pro costs 10 dollars" not in texts
    line = mem.timeline(store, topic="price")
    assert [r["current"] for r in line] == [False, True]


def test_learned_and_happened_dates_stay_separate(store: Path) -> None:
    _add(store, "Renewal notice for the certificate", topics=["renewal"], happened="2046-12-13")
    row = mem.timeline(store, topic="renewal")[0]
    assert (row["learned"], row["happened"]) == ("2026-12-20", "2046-12-13")
    since = mem.ask(store, "renewal notice certificate", since="2026-12-25", today=TODAY)
    assert all(r["learned"] >= "2026-12-25" for r in since["results"])


def test_old_status_is_flagged_stale_but_a_lesson_is_not(store: Path) -> None:
    _add(store, "Build 460 is waiting for review", kind="status", topics=["build"], learned="2026-12-01")
    top = mem.ask(store, "build 460 review", today=TODAY)["results"][0]
    assert top["stale"] is True
    lesson = mem.ask(store, "gradle maven central rate limits", today=TODAY)["results"][0]
    assert lesson["stale"] is False


@pytest.mark.parametrize(
    "text",
    [
        "Write to someone@example.com",
        "Token ghp_" + "a" * 36,
        "Key AIza" + "b" * 35,
        "See /Users/somebody/project",
        "Thread https://claude.ai/code/project/abc",
        "Call +1 415 555 0100",
    ],
)
def test_private_text_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(mem.FactRefused):
        _add(tmp_path, text)
    assert mem.load(tmp_path) == []


def test_fact_without_source_or_with_unknown_replacement_is_refused(tmp_path: Path) -> None:
    with pytest.raises(mem.FactRefused):
        _add(tmp_path, "No source here", source="")
    with pytest.raises(mem.FactRefused):
        _add(tmp_path, "Missing file", source="docs/not-a-real-file.md")
    with pytest.raises(mem.FactRefused):
        _add(tmp_path, "Replaces nothing", supersedes=["nope"])


def test_same_fact_twice_is_stored_once(tmp_path: Path) -> None:
    first = _add(tmp_path, "Once only")
    second = _add(tmp_path, "Once only", learned="2026-12-28")
    assert first["id"] == second["id"]
    assert len(mem.load(tmp_path)) == 1


def test_broken_file_does_not_hide_the_good_facts(store: Path) -> None:
    (store / "bad.json").write_text("{", encoding="utf-8")
    assert len(mem.load(store)) == 3
    assert mem.problems(store)


def test_repo_facts_are_valid() -> None:
    assert mem.problems(mem.FACTS_DIR) == []
    assert mem.load(mem.FACTS_DIR)


def test_cli_ask_prints_source() -> None:
    out = io.StringIO()
    with redirect_stdout(out):
        assert mem.main(["ask", "may I merge the Apple Watch app"]) == 0
    assert "github.com/IgorGanapolsky/Random-Timer/pull/2083" in out.getvalue()


def _hook_context(tmp_path: Path, mode: str, prompt: str) -> str:
    result = autowire.run_autowire(
        mode=mode,
        query=None,
        memory_dir=tmp_path / "memory",
        artifact_path=tmp_path / "out" / "rose_lite_session.json",
        do_ingest=False,
        do_maintain=False,
        runtime="claude",
        hook_event="UserPromptSubmit",
        stdin_text=json.dumps({"prompt": prompt}),
        sync_claude_hooks=False,
        env={},
    )
    return result["hook_stdout"]["hookSpecificOutput"]["additionalContext"]


def test_fresh_checkout_gets_shared_facts_in_the_hook(tmp_path: Path) -> None:
    (tmp_path / "memory").mkdir()
    context = _hook_context(tmp_path, "prompt-context", "can I merge the Apple Watch app now?")
    assert "pull/2083" in context
    assert "not verified" not in context


def test_hook_stays_short_when_nothing_matches(tmp_path: Path) -> None:
    (tmp_path / "memory").mkdir()
    context = _hook_context(tmp_path, "prompt-context", "zebra xylophone quartz")
    assert "pull/" not in context
    assert "not verified" in context


def test_claude_hooks_are_really_installed() -> None:
    from agent_rose_lite import apply_claude_hooks

    assert apply_claude_hooks.apply(check_only=True) == 0


def test_check_fails_when_settings_lack_the_hooks(tmp_path: Path, monkeypatch) -> None:
    from agent_rose_lite import apply_claude_hooks

    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}', encoding="utf-8")
    monkeypatch.setattr(apply_claude_hooks, "SETTINGS", settings)
    assert apply_claude_hooks.apply(check_only=True) == 1


def test_session_hook_prints_exactly_one_json_object() -> None:
    done = subprocess.run(
        ["bash", str(ROOT / ".claude" / "hooks" / "rose-lite-session.sh")],
        input="{}",
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert "hookSpecificOutput" in json.loads(done.stdout)
