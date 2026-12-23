import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import call
from unittest.mock import Mock
from unittest.mock import patch

from scripts.play_publish import (
    _commit_edit,
    _is_failed_precondition,
    _parse_args,
    _read_release_notes,
    _release_payload,
    _requires_manual_review_submission,
)


class _FakeHttpError(Exception):
    """Minimal HttpError stand-in for tests."""

    def __init__(self, status: int, content: str):
        super().__init__(f"HttpError {status}: {content}")
        self.resp = Mock(status=status)
        self.content = content.encode("utf-8")


class PlayPublishTests(unittest.TestCase):
    def test_detects_failed_precondition_marker(self):
        self.assertTrue(
            _is_failed_precondition(
                "HttpError 400",
                '{"error":{"status":"FAILED_PRECONDITION","message":"Precondition check failed."}}',
                400,
            )
        )

    def test_detects_precondition_phrase_for_400(self):
        self.assertTrue(
            _is_failed_precondition(
                "Bad request",
                "Precondition check failed for production publishing.",
                400,
            )
        )

    def test_does_not_false_positive_without_precondition(self):
        self.assertFalse(
            _is_failed_precondition(
                "HttpError 403",
                '{"error":{"status":"PERMISSION_DENIED","message":"No permission"}}',
                403,
            )
        )

    def test_release_payload_in_progress_clamps_invalid_fraction(self):
        payload = _release_payload(
            version_code="123",
            release_status="inProgress",
            release_notes="",
            user_fraction_raw="1.0",
        )
        self.assertEqual(payload["userFraction"], 0.1)
        self.assertEqual(payload["status"], "inProgress")

    def test_release_payload_completed_skips_user_fraction(self):
        payload = _release_payload(
            version_code="123",
            release_status="completed",
            release_notes="notes",
            user_fraction_raw="0.5",
        )
        self.assertNotIn("userFraction", payload)
        self.assertEqual(payload["releaseNotes"][0]["text"], "notes")

    def test_release_notes_prefer_version_file_then_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            changelogs = Path(tmp)
            self.assertEqual(_read_release_notes(changelogs, 42, "production"), "")
            (changelogs / "default.txt").write_text("default notes\n", encoding="utf-8")
            self.assertEqual(_read_release_notes(changelogs, 42, "production"), "default notes")
            self.assertEqual(_read_release_notes(changelogs, 42, "beta"), "")
            (changelogs / "42.txt").write_text("notes for 42\n", encoding="utf-8")
            self.assertEqual(_read_release_notes(changelogs, 42, "production"), "notes for 42")
            self.assertEqual(_read_release_notes(changelogs, 42, "beta"), "notes for 42")

    def test_detects_manual_review_required_marker(self):
        self.assertTrue(
            _requires_manual_review_submission(
                "HttpError 400",
                '{"error":{"message":"Changes cannot be sent for review automatically. '
                'Please set the query parameter changesNotSentForReview to true."}}',
                400,
            )
        )

    def test_commit_edit_returns_false_when_normal_commit_succeeds(self):
        edits_service = Mock()
        edits_service.commit.return_value.execute.return_value = {}

        result = _commit_edit(edits_service, "pkg", "edit-1")

        self.assertFalse(result)
        edits_service.commit.assert_called_once_with(packageName="pkg", editId="edit-1")

    def test_commit_edit_retries_with_changes_not_sent_for_review(self):
        edits_service = Mock()
        edits_service.commit.side_effect = [
            Mock(
                execute=Mock(
                    side_effect=_FakeHttpError(
                        400,
                        '{"error":{"message":"Changes cannot be sent for review automatically. '
                        'Please set the query parameter changesNotSentForReview to true."}}',
                    )
                )
            ),
            Mock(execute=Mock(return_value={})),
        ]

        result = _commit_edit(edits_service, "pkg", "edit-1")

        self.assertTrue(result)
        self.assertEqual(
            edits_service.commit.call_args_list,
            [
                call(packageName="pkg", editId="edit-1"),
                call(packageName="pkg", editId="edit-1", changesNotSentForReview=True),
            ],
        )

    def test_commit_edit_reraises_unrelated_error(self):
        edits_service = Mock()
        edits_service.commit.return_value.execute.side_effect = _FakeHttpError(
            403,
            '{"error":{"message":"Permission denied"}}',
        )

        with self.assertRaises(_FakeHttpError):
            _commit_edit(edits_service, "pkg", "edit-1")

    def test_parse_args_default_result_error_json_use_tempdir(self):
        import sys

        tmp = tempfile.gettempdir()
        sys.argv = [
            "play_publish.py",
            "--service-account-json",
            "/fake/sa.json",
            "--package",
            "com.test",
            "--aab-path",
            "/fake/app.aab",
        ]
        args = _parse_args()
        self.assertIn(tmp, args.result_json)
        self.assertIn(tmp, args.error_json)
        self.assertTrue(args.result_json.endswith("play-upload-result.json"))
        self.assertTrue(args.error_json.endswith("play-upload-error.json"))

    def test_parse_args_disables_fallback_track_by_default(self):
        import sys

        sys.argv = [
            "play_publish.py",
            "--service-account-json",
            "/fake/sa.json",
            "--package",
            "com.test",
            "--aab-path",
            "/fake/app.aab",
        ]

        args = _parse_args()

        self.assertEqual(args.fallback_track, "")

    def test_main_fails_when_changes_not_sent_for_review(self):
        from scripts import play_publish

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            service_account = tmp_path / "sa.json"
            aab = tmp_path / "app.aab"
            result_json = tmp_path / "result.json"
            error_json = tmp_path / "error.json"
            service_account.write_text("{}", encoding="utf-8")
            aab.write_bytes(b"fake")

            args = Namespace(
                service_account_json=str(service_account),
                package="com.test",
                aab_path=str(aab),
                requested_track="production",
                fallback_track="",
                release_status="completed",
                retry_window_seconds=10800,
                retry_interval_seconds=300,
                metadata_dir="native-android/fastlane/metadata/android",
                ios_support_url_path="native-ios/fastlane/metadata/en-US/support_url.txt",
                changelog_dir="native-android/fastlane/metadata/android/en-US/changelogs",
                result_json=str(result_json),
                error_json=str(error_json),
                user_fraction="0.1",
            )

            with (
                patch.object(play_publish, "_parse_args", return_value=args),
                patch.object(
                    play_publish,
                    "_publish_to_track",
                    return_value={
                        "version_code": "1773909999",
                        "attempt": 1,
                        "changes_not_sent_for_review": True,
                    },
                ),
            ):
                exit_code = play_publish.main()

            self.assertEqual(exit_code, 1)
            self.assertTrue(result_json.exists())


if __name__ == "__main__":
    unittest.main()
