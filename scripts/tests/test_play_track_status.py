import unittest
from unittest.mock import MagicMock

from scripts.play_track_status import read_tracks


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


if __name__ == "__main__":
    unittest.main()
