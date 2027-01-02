#!/usr/bin/env python3
"""Copy the chosen pstack files into this repo, at a pinned commit.

Usage: python3 scripts/sync_pstack.py [--source <checkout>]

poteto-mode/SKILL.md is Random Timer's own file and is never overwritten.
To update: review the upstream diff, change COMMIT here and PIN in
pstack_gate.py, run this script, then run the gate.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import pstack_gate as gate  # noqa: E402

REPO_URL = "https://github.com/backnotprop/pstack"
COMMIT = "dc8edf6e5e0dcff3bfd5ab6e4390916df0ad0c44"
MODE_FILES = ("references/bugbot-triage.md", "scripts/worktree-audit.sh")
SHARED_SKILLS = (*gate.REQUIRED_PRINCIPLES, "unslop")


def _copy_skill(source: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    # agents/ holds Codex-only settings, which neither skill root here uses.
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("agents"))


def sync(source: Path, repo: Path) -> None:
    skills = source / "skills"
    for root in gate.SKILL_ROOTS:
        for name in SHARED_SKILLS:
            _copy_skill(skills / name, repo / root / name)
        (repo / root / ".pstack-principles-version").write_text(gate.PIN + "\n", encoding="utf-8")
    for name in gate.CLAUDE_SKILLS:
        _copy_skill(skills / name, repo / gate.CLAUDE_ROOT / name)

    mode = repo / gate.CLAUDE_ROOT / "poteto-mode"
    if (mode / "playbooks").exists():
        shutil.rmtree(mode / "playbooks")
    copies = {f"playbooks/{name}.md": f"playbooks/{name}.md" for name in gate.PLAYBOOKS}
    copies.update({rel: rel for rel in MODE_FILES})
    for rel_from, rel_to in copies.items():
        (mode / rel_to).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(skills / "poteto-mode" / rel_from, mode / rel_to)
    shutil.copy(source / "docs" / "harness" / "claude-code.md", mode / "references" / "claude-code.md")

    licence = repo / "third_party" / "pstack" / "LICENSE"
    licence.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(source / "LICENSE", licence)


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy the chosen pstack files at the pinned commit")
    parser.add_argument("--source", type=Path, help="an existing pstack checkout; default: fetch COMMIT")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    if args.source:
        sync(args.source.resolve(), repo)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        for command in (
            ["init", "-q"],
            ["fetch", "-q", "--depth", "1", REPO_URL, COMMIT],
            ["checkout", "-q", "FETCH_HEAD"],
        ):
            subprocess.run(["git", "-C", tmp, *command], check=True)
        sync(Path(tmp), repo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
