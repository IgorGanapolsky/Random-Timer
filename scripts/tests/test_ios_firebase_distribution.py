import io
import json
import plistlib
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import ios_firebase_distribution as dist  # noqa: E402

APP = "com.igorganapolsky.randomtimer"
WIDGET = f"{APP}.widget"
UDID = "00008150-SECRETUDID"


def _profile(bundle_id: str, **overrides) -> bytes:
    data = {
        "Name": f"Firebase AdHoc {bundle_id}",
        "Entitlements": {"application-identifier": f"9GMM26JC5X.{bundle_id}", "get-task-allow": False},
        "ProvisionedDevices": [UDID],
    }
    data.update(overrides)
    return b"cms-header" + plistlib.dumps(data) + b"cms-trailer"


def _ipa(tmp_path: Path, app_profile: bytes, widget_profile: bytes) -> Path:
    path = tmp_path / "app.ipa"
    with zipfile.ZipFile(path, "w") as z:
        for folder, bundle_id, profile in (
            ("Payload/RandomTimer.app", APP, app_profile),
            ("Payload/RandomTimer.app/PlugIns/W.appex", WIDGET, widget_profile),
        ):
            info = {"CFBundleIdentifier": bundle_id, "CFBundleShortVersionString": "1.3.65", "CFBundleVersion": "10007"}
            z.writestr(f"{folder}/Info.plist", plistlib.dumps(info))
            z.writestr(f"{folder}/embedded.mobileprovision", profile)
    return path


def test_ad_hoc_ipa_passes_and_reports_versions(tmp_path):
    result = dist.inspect_ipa(_ipa(tmp_path, _profile(APP), _profile(WIDGET)))
    assert result == {"version": "1.3.65", "build": "10007", "bundles": 2, "devices": 1}


def test_app_store_profile_is_rejected(tmp_path):
    ipa = _ipa(tmp_path, _profile(APP, ProvisionedDevices=[]), _profile(WIDGET))
    with pytest.raises(dist.DistributionError, match="no registered devices"):
        dist.inspect_ipa(ipa)


def test_development_profile_is_rejected(tmp_path):
    bad = _profile(WIDGET, Entitlements={"application-identifier": f"T.{WIDGET}", "get-task-allow": True})
    with pytest.raises(dist.DistributionError, match="development"):
        dist.inspect_ipa(_ipa(tmp_path, _profile(APP), bad))


def test_profiles_must_cover_the_same_devices(tmp_path):
    ipa = _ipa(tmp_path, _profile(APP), _profile(WIDGET, ProvisionedDevices=["other"]))
    with pytest.raises(dist.DistributionError, match="different devices") as error:
        dist.inspect_ipa(ipa)
    assert UDID not in str(error.value)


class FakeFirebase:
    def __init__(self, apps):
        self.apps, self.created = apps, []

    def request(self, method, url, **kwargs):
        if method == "POST":
            self.created.append(kwargs["json"]["bundleId"])
            self.apps.append({"bundleId": kwargs["json"]["bundleId"], "appId": "1:12:ios:new"})
        body = {"apps": self.apps}
        return type("Response", (), {"status_code": 200, "json": lambda _: body})()


def test_iphone_app_is_registered_only_when_missing():
    firebase = FakeFirebase([{"bundleId": "other.app", "appId": "1:12:ios:other"}])
    for _ in range(2):
        assert dist.register_app("12", token="t", http=firebase, sleep=lambda _: None) == "1:12:ios:new"
    assert firebase.created == [APP]


def test_tester_project_comes_from_the_android_app(monkeypatch):
    monkeypatch.setenv("FIREBASE_ANDROID_APP_ID", "1:12:android:abc")
    assert dist.tester_project() == "12"
    monkeypatch.setenv("FIREBASE_ANDROID_APP_ID", "")
    with pytest.raises(dist.DistributionError):
        dist.tester_project()


def test_apple_summary_never_contains_device_details():
    class Client:
        def get_all(self, path, params=None):
            if path == "/devices":
                return [{"attributes": {"name": "Private Name", "udid": UDID, "status": "ENABLED", "deviceClass": "IPHONE"}}]
            if path == "/certificates":
                return [{"attributes": {"certificateType": "DISTRIBUTION", "expirationDate": "2027-05-01T00:00:00"}}]
            if path == "/profiles":
                return [{"attributes": {"profileType": "IOS_APP_ADHOC", "profileState": "ACTIVE"}}]
            return [{"attributes": {"identifier": APP}}]

    text = json.dumps(dist.apple_summary(Client()))
    assert UDID not in text and "Private Name" not in text
    assert json.loads(text)["enabled_devices"] == {"IPHONE": 1}


def test_upload_waits_for_firebase_and_returns_release(tmp_path):
    ipa = tmp_path / "a.ipa"
    ipa.write_bytes(b"ipa")

    class Response:
        def __init__(self, body):
            self.status_code, self.text, self._body = 200, "x", body

        def json(self):
            return self._body

    class Requests:
        calls = []

        def request(self, method, url, **kwargs):
            self.calls.append((method, url, kwargs))
            if method == "POST":
                return Response({"name": "projects/12/apps/1:12:ios:abc/releases/-/operations/op"})
            return Response({"done": True, "response": {"result": "RELEASE_CREATED", "release": {"name": "r", "buildVersion": "7"}}})

    http = Requests()
    release = dist.upload_ipa("1:12:ios:abc", ipa, token="t", http=http, sleep=lambda _: None)
    assert release["buildVersion"] == "7"
    method, url, kwargs = http.calls[0]
    assert url.endswith("/upload/v1/projects/12/apps/1:12:ios:abc/releases:upload")
    assert kwargs["headers"]["X-Goog-Upload-Protocol"] == "raw"


def test_workflow_never_publishes_the_ipa_and_never_uploads_to_testflight():
    workflow = (ROOT / ".github/workflows/ios-firebase-distribution.yml").read_text(encoding="utf-8")
    # The repository is public and an ad hoc IPA lists the testers' device IDs.
    assert "upload-artifact" not in workflow
    assert "runs-on: macos-26" in workflow
    lane = (ROOT / "distribution/ios-firebase/fastlane/Fastfile").read_text(encoding="utf-8")
    assert "upload_to_testflight" not in lane
    assert "readonly: true" in lane
    assert "ignore_profiles_with_different_name: true" in lane
