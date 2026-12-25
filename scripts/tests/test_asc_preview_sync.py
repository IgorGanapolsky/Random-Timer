import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.asc import asc_preview_sync as sync
from scripts.asc.asc_client import AscClientError

GROUP = sync.DEFAULT_GROUP


class FakeClient:
    """Small in-memory App Store Connect with an asset library and one version page."""

    def __init__(self, *, videos=None, placements=None, final_state="PREPARE_FOR_SUBMISSION", groups=(GROUP,)):
        self.videos = {v["id"]: v for v in videos or []}
        self.placements = list(placements or [])
        self.final_state = final_state
        self.groups = groups
        self.calls = []

    def get(self, path, params=None):
        return self.request("GET", path, params=params)

    def get_all(self, path, *, params=None):
        return self.get(path, params)["data"]

    def request(self, method, path, *, params=None, payload=None):
        self.calls.append((method, path, payload))
        if path == "/apps/app1/assetLibrary":
            return {"data": {"id": "lib1"}}
        if path == "/appAssetLibraries/lib1/videos":
            return {"data": list(self.videos.values())}
        if path == "/appAssetLibraryRefData":
            mappings = [{"placementGroupId": g, "specs": ["spec1"]} for g in self.groups]
            types = [{"placementTypeId": "APP_PREVIEW", "specMappings": mappings}]
            return {"data": [{"attributes": {"placementTypes": types}}]}
        if method == "POST" and path == "/appAssetLibraryVideos":
            attrs = dict(payload["data"]["attributes"], state="AWAITING_UPLOAD")
            attrs["uploadOperations"] = [
                {"method": "PUT", "url": "https://up/1", "offset": 0, "length": 4, "requestHeaders": []},
                {"method": "PUT", "url": "https://up/2", "offset": 4, "length": 3,
                 "requestHeaders": [{"name": "X-Part", "value": "2"}]},
            ]
            self.videos["new"] = {"id": "new", "attributes": attrs}
            return {"data": self.videos["new"]}
        if path == "/appAssetLibraryVideos/new":
            if method == "PATCH":
                self.videos["new"]["attributes"].update(state=self.final_state, specId="spec1")
            return {"data": self.videos["new"]}
        if path == "/appStoreVersionLocalizations/loc1/placements":
            return {"data": list(self.placements)}
        if method == "POST" and path == "/appAssetLibraryPlacements":
            rel = payload["data"]["relationships"]
            item = {"id": "p-new", "relationships": {"video": rel["video"]}}
            self.placements.append(item)
            return {"data": item}
        if method == "DELETE" and path.startswith("/appAssetLibraryPlacements/"):
            self.placements = [p for p in self.placements if p["id"] != path.rsplit("/", 1)[1]]
            return {}
        raise AssertionError((method, path))

    def writes(self):
        return [(m, p) for m, p, _ in self.calls if m != "GET"]


def placement(id_, video):
    return {"id": id_, "relationships": {"video": {"data": {"type": "appAssetLibraryVideos", "id": video}}}}


class PreviewSyncTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.video = Path(folder.name) / "preview.mp4"
        self.video.write_bytes(b"abcdefg")
        self.sent = []
        patcher = mock.patch.object(sync, "_send_part", lambda op, data: self.sent.append((op["url"], data)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def ready_video(self, id_="v1"):
        attrs = {"referenceName": sync.reference_name(self.video), "state": "PREPARE_FOR_SUBMISSION", "specId": "spec1"}
        return {"id": id_, "attributes": attrs}

    def test_uploads_every_part_and_commits(self):
        client = FakeClient()
        video = sync.ensure_video(client, "app1", self.video, poll_seconds=0)
        self.assertEqual(video["id"], "new")
        self.assertEqual(self.sent, [("https://up/1", b"abcd"), ("https://up/2", b"efg")])
        self.assertEqual(client.writes(), [("POST", "/appAssetLibraryVideos"), ("PATCH", "/appAssetLibraryVideos/new")])

    def test_same_file_is_not_uploaded_twice(self):
        client = FakeClient(videos=[self.ready_video()])
        self.assertEqual(sync.ensure_video(client, "app1", self.video, poll_seconds=0)["id"], "v1")
        self.assertEqual(client.writes(), [])

    def test_unusable_copies_of_the_same_file_are_not_reused(self):
        for state in ("AWAITING_UPLOAD", "FAILED", "REJECTED"):
            with self.subTest(state):
                stale = self.ready_video("stale")
                stale["attributes"]["state"] = state
                client = FakeClient(videos=[stale])
                self.assertEqual(sync.ensure_video(client, "app1", self.video, poll_seconds=0)["id"], "new")

    def test_video_refused_by_apple_is_an_error(self):
        for state in ("FAILED", "REJECTED"):
            with self.subTest(state), self.assertRaises(AscClientError):
                sync.ensure_video(FakeClient(final_state=state), "app1", self.video, poll_seconds=0)

    def test_new_video_replaces_the_old_one(self):
        client = FakeClient(placements=[placement("p-old", "old")])
        sync.place_video(client, "loc1", self.ready_video(), GROUP)
        self.assertEqual([p["id"] for p in client.placements], ["p-new"])
        # The page never goes without a video: the new one is added before the old one goes.
        self.assertEqual([m for m, _ in client.writes()], ["POST", "DELETE"])

    def test_placing_the_same_video_again_changes_nothing(self):
        client = FakeClient(placements=[placement("p1", "v1")])
        sync.place_video(client, "loc1", self.ready_video(), GROUP)
        self.assertEqual(client.writes(), [])

    def test_wrong_size_for_the_device_group_is_an_error(self):
        client = FakeClient(groups=("OTHER_GROUP",), placements=[placement("p-old", "old")])
        with self.assertRaises(AscClientError) as caught:
            sync.place_video(client, "loc1", self.ready_video(), GROUP)
        self.assertIn("OTHER_GROUP", str(caught.exception))
        self.assertEqual(client.writes(), [])


if __name__ == "__main__":
    unittest.main()
