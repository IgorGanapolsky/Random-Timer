import unittest
from unittest.mock import MagicMock

from scripts.play_track_status import read_lifecycle, read_tracks


class PlayTrackStatusTests(unittest.TestCase):
    def test_reads_tracks_and_never_commits(self):
        service = MagicMock()
        edits = service.edits.return_value
        edits.insert.return_value.execute.return_value = {"id": "e1"}
        edits.tracks.return_value.list.return_value.execute.return_value = {
            "tracks": [
                {
                    "track": "production",
                    "releases": [
                        {"name": "1.3.60", "versionCodes": ["7"], "status": "completed", "releaseNotes": []}
                    ],
                },
                {"track": "internal"},
            ]
        }

        self.assertEqual(
            read_tracks(service, "pkg"),
            {
                "production": [{"name": "1.3.60", "versionCodes": ["7"], "status": "completed"}],
                "internal": [],
            },
        )
        edits.delete.assert_called_once_with(packageName="pkg", editId="e1")
        edits.commit.assert_not_called()

    def test_deletes_edit_when_listing_fails(self):
        service = MagicMock()
        edits = service.edits.return_value
        edits.insert.return_value.execute.return_value = {"id": "e1"}
        edits.tracks.return_value.list.return_value.execute.side_effect = RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            read_tracks(service, "pkg")
        edits.delete.assert_called_once_with(packageName="pkg", editId="e1")

    def test_reads_review_state_and_keeps_going_after_an_error(self):
        session = MagicMock()
        session.get.side_effect = [
            MagicMock(
                status_code=200,
                json=lambda: {
                    "releases": [
                        {
                            "releaseName": "1.3.62",
                            "releaseLifecycleState": "RELEASE_LIFECYCLE_STATE_IN_REVIEW",
                            "activeArtifacts": [{"versionCode": 9}],
                        }
                    ]
                },
            ),
            MagicMock(status_code=403, text="denied"),
        ]

        self.assertEqual(
            read_lifecycle(session, ["production", "internal"], "pkg"),
            {
                "production": [{"name": "1.3.62", "state": "IN_REVIEW", "versionCodes": [9]}],
                "internal": {"error": 403, "detail": "denied"},
            },
        )


if __name__ == "__main__":
    unittest.main()
