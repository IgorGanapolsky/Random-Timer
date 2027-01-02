from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "AGENTS.md"

# Antigravity cuts a rule file off after 24,000 bytes.
RULE_FILE_LIMIT = 24_000


def owner_rules() -> str:
    text = AGENTS.read_text(encoding="utf-8")
    return text.split("## Owner rules", 1)[1].split("\n## ", 1)[0]


def test_owner_rules_keep_the_standing_rules() -> None:
    rules = owner_rules()
    for marker in ("Igor's own yes", "Release mandate", "parity", "8 seconds", "Never remove"):
        assert marker in rules, f"AGENTS.md owner rules must mention: {marker}"


def test_files_named_in_owner_rules_exist() -> None:
    rules = owner_rules()
    names = [part for part in rules.split("`")[1::2] if part.endswith((".yml", ".py"))]
    assert names
    for name in names:
        path = ROOT / name if "/" in name else ROOT / ".github/workflows" / name
        assert path.is_file(), f"{name} is named in AGENTS.md but does not exist"


def test_agents_file_fits_in_one_rule_file() -> None:
    assert AGENTS.stat().st_size < RULE_FILE_LIMIT


def test_cloud_environment_points_at_a_tracked_script() -> None:
    config = json.loads((ROOT / ".agents/environment.json").read_text(encoding="utf-8"))
    script = config["install"].split()[-1]
    assert (ROOT / script).is_file()
    subprocess.run(["bash", "-n", str(ROOT / script)], check=True)
