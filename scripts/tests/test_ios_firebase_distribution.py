import io
import json
import plistlib
import re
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


def test_only_the_built_ipa_can_be_uploaded(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    with pytest.raises(dist.DistributionError, match="not found"):
        dist.built_ipa()
    (tmp_path / dist.IPA_NAME).write_bytes(b"ipa")
    assert dist.built_ipa() == tmp_path / dist.IPA_NAME
    lane = (ROOT / "distribution/ios-firebase/fastlane/Fastfile").read_text(encoding="utf-8")
    assert dist.IPA_NAME in lane and "RUNNER_TEMP" in lane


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


@pytest.mark.parametrize(
    "bundle_id, app_id, ok",
    [(APP, "1:12:ios:abc", True), ("com.iganapolsky.randomtimer", "1:12:ios:abc", False), (APP, "1:12:android:abc", False)],
)
def test_builds_only_go_to_the_iphone_app(monkeypatch, bundle_id, app_id, ok):
    plist = plistlib.dumps({"BUNDLE_ID": bundle_id, "GOOGLE_APP_ID": app_id}).decode()
    monkeypatch.setenv("GOOGLE_SERVICE_INFO_PLIST", plist)
    if ok:
        assert dist.iphone_app_id() == app_id
    else:
        with pytest.raises(dist.DistributionError):
            dist.iphone_app_id()


def test_missing_firebase_file_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("GOOGLE_SERVICE_INFO_PLIST", raising=False)
    with pytest.raises(dist.DistributionError, match="missing or malformed"):
        dist.iphone_app_id()


@pytest.mark.parametrize("group, ok", [({"testerCount": 1}, True), ({}, False)])
def test_access_check_stops_when_nobody_would_get_the_build(monkeypatch, group, ok):
    class Firebase:
        def _get_token(self):
            return "t"

        def _get_group(self, alias):
            assert alias == dist.TESTER_GROUP
            return group

    monkeypatch.setattr(dist, "iphone_app_id", lambda: "1:12:ios:abc")
    monkeypatch.setattr(dist, "_firebase", lambda app_id: Firebase())
    monkeypatch.setattr(dist, "_call", lambda *args, **kwargs: {})
    if ok:
        dist.check_access()
    else:
        with pytest.raises(dist.DistributionError, match="no testers"):
            dist.check_access()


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
    # Repository variables are printed in public logs, and testers belong in the Firebase group.
    assert "vars." not in workflow
    assert "TESTER_EMAIL" not in workflow
    assert "runs-on: macos-26" in workflow
    lane = (ROOT / "distribution/ios-firebase/fastlane/Fastfile").read_text(encoding="utf-8")
    assert "upload_to_testflight" not in lane
    assert "readonly: true" in lane
    assert "ignore_profiles_with_different_name: true" in lane


def test_every_app_and_extension_gets_an_ad_hoc_profile():
    # A signed target missing from the lane's map makes the whole export fail.
    project = (ROOT / "native-ios/RandomTimer.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    shipped = {b for b in re.findall(r"PRODUCT_BUNDLE_IDENTIFIER = ([\w.]+);", project) if not b.endswith("tests")}
    lane = (ROOT / "distribution/ios-firebase/fastlane/Fastfile").read_text(encoding="utf-8")
    assert shipped == set(re.findall(r'=> "(com\.[\w.]+)"', lane))
