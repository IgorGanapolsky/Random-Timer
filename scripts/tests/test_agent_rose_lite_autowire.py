"""TDD: ROSE-lite autowire runs without human shell handoff."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / ".claude" / "scripts" / "memory"))

from agent_rose_lite import autowire  # noqa: E402
from memory_manager import MemoryManager  # noqa: E402


# A fixed date here made the test fail once the seeded cells had decayed away.
RECENT = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AutowireCoreTests(unittest.TestCase):
    def _seed_memory(self, memory_dir: Path) -> None:
        mgr = MemoryManager(memory_dir=memory_dir)
        mgr.save_cells(
            [
                {
                    "id": "c_sdk",
                    "scene": "automation",
                    "cell_type": "risk",
                    "salience": 0.5,
                    "content": "Play targetSdk 36 needs Robolectric 4.16 and JDK 21",
                    "evidence_count": 2,
                    "first_seen": "2026-09-01T00:00:00Z",
                    "last_seen": RECENT,
                    "source_ids": ["lesson_sdk"],
                },
                {
                    "id": "c_ui",
                    "scene": "animation-parity",
                    "cell_type": "fact",
                    "salience": 0.9,
                    "content": "iOS cosine period equals full cycle time",
                    "evidence_count": 1,
                    "first_seen": "2026-09-01T00:00:00Z",
                    "last_seen": RECENT,
                    "source_ids": ["lesson_ui"],
                },
            ]
        )

    def test_session_start_ingests_maintains_and_recalls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory_dir = root / "memory"
            memory_dir.mkdir()
            self._seed_memory(memory_dir)
            artifact = root / "out" / "rose_lite_session.json"

            result = autowire.run_autowire(
                mode="session-start",
                query="Robolectric JDK targetSdk",
                memory_dir=memory_dir,
                artifact_path=artifact,
                do_ingest=True,
                do_maintain=True,
                runtime="claude",
                hook_event="SessionStart",
                sync_claude_hooks=False,
            )

            self.assertTrue(artifact.exists())
            payload = json.loads(artifact.read_text())
            self.assertEqual(payload["mode"], "session-start")
            self.assertGreaterEqual(payload["recalled"], 1)
            self.assertIn("Robolectric", payload["cells"][0]["content"])
            self.assertEqual(payload["intent"], "debug")
            self.assertIn("intent=debug", result["hook_stdout"]["hookSpecificOutput"]["additionalContext"])
            self.assertIn("hookSpecificOutput", result["hook_stdout"])
            self.assertEqual(
                result["hook_stdout"]["hookSpecificOutput"]["hookEventName"],
                "SessionStart",
            )
            self.assertIn(
                "ROSE-lite",
                result["hook_stdout"]["hookSpecificOutput"]["additionalContext"],
            )

    def test_prompt_mode_uses_stdin_prompt_for_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory_dir = root / "memory"
            memory_dir.mkdir()
            self._seed_memory(memory_dir)

            stdin_payload = json.dumps(
                {"prompt": "Fix Play targetSdk 36 Robolectric failures"}
            )
            result = autowire.run_autowire(
                mode="prompt-context",
                query=None,
                memory_dir=memory_dir,
                artifact_path=root / "rose.json",
                do_ingest=False,
                do_maintain=False,
                runtime="claude",
                hook_event="UserPromptSubmit",
                stdin_text=stdin_payload,
                sync_claude_hooks=False,
            )
            self.assertIn("robolectric", result["query"])
            self.assertIn("targetsdk", result["query"])
            self.assertEqual(result["payload"]["intent"], "debug")
            self.assertEqual(
                result["hook_stdout"]["hookSpecificOutput"]["hookEventName"],
                "UserPromptSubmit",
            )

    def test_cursor_runtime_emits_additional_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory_dir = root / "memory"
            memory_dir.mkdir()
            self._seed_memory(memory_dir)
            result = autowire.run_autowire(
                mode="session-start",
                query="animation parity",
                memory_dir=memory_dir,
                artifact_path=root / "rose.json",
                do_ingest=False,
                do_maintain=False,
                runtime="cursor",
                hook_event="sessionStart",
                sync_claude_hooks=False,
            )
            self.assertIn("additional_context", result["hook_stdout"])
            self.assertNotIn("hookSpecificOutput", result["hook_stdout"])

    def test_ci_mode_writes_marketing_artifact_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory_dir = root / "memory"
            memory_dir.mkdir()
            self._seed_memory(memory_dir)
            artifact = root / "marketing" / "data" / "rose_lite_autowire.json"
            result = autowire.run_autowire(
                mode="ci",
                query="automation memory maintain",
                memory_dir=memory_dir,
                artifact_path=artifact,
                do_ingest=True,
                do_maintain=True,
                runtime="ci",
                hook_event=None,
                sync_claude_hooks=False,
            )
            self.assertTrue(artifact.exists())
            body = json.loads(artifact.read_text())
            self.assertEqual(body["runtime"], "ci")
            self.assertIn("stats", body)
            self.assertEqual(result["hook_stdout"], {})

    def test_artifact_path_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory_dir = root / "memory"
            memory_dir.mkdir()
            self._seed_memory(memory_dir)
            with self.assertRaises(ValueError):
                autowire.run_autowire(
                    mode="ci",
                    query="x",
                    memory_dir=memory_dir,
                    artifact_path=Path("/etc/rose-lite-escape.json"),
                    do_ingest=False,
                    do_maintain=False,
                    runtime="ci",
                    hook_event=None,
                    sync_claude_hooks=False,
                )

    def test_cli_artifact_is_fixed_path_not_user_path(self) -> None:
        self.assertEqual(autowire._cli_artifact(None, "ci"), autowire.CI_ARTIFACT)
        self.assertEqual(
            autowire._cli_artifact("/tmp/rose_lite_autowire.json", "ci"),
            autowire.CI_ARTIFACT,
        )
        with self.assertRaises(ValueError):
            autowire._cli_artifact("/etc/passwd", "ci")

    def test_safe_fs_path_rejects_escape_after_join(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                autowire._safe_fs_path(Path("/etc/passwd"), [root])
            dest = root / "out" / "rose.json"
            dest.parent.mkdir()
            dest.write_text("{}\n")
            rebuilt = Path(autowire._safe_fs_path(dest, [root]))
            self.assertEqual(rebuilt.resolve(), dest.resolve())
            self.assertTrue(str(rebuilt).startswith(str(root.resolve())))

    def test_resolve_query_falls_back_to_git_branch(self) -> None:
        with mock.patch.object(
            autowire,
            "_git_branch_hint",
            return_value="feat/play-api36-robolectric",
        ):
            q = autowire.resolve_query(explicit=None, stdin_text="", env={})
        self.assertIn("play-api36", q)


class HookContractTests(unittest.TestCase):
    def test_claude_hooks_manifest_wires_session_and_prompt(self) -> None:
        # Canonical tracked manifest (settings.json is ThumbGate-protected locally).
        manifest = ROOT / "scripts" / "agent_rose_lite" / "claude_hooks.json"
        self.assertTrue(manifest.exists(), "claude_hooks.json must exist")
        data = json.loads(manifest.read_text())
        hooks = data.get("hooks") or {}
        self.assertIn("SessionStart", hooks)
        self.assertIn("UserPromptSubmit", hooks)
        session_cmd = json.dumps(hooks["SessionStart"])
        prompt_cmd = json.dumps(hooks["UserPromptSubmit"])
        self.assertTrue(
            "autowire.py" in session_cmd or "rose-lite-session.sh" in session_cmd,
            "Claude SessionStart must invoke autowire or its fail-open wrapper",
        )
        self.assertTrue(
            "autowire.py" in prompt_cmd or "rose-lite-prompt.sh" in prompt_cmd,
            "Claude UserPromptSubmit must invoke autowire or its fail-open wrapper",
        )

        apply_script = ROOT / "scripts" / "agent_rose_lite" / "apply_claude_hooks.py"
        self.assertTrue(apply_script.exists())

    def test_cursor_hooks_json_wires_session_and_prompt(self) -> None:
        hooks_path = ROOT / ".cursor" / "hooks.json"
        self.assertTrue(hooks_path.exists(), "tracked .cursor/hooks.json required")
        data = json.loads(hooks_path.read_text())
        self.assertEqual(data.get("version"), 1)
        self.assertIn("sessionStart", data["hooks"])
        self.assertIn("beforeSubmitPrompt", data["hooks"])
        blob = json.dumps(data)
        self.assertTrue(
            "autowire.py" in blob or "rose-lite-session.sh" in blob,
            "Cursor hooks must invoke ROSE-lite autowire or its fail-open wrapper",
        )

    def test_cursor_wrapper_missing_autowire_is_fail_open(self) -> None:
        src = ROOT / ".cursor" / "hooks" / "rose-lite-session.sh"
        self.assertTrue(src.exists(), "fail-open Cursor wrapper required")
        root = ROOT / ".tmp" / "rose-lite-hook-fail-open"
        if root.exists():
            shutil.rmtree(root)
        hook_dir = root / "hooks"
        hook_dir.mkdir(parents=True, exist_ok=True)
        dest = hook_dir / "rose-lite-session.sh"
        dest.write_text(src.read_text())
        dest.chmod(0o755)
        try:
            completed = subprocess.run(
                ["bash", str(dest)],
                capture_output=True,
                text=True,
                timeout=10,
            )
        finally:
            shutil.rmtree(root, ignore_errors=True)
        self.assertEqual(completed.returncode, 0)
        self.assertIn("not verified", completed.stdout.lower())

    def test_cli_never_blocks_on_unexpected_error(self) -> None:
        with mock.patch.object(
            autowire, "run_autowire", side_effect=RuntimeError("boom")
        ):
            with mock.patch.object(sys, "stdout", new=StringIO()):
                code = autowire.main(
                    ["--mode", "session-start", "--runtime", "cursor"]
                )
        self.assertEqual(code, 0)

    def test_workflow_exists_for_daily_maintain(self) -> None:
        wf = ROOT / ".github" / "workflows" / "rose-lite-autowire.yml"
        self.assertTrue(wf.exists())
        text = wf.read_text()
        self.assertIn("schedule:", text)
        self.assertIn("autowire.py", text)
        self.assertIn("marketing/data/rose_lite_autowire.json", text)


if __name__ == "__main__":
    unittest.main()
