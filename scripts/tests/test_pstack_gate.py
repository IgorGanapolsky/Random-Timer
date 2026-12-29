"""Tests for pstack lite gate."""

from __future__ import annotations

import re
from pathlib import Path

from scripts import pstack_gate as gate
from scripts import sync_pstack


def _seed(root: Path, skill_roots: tuple[str, ...]) -> None:
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "PSTACK.md").write_text("# pstack\n", encoding="utf-8")
    (root / "third_party" / "pstack").mkdir(parents=True)
    (root / "third_party" / "pstack" / "LICENSE").write_text("MIT\n", encoding="utf-8")
    for skill_root in skill_roots:
        base = root / skill_root
        base.mkdir(parents=True)
        for name in list(gate.REQUIRED_PRINCIPLES) + list(gate.REQUIRED_SKILLS):
            d = base / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"# {name}\n", encoding="utf-8")
    for name in gate.CLAUDE_SKILLS:
        d = root / gate.CLAUDE_ROOT / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"# {name}\n", encoding="utf-8")
    playbooks = root / gate.CLAUDE_ROOT / "poteto-mode" / "playbooks"
    playbooks.mkdir(parents=True)
    for name in gate.PLAYBOOKS:
        (playbooks / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    (root / skill_roots[0] / ".pstack-principles-version").write_text(gate.PIN + "\n", encoding="utf-8")


def test_evaluate_ready(tmp_path: Path, monkeypatch) -> None:
    roots = ("cursor_skills", "claude_skills")
    monkeypatch.setattr(gate, "SKILL_ROOTS", roots)
    _seed(tmp_path, roots)
    report = gate.evaluate(tmp_path)
    assert report["ready"] is True
    assert report["principle_count"] == 24


def test_evaluate_blocks_missing_principle(tmp_path: Path, monkeypatch) -> None:
    roots = ("cursor_skills", "claude_skills")
    monkeypatch.setattr(gate, "SKILL_ROOTS", roots)
    _seed(tmp_path, roots)
    skill = tmp_path / "cursor_skills" / "principle-prove-it-works" / "SKILL.md"
    skill.unlink()
    report = gate.evaluate(tmp_path)
    assert report["ready"] is False
    assert any("principle-prove-it-works" in b for b in report["blockers"])


def test_evaluate_blocks_missing_skill_and_playbook(tmp_path: Path, monkeypatch) -> None:
    roots = ("cursor_skills", "claude_skills")
    monkeypatch.setattr(gate, "SKILL_ROOTS", roots)
    _seed(tmp_path, roots)
    claude = tmp_path / gate.CLAUDE_ROOT
    (claude / "blast-radius" / "SKILL.md").unlink()
    (claude / "poteto-mode" / "playbooks" / "bug-fix.md").unlink()
    report = gate.evaluate(tmp_path)
    assert report["ready"] is False
    assert f"missing:{gate.CLAUDE_ROOT}/blast-radius" in report["blockers"]
    assert f"missing:{gate.CLAUDE_ROOT}/poteto-mode/playbooks/bug-fix.md" in report["blockers"]


def test_repo_is_ready_and_links_resolve() -> None:
    repo = Path(__file__).resolve().parents[2]
    assert gate.evaluate(repo)["blockers"] == []
    mode = repo / gate.CLAUDE_ROOT / "poteto-mode"
    text = (mode / "SKILL.md").read_text(encoding="utf-8")
    for path in re.findall(r"`((?:playbooks|references|scripts)/[\w./-]+)`", text):
        assert (mode / path).exists(), path


def test_sync_copies_only_the_chosen_skills(tmp_path: Path) -> None:
    source = tmp_path / "source"
    for name in (*gate.REQUIRED_PRINCIPLES, *gate.CLAUDE_SKILLS, "poteto-mode", "unslop", "make-bot-ui"):
        d = source / "skills" / name
        (d / "agents").mkdir(parents=True)
        (d / "SKILL.md").write_text(f"new {name}\n", encoding="utf-8")
        (d / "agents" / "openai.yaml").write_text("x\n", encoding="utf-8")
    playbooks = source / "skills" / "poteto-mode" / "playbooks"
    playbooks.mkdir()
    for name in (*gate.PLAYBOOKS, "autopilot-full"):
        (playbooks / f"{name}.md").write_text("p\n", encoding="utf-8")
    for rel in sync_pstack.MODE_FILES:
        target = source / "skills" / "poteto-mode" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("r\n", encoding="utf-8")
    (source / "docs" / "harness").mkdir(parents=True)
    (source / "docs" / "harness" / "claude-code.md").write_text("h\n", encoding="utf-8")
    (source / "LICENSE").write_text("MIT\n", encoding="utf-8")

    repo = tmp_path / "repo"
    ours = repo / gate.CLAUDE_ROOT / "poteto-mode"
    ours.mkdir(parents=True)
    (ours / "SKILL.md").write_text("ours\n", encoding="utf-8")
    stale = repo / gate.CLAUDE_ROOT / "tdd"
    stale.mkdir()
    (stale / "old.md").write_text("old\n", encoding="utf-8")

    sync_pstack.sync(source, repo)
    sync_pstack.sync(source, repo)

    claude = repo / gate.CLAUDE_ROOT
    assert (ours / "SKILL.md").read_text(encoding="utf-8") == "ours\n"
    assert (claude / "tdd" / "SKILL.md").is_file()
    assert not (claude / "tdd" / "old.md").exists()
    assert not (claude / "tdd" / "agents").exists()
    assert not (claude / "make-bot-ui").exists()
    assert not (ours / "playbooks" / "autopilot-full.md").exists()
    assert (repo / ".cursor/skills/principle-explain-the-number/SKILL.md").is_file()
