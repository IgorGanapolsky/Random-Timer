#!/usr/bin/env python3
"""pstack lite gate — vendored principles, skills, playbooks and poteto-mode.

Upstream: https://github.com/cursor/plugins/tree/main/pstack
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

PIN = "0.15.51"

REQUIRED_PRINCIPLES = (
    "principle-attack-the-premise",
    "principle-boundary-discipline",
    "principle-build-the-lever",
    "principle-encode-lessons-in-structure",
    "principle-exhaust-the-design-space",
    "principle-experience-first",
    "principle-explain-the-number",
    "principle-fix-root-causes",
    "principle-foundational-thinking",
    "principle-guard-the-context-window",
    "principle-laziness-protocol",
    "principle-make-operations-idempotent",
    "principle-migrate-callers-then-delete-legacy-apis",
    "principle-minimize-reader-load",
    "principle-model-the-domain",
    "principle-never-block-on-the-human",
    "principle-outcome-oriented-execution",
    "principle-prove-it-works",
    "principle-redesign-from-first-principles",
    "principle-separate-before-serializing-shared-state",
    "principle-sequence-verifiable-units",
    "principle-subtract-before-you-add",
    "principle-test-behavior-not-implementation",
    "principle-type-system-discipline",
)

REQUIRED_SKILLS = ("poteto-mode", "unslop")
SKILL_ROOTS = (".cursor/skills", ".claude/skills")

# Claude Code has no pstack marketplace plugin in cloud sessions, so the
# situational skills and playbooks are vendored for it. Cursor has /add-plugin.
CLAUDE_ROOT = ".claude/skills"
CLAUDE_SKILLS = (
    "architect",
    "arena",
    "automate-me",
    "benchmark-checklist",
    "blast-radius",
    "bro",
    "correct",
    "create-verification-skill",
    "figure-it-out",
    "how",
    "in-your-own-words",
    "interrogate",
    "ketchup",
    "maintain-verification-skill",
    "no-comments",
    "no-prose",
    "poteto-help",
    "recall",
    "reflect",
    "reframe",
    "sharpen",
    "show-me-your-work",
    "swarm",
    "tdd",
    "teach",
    "technical-writing",
    "why",
)
PLAYBOOKS = (
    "authoring-a-skill",
    "autonomous-run",
    "babysit",
    "bug-fix",
    "eval",
    "feature",
    "hillclimb",
    "investigation",
    "multi-phase-plan",
    "opening-a-pr",
    "pause-safely",
    "perf-issue",
    "prototype",
    "refactoring",
    "runtime-forensics",
    "session-pickup",
    "shipping",
    "trace-forensics",
    "visual-parity",
    "worktree-cleanup",
)


def _skill_ok(root: Path, name: str) -> bool:
    return (root / name / "SKILL.md").is_file() and (root / name / "SKILL.md").stat().st_size > 0


def evaluate(repo: Path) -> dict[str, Any]:
    blockers: list[str] = []
    if not (repo / "docs" / "PSTACK.md").is_file():
        blockers.append("missing_docs/PSTACK.md")
    if not (repo / "third_party" / "pstack" / "LICENSE").is_file():
        blockers.append("missing_third_party/pstack/LICENSE")

    found: dict[str, list[str]] = {}
    for skill_root_rel in SKILL_ROOTS:
        skill_root = repo / skill_root_rel
        missing = [n for n in REQUIRED_PRINCIPLES if not _skill_ok(skill_root, n)]
        for name in REQUIRED_SKILLS:
            if not _skill_ok(skill_root, name):
                missing.append(name)
        found[skill_root_rel] = missing
        for m in missing:
            blockers.append(f"missing:{skill_root_rel}/{m}")

    claude = repo / CLAUDE_ROOT
    blockers += [f"missing:{CLAUDE_ROOT}/{n}" for n in CLAUDE_SKILLS if not _skill_ok(claude, n)]
    blockers += [
        f"missing:{CLAUDE_ROOT}/poteto-mode/playbooks/{n}.md"
        for n in PLAYBOOKS
        if not (claude / "poteto-mode" / "playbooks" / f"{n}.md").is_file()
    ]

    # Version pin file (under either skill root)
    pin = None
    for skill_root_rel in SKILL_ROOTS:
        pin_path = repo / skill_root_rel / ".pstack-principles-version"
        if pin_path.is_file():
            pin = pin_path.read_text(encoding="utf-8").strip()
            break
    if pin != PIN:
        blockers.append(f"pin_mismatch:expected_{PIN}_got_{pin}")

    ready = len(blockers) == 0
    return {
        "source": "pstack-lite",
        "upstream": "cursor/plugins/pstack",
        "pin": PIN,
        "observed_pin": pin,
        "ready": ready,
        "claim_done_allowed": ready,
        "blockers": blockers,
        "principle_count": len(REQUIRED_PRINCIPLES),
        "claude_skill_count": len(CLAUDE_SKILLS),
        "playbook_count": len(PLAYBOOKS),
        "missing_by_root": found,
        "bridges": {
            "stack_ssot": "docs/AGENT_CODING_STACK.md",
            "compound": "docs/COMPOUND_ENGINEERING.md",
            "superpowers": "docs/SUPERPOWERS.md",
            "pstack": "docs/PSTACK.md",
        },
        "skipped": [
            "make-bot-ui",
            "setup-pstack",
            "statechart_and_formal_verification",
            "typescript-best-practices",
            "ketchup-video",
            "autopilot_playbooks",
        ],
        "next_step": "use_poteto_mode" if ready else "vendor_missing_principles",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="pstack lite presence gate")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = evaluate(Path(args.repo_root).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"ready={report['ready']} principles={report['principle_count']} blockers={report['blockers']}")
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
