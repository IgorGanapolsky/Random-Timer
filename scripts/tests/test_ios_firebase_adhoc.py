import base64
import datetime as dt
import importlib.util
import json
import os
import plistlib
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ios_firebase_adhoc", ROOT / "scripts/ios_firebase_adhoc.py")
adhoc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adhoc)

MAIN = "com.igorganapolsky.randomtimer"
WIDGET = MAIN + ".widget"
WATCH = MAIN + ".watchkitapp"
WATCH_WIDGET = WATCH + ".widget"
DEVICE = "00000000-0000000000000001"
OTHER_DEVICE = "00000000-0000000000000002"
APP_ID = "1:123456:ios:abcdef1234"
DIST = ROOT / ".github/workflows/ios-firebase-adhoc.yml"
PROV = ROOT / ".github/workflows/ios-adhoc-provision.yml"


def expr(value):
    return "$" + "{{ " + value + " }}"


def plist_bytes(bundle=MAIN, app_id=APP_ID):
    return plistlib.dumps({"BUNDLE_ID": bundle, "GOOGLE_APP_ID": app_id})


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith(("IOS_ADHOC_", "FIREBASE_", "GOOGLE_SERVICE_", "TEST_")) or key in (
            "APPLE_TEAM_ID", "GITHUB_ACTIONS"
        ):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APPLE_TEAM_ID", "TEAM123456")
    monkeypatch.setenv("GOOGLE_SERVICE_INFO_PLIST", plist_bytes().decode())
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", json.dumps({"type": "service_account"}))


def workflow(path):
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def profile(bundle=MAIN, **changes):
    data = {
        "ApplicationIdentifierPrefix": ["TEAM123456"],
        "TeamIdentifier": ["TEAM123456"],
        "Entitlements": {
            "application-identifier": f"TEAM123456.{bundle}",
            "get-task-allow": False,
        },
        "ProvisionedDevices": [DEVICE],
        "ExpirationDate": dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(days=30),
    }
    data.update(changes)
    return data


@pytest.mark.parametrize("path,command,name", [
    (DIST, "fastlane ios firebase_adhoc", "distribute"),
    (PROV, "fastlane ios provision_adhoc", "provision"),
])
def test_workflows_are_manual_and_require_firebase_signoff(path, command, name):
    data = workflow(path)
    assert list(data["on"]) == (["workflow_dispatch", "workflow_call"] if path == DIST else ["workflow_dispatch"])
    assert data["permissions"] == {"contents": "read"}
    assert list(data["jobs"]) == (["preflight", name] if path == DIST else [name])
    job = data["jobs"][name]
    assert job["environment"] == "firebase-signoff"
    assert job["runs-on"] == "macos-26"
    assert int(job["timeout-minutes"]) <= 45
    assert "refs/heads/develop" in job["if"]
    assert "github.repository" in job["if"]
    runs = [step.get("run", "") for step in job["steps"]]
    assert any(command in run for run in runs)
    source = path.read_text()
    for forbidden in (
        "upload_to_testflight", "fastlane ios beta", "fastlane beta",
        "match_nuke", "regen_dist_certs", "altool", "set -x",
    ):
        assert forbidden not in source
    assert job["steps"][-1]["if"] == "always()"
    if path == DIST:
        assert job["env"]["GOOGLE_SERVICE_INFO_PLIST"] == expr("secrets.GOOGLE_SERVICE_INFO_PLIST")
        assert job["env"]["FIREBASE_SERVICE_ACCOUNT_JSON"] == expr("secrets.FIREBASE_IOS_SERVICE_ACCOUNT_JSON || secrets.FIREBASE_SERVICE_ACCOUNT_JSON")
    for step in job["steps"]:
        run = step.get("run", "")
        assert "inputs.device_udids" not in run
        if run:
            subprocess.run(["bash", "-n"], input=run, text=True, check=True)


def test_provisioning_workflow_reads_devices_only_from_secret():
    data = workflow(PROV)
    job = data["jobs"]["provision"]
    assert job["env"]["IOS_ADHOC_DEVICE_UDIDS"] == expr("secrets.IOS_ADHOC_DEVICE_UDIDS")
    assert "IOS_ADHOC_DEVICE_UDIDS_INPUT" not in job["env"]
    inputs = data["on"]["workflow_dispatch"]["inputs"]
    assert list(inputs) == ["refresh_profiles"]
    assert "device_udids" not in PROV.read_text()
    assert inputs["refresh_profiles"]["default"] == "false"


@pytest.mark.parametrize("path", [DIST, PROV])
def test_workflows_install_hash_locked_binary_python_dependencies(path):
    data = workflow(path)
    installs = [
        line.strip()
        for job in data["jobs"].values()
        for step in job["steps"]
        for line in step.get("run", "").splitlines()
        if "pip install" in line
    ]
    lock = "scripts/requirements-ios-firebase-adhoc.txt"
    assert installs == [f"python3 -m pip install --require-hashes --only-binary=:all: -r {lock}"] * len(data["jobs"])
    packages = (ROOT / lock).read_text().replace(chr(92) + chr(10), " ").splitlines()
    requirements = [line for line in packages if line.strip() and not line.lstrip().startswith("#")]
    assert requirements
    for requirement in requirements:
        assert "==" in requirement and "--hash=sha256:" in requirement


def test_testflight_lane_no_longer_has_dormant_firebase_upload():
    source = (ROOT / "native-ios/fastlane/Fastfile").read_text()
    beta = source.split("lane :beta do", 1)[1].split("lane :build_ipa", 1)[0]
    assert "upload_to_testflight" in beta
    assert "firebase_app_distribution" not in source
    assert "FIREBASE_TOKEN" not in source
    new = source.split('desc "Build an Ad Hoc IPA', 1)[1]
    for forbidden in ("match_nuke", "upload_to_testflight", 'type: "appstore"'):
        assert forbidden not in new


def run_lane(tmp_path, lane, **extra):
    ruby = shutil.which("ruby")
    if not ruby:
        pytest.skip("Ruby is required to execute the Fastlane harness")
    env = dict(os.environ)
    env.update({
        "APPSTORE_KEY_ID": "key",
        "APPSTORE_ISSUER_ID": "issuer",
        "MATCH_GIT_URL": "https://example.invalid/certs.git",
        "MATCH_PASSWORD": "test",
        "ADHOC_ASC_KEY_PATH": str(tmp_path / "key.p8"),
        "TEST_DIR": str(tmp_path),
    })
    env.pop("CI", None)
    env.update(extra)
    result = subprocess.run(
        [ruby, str(ROOT / "scripts/tests/ios_adhoc_fastlane_harness.rb"), str(ROOT), lane],
        env=env, text=True, capture_output=True, check=True,
    )
    return json.loads(result.stdout)


def calls(data, name):
    return [options for called, options in data["calls"] if called == name]


def test_distribution_lane_signs_every_target_read_only(tmp_path):
    data = run_lane(tmp_path, "distribute")
    assert data["error"] is None
    bundles = [MAIN, WIDGET, WATCH, WATCH_WIDGET]
    match = calls(data, "match")
    assert len(match) == 1
    assert match[0]["type"] == "adhoc"
    assert match[0]["readonly"] is True
    assert match[0]["app_identifier"] == bundles
    signing = calls(data, "update_code_signing_settings")
    assert [s["targets"][0] for s in signing] == [
        "RandomTimer", "RandomTimerWidgetExtension", "RandomTimerWatch", "RandomTimerWatchWidget"
    ]
    build = calls(data, "build_app")[0]
    assert build["export_method"] == "ad-hoc"
    assert build["export_options"]["provisioningProfiles"] == {
        b: f"match AdHoc {b}" for b in bundles
    }
    assert "allowProvisioningUpdates" not in json.dumps(build)
    assert data["builds"] == {
        "RandomTimer": "601",
        "RandomTimerWidgetExtension": "601",
        "RandomTimerWatch": "601",
        "RandomTimerWatchWidget": "601",
        "RandomTimerTests": "452",
        "RandomTimerUITests": "452",
    }
    names = [name for name, _ in data["calls"]]
    assert names.index("helper:verify-profiles") < names.index("build_app") < names.index("helper:upload")
    assert "upload_to_testflight" not in names


def test_distribution_lane_stops_when_profiles_are_missing(tmp_path):
    data = run_lane(tmp_path, "distribute", TEST_MISSING_PROFILES="1")
    assert "iOS Ad Hoc Provisioning" in data["error"]
    assert not calls(data, "build_app")
    assert not calls(data, "helper:upload")


def test_provisioning_lane_only_creates_adhoc_profiles(tmp_path):
    data = run_lane(tmp_path, "provision")
    assert data["error"] is None
    assert calls(data, "helper:register-devices")[0]["args"] == [MAIN, WIDGET, WATCH, WATCH_WIDGET]
    match = calls(data, "match")
    assert len(match) == 1
    assert match[0]["type"] == "adhoc"
    assert match[0]["readonly"] is False
    assert match[0]["force"] is False
    assert match[0]["force_for_new_devices"] is True
    assert match[0]["renew_expired_certs"] is False
    assert match[0]["app_identifier"] == [MAIN, WIDGET, WATCH, WATCH_WIDGET]
    assert not calls(data, "build_app")
    names = [name for name, _ in data["calls"]]
    assert names.index("helper:register-devices") < names.index("match")
    refreshed = run_lane(tmp_path, "provision", IOS_ADHOC_REFRESH_PROFILES="true")
    assert calls(refreshed, "match")[0]["force"] is True


@pytest.mark.parametrize("encoded", [False, True])
def test_firebase_app_id_comes_from_plist(monkeypatch, encoded):
    raw = plist_bytes()
    if encoded:
        raw = base64.b64encode(raw)
    monkeypatch.setenv("GOOGLE_SERVICE_INFO_PLIST", raw.decode())
    data, app_id = adhoc.firebase_config()
    assert app_id == APP_ID
    assert plistlib.loads(data)["BUNDLE_ID"] == MAIN


@pytest.mark.parametrize("value", [
    "not a plist",
    plist_bytes(bundle="com.example.other").decode(),
    plist_bytes(app_id="1:123456:android:abcdef1234").decode(),
])
def test_firebase_config_rejects_wrong_plist(monkeypatch, value):
    monkeypatch.setenv("GOOGLE_SERVICE_INFO_PLIST", value)
    with pytest.raises(adhoc.AdHocError):
        adhoc.firebase_config()


def device(udid, status="ENABLED"):
    return {"attributes": {"udid": udid, "status": status, "platform": "IOS"}}


def mock_apple(monkeypatch, existing, bundles=(MAIN, WIDGET)):
    posts = []
    monkeypatch.setattr(adhoc, "check_existing_certificate", lambda: None)
    monkeypatch.setattr(adhoc, "apple_token", lambda: "token")

    def listing(path, token):
        if path.startswith("v1/bundleIds"):
            return [{"attributes": {"identifier": b}} for b in bundles]
        return existing

    def request(method, url, token, **kwargs):
        posts.append((method, url, kwargs.get("payload")))
        return {}

    monkeypatch.setattr(adhoc, "apple_list", listing)
    monkeypatch.setattr(adhoc, "request_json", request)
    return posts


def test_register_devices_is_additive_and_does_not_echo_ids(monkeypatch, capsys):
    monkeypatch.setenv("IOS_ADHOC_DEVICE_UDIDS", DEVICE + "," + OTHER_DEVICE + "\n" + DEVICE.lower())
    posts = mock_apple(monkeypatch, [device(DEVICE)])
    adhoc.register_devices([MAIN, WIDGET])
    assert len(posts) == 1
    assert posts[0][0] == "POST"
    assert posts[0][2]["data"]["attributes"]["udid"] == OTHER_DEVICE
    output = capsys.readouterr()
    assert DEVICE not in output.out + output.err
    assert OTHER_DEVICE not in output.out + output.err


def test_invalid_device_error_does_not_echo_input(monkeypatch):
    monkeypatch.setenv("IOS_ADHOC_DEVICE_UDIDS", "private-invalid-device")
    with pytest.raises(adhoc.AdHocError) as error:
        adhoc.devices_from_env()
    assert "private-invalid-device" not in str(error.value)


def test_registration_stops_for_missing_bundle_or_disabled_device(monkeypatch):
    monkeypatch.setenv("IOS_ADHOC_DEVICE_UDIDS", DEVICE)
    posts = mock_apple(monkeypatch, [], bundles=(MAIN,))
    with pytest.raises(adhoc.AdHocError, match="Register these bundle"):
        adhoc.register_devices([MAIN, WATCH])
    assert posts == []

    posts = mock_apple(monkeypatch, [device(DEVICE, "DISABLED")])
    with pytest.raises(adhoc.AdHocError, match="disabled"):
        adhoc.register_devices([MAIN])
    assert posts == []


def test_registration_requires_a_device(monkeypatch):
    posts = mock_apple(monkeypatch, [])
    with pytest.raises(adhoc.AdHocError, match="No enabled devices"):
        adhoc.register_devices([MAIN])
    assert posts == []


@pytest.mark.parametrize("changes,message", [
    ({"ProvisionedDevices": []}, "not an Ad Hoc"),
    ({"ProvisionsAllDevices": True}, "not an Ad Hoc"),
    ({"Entitlements": {"application-identifier": f"TEAM123456.{MAIN}", "get-task-allow": True}}, "not an Ad Hoc"),
    ({"ExpirationDate": dt.datetime(2020, 1, 1)}, "expired"),
    ({"TeamIdentifier": ["OTHERTEAM1"]}, "another Apple team"),
    ({"ApplicationIdentifierPrefix": ["OTHERTEAM1"]}, "does not match"),
])
def test_profile_validation_rejects_non_adhoc_or_mismatched_profiles(changes, message):
    provisioning_profile = profile(**changes)
    with pytest.raises(adhoc.AdHocError, match=message):
        adhoc.check_profile(provisioning_profile, MAIN)


def make_ipa(tmp_path, bundles=(MAIN, WIDGET), app_store=False, profiles=None, metadata=None):
    path = tmp_path / "RandomTimer.ipa"
    with zipfile.ZipFile(path, "w") as archive:
        for index, bundle in enumerate(bundles):
            directory = "Payload/RandomTimer.app"
            info = {
                "CFBundleIdentifier": bundle,
                "CFBundleVersion": "601",
                "CFBundleShortVersionString": "1.3.65",
            }
            data = profile(bundle, **({"ProvisionedDevices": []} if app_store else {}))
            if bundle in (WATCH, WATCH_WIDGET):
                directory += "/Watch/RandomTimerWatch.app"
                data["ProvisionedDevices"] = [OTHER_DEVICE]
            if bundle == WATCH:
                info.update(WKApplication=True, WKCompanionAppBundleIdentifier=MAIN)
                data["Entitlements"]["com.apple.developer.healthkit"] = True
            elif index:
                directory += f"/PlugIns/Extension{index}.appex"
            info.update((metadata or {}).get(bundle, {}))
            data.update((profiles or {}).get(bundle, {}))
            archive.writestr(directory + "/Info.plist", plistlib.dumps(info))
            archive.writestr(directory + "/embedded.mobileprovision", plistlib.dumps(data))
    return path


class Response:
    status_code = 200

    def __init__(self, payload):
        self.content = json.dumps(payload).encode() if payload is not None else b""

    def json(self):
        return json.loads(self.content)


class Session:
    def __init__(self, **release):
        self.requests = []
        self.release = release

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        prefix = f"projects/123456/apps/{APP_ID}"
        if "/releases:upload" in url:
            return Response({"name": prefix + "/releases/operations/abc"})
        if "/operations/" in url:
            release = {"name": prefix + "/releases/r1", "buildVersion": "601", "displayVersion": "1.3.65"}
            release.update(self.release)
            return Response({"done": True, "response": {"release": release}})
        return Response(None)


def test_upload_uses_derived_app_and_distributes_to_testers(monkeypatch, tmp_path):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    monkeypatch.setenv("FIREBASE_INTERNAL_TESTERS", "one@example.com")
    monkeypatch.setenv("FIREBASE_REQUIRED_TESTER_EMAIL", "one@example.com,two@example.com")
    monkeypatch.setenv("FIREBASE_INTERNAL_GROUPS", "internal-testers")
    session = Session()
    release = adhoc.upload(make_ipa(tmp_path), [MAIN, WIDGET], session=session, sleep=lambda _: None)
    app = f"projects/123456/apps/{APP_ID}"
    assert release == app + "/releases/r1"
    assert session.requests[0][1] == adhoc.FIREBASE_BASE + f"upload/v1/{app}/releases:upload"
    assert session.requests[0][2]["headers"]["X-Goog-Upload-Protocol"] == "raw"
    assert session.requests[-1][2]["json"] == {
        "testerEmails": ["one@example.com", "two@example.com"],
        "groupAliases": ["internal-testers"],
    }


@pytest.mark.parametrize("app_store,expected", [(True, [MAIN, WIDGET]), (False, [MAIN, WIDGET, WATCH])])
def test_upload_blocks_app_store_or_incomplete_ipa(monkeypatch, tmp_path, app_store, expected):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    session = Session()
    ipa = make_ipa(tmp_path, app_store=app_store)
    with pytest.raises(adhoc.AdHocError):
        adhoc.upload(ipa, expected, session=session, sleep=lambda _: None)
    assert session.requests == []

def test_device_identifiers_ignore_removed_workflow_input(monkeypatch, capsys):
    monkeypatch.setenv("IOS_ADHOC_DEVICE_UDIDS_INPUT", OTHER_DEVICE)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert adhoc.devices_from_env() == []
    monkeypatch.setenv("IOS_ADHOC_DEVICE_UDIDS", DEVICE)
    monkeypatch.setattr(adhoc.sys, "argv", ["ios_firebase_adhoc.py", "mask-devices"])
    assert adhoc.main() == 0
    output = capsys.readouterr().out
    assert "::add-mask::" + DEVICE in output
    assert OTHER_DEVICE not in output


@pytest.mark.parametrize("kind", ["outside", "parent", "extension", "symlink", "directory_symlink", "prefix"])
def test_upload_rejects_unsafe_paths(monkeypatch, tmp_path, kind):
    allowed = tmp_path / "build"
    outside = tmp_path / "build-other"
    allowed.mkdir()
    outside.mkdir()
    inside_ipa = make_ipa(allowed)
    outside_ipa = make_ipa(outside)
    monkeypatch.setattr(adhoc.tempfile, "gettempdir", lambda: str(allowed))
    monkeypatch.delenv("RUNNER_TEMP", raising=False)
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)

    if kind == "outside":
        ipa = outside_ipa
    elif kind == "parent":
        ipa = allowed / ".." / "build" / inside_ipa.name
    elif kind == "extension":
        ipa = allowed / "private.txt"
        ipa.write_bytes(inside_ipa.read_bytes())
    elif kind == "symlink":
        ipa = allowed / "link.ipa"
        ipa.symlink_to(outside_ipa)
    elif kind == "directory_symlink":
        (allowed / "linked").symlink_to(outside, target_is_directory=True)
        ipa = allowed / "linked" / outside_ipa.name
    else:
        ipa = Path(str(outside) + "/" + outside_ipa.name)

    session = Session()
    with pytest.raises(adhoc.AdHocError):
        adhoc.upload(ipa, [MAIN, WIDGET], session=session, sleep=lambda _: None)
    assert session.requests == []


def test_upload_accepts_ipa_in_runner_temp(monkeypatch, tmp_path):
    monkeypatch.setenv("FIREBASE_REQUIRED_TESTER_EMAIL", "tester@example.invalid")
    system_temp = tmp_path / "system"
    runner_temp = tmp_path / "runner"
    system_temp.mkdir()
    runner_temp.mkdir()
    monkeypatch.setattr(adhoc.tempfile, "gettempdir", lambda: str(system_temp))
    monkeypatch.setenv("RUNNER_TEMP", str(runner_temp))
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    session = Session()
    release = adhoc.upload(make_ipa(runner_temp), [MAIN, WIDGET], session=session, sleep=lambda _: None)
    assert release.endswith("/releases/r1")


def test_phone_and_watch_can_have_distinct_device_lists(monkeypatch, tmp_path):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    monkeypatch.setenv("IOS_ADHOC_DEVICE_UDIDS", ",".join([DEVICE, OTHER_DEVICE]))
    bundles = [MAIN, WIDGET, WATCH, WATCH_WIDGET]
    ipa = make_ipa(tmp_path, bundles)
    assert adhoc.verify_ipa(ipa, bundles)["CFBundleIdentifier"] == MAIN


def test_even_an_incomplete_project_cannot_omit_the_widget(monkeypatch, tmp_path):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    with pytest.raises(adhoc.AdHocError, match="widget"):
        adhoc.verify_ipa(make_ipa(tmp_path, [MAIN]), [MAIN])


@pytest.mark.parametrize("changes", [
    {"profiles": {WIDGET: {"ProvisionedDevices": [OTHER_DEVICE]}}},
    {"profiles": {WATCH: {"Entitlements": profile(WATCH)["Entitlements"]}}},
    {"profiles": {WATCH_WIDGET: {"ProvisionedDevices": [DEVICE]}}},
    {"metadata": {WATCH: {"WKCompanionAppBundleIdentifier": "wrong"}}},
    {"metadata": {WATCH: {"WKApplication": False}}},
    {"metadata": {WATCH: {"CFBundleShortVersionString": "1.3.64"}}},
    {"metadata": {WATCH: {"CFBundleVersion": "602"}}},
    {"metadata": {WIDGET: {"CFBundleVersion": "602"}}},
    {"metadata": {WIDGET: {"CFBundleIdentifier": DEVICE}}},
])
def test_invalid_bundle_or_profile_blocks_upload(monkeypatch, tmp_path, changes):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    monkeypatch.setenv("FIREBASE_REQUIRED_TESTER_EMAIL", "one@example.com")
    bundles = [MAIN, WIDGET, WATCH, WATCH_WIDGET]
    session = Session()
    with pytest.raises(adhoc.AdHocError) as error:
        adhoc.upload(make_ipa(tmp_path, bundles, **changes), bundles, session=session)
    assert DEVICE not in str(error.value) and OTHER_DEVICE not in str(error.value)
    assert session.requests == []


@pytest.mark.parametrize("release", [
    {"buildVersion": "602"}, {"displayVersion": "1.3.66"}, {"name": "projects/other/apps/a/releases/1"},
    {"buildVersion": None}, {"name": f"projects/123456/apps/{APP_ID}/releases/r1:distribute"},
])
def test_wrong_firebase_release_stops_before_distribution(monkeypatch, tmp_path, release):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    monkeypatch.setenv("FIREBASE_REQUIRED_TESTER_EMAIL", "one@example.com")
    session = Session(**release)
    with pytest.raises(adhoc.AdHocError, match="Firebase release did not match"):
        adhoc.upload(make_ipa(tmp_path), [MAIN, WIDGET], session=session, sleep=lambda _: None)
    assert [call[0] for call in session.requests] == ["POST", "GET"]


def test_no_implicit_test_group(monkeypatch, tmp_path):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    session = Session()
    with pytest.raises(adhoc.AdHocError, match="testers"):
        adhoc.upload(make_ipa(tmp_path), [MAIN, WIDGET], session=session)
    assert session.requests == []


def test_provisioning_verifies_phone_and_watch_device_coverage(monkeypatch, tmp_path):
    monkeypatch.setattr(adhoc, "decode_profile", plistlib.loads)
    mapping = {}
    for bundle in [MAIN, WIDGET, WATCH]:
        data = profile(bundle)
        if bundle == WATCH:
            data["Entitlements"]["com.apple.developer.healthkit"] = True
            data["ProvisionedDevices"] = [OTHER_DEVICE]
        path = tmp_path / f"{bundle}.mobileprovision"
        path.write_bytes(plistlib.dumps(data))
        mapping[bundle] = str(path)
    adhoc.verify_profiles(mapping, [DEVICE, OTHER_DEVICE])
    with pytest.raises(adhoc.AdHocError, match="missing 1 requested") as error:
        adhoc.verify_profiles(mapping, [DEVICE, OTHER_DEVICE, "00000000-0000000000000003"])
    assert "00000000-0000000000000003" not in str(error.value)


def test_only_temporary_fastlane_output_can_be_uploaded(tmp_path, monkeypatch):
    monkeypatch.setattr(adhoc.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(adhoc.AdHocError):
        adhoc.exported_ipa()
    export = tmp_path / "randomtimer-adhoc-test"
    export.mkdir()
    monkeypatch.chdir(export)
    with pytest.raises(adhoc.AdHocError):
        adhoc.exported_ipa()
    actual = export / "RandomTimer-adhoc.ipa"
    actual.write_bytes(b"fixture")
    assert adhoc.exported_ipa() == actual.resolve()
    other = export / "previous.ipa"
    actual.rename(other)
    actual.symlink_to(other)
    with pytest.raises(adhoc.AdHocError):
        adhoc.exported_ipa()
