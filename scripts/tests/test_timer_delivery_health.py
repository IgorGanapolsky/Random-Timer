import base64
from datetime import datetime, timedelta, timezone
import plistlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import timer_delivery_health as health  # noqa: E402


@pytest.fixture
def firebase(monkeypatch):
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", "shared")
    monkeypatch.setenv("FIREBASE_IOS_SERVICE_ACCOUNT_JSON", "dedicated")
    monkeypatch.setenv("FIREBASE_ANDROID_APP_ID", "1:123:android:abcd")
    monkeypatch.setattr(health.dist, "firebase_config", lambda: (b"", "1:456:ios:dcba"))
    monkeypatch.setattr(health, "_token", lambda app_id, account: account)


def test_apps_checked_independently_and_logs_redacted(firebase, capsys):
    accounts = []

    def get(url, **kwargs):
        assert kwargs["params"]["pageSize"] == 1
        assert kwargs["params"]["fields"] == "releases(displayVersion,buildVersion)"
        accounts.append(kwargs["headers"]["Authorization"])
        if "ios" in url:
            return SimpleNamespace(status_code=403, text="private")
        release = {"displayVersion": "1.3.65", "buildVersion": "522", "downloadUrl": "private"}
        return SimpleNamespace(status_code=200, json=lambda: {"releases": [release]})

    assert not health.firebase_health(get)
    assert accounts == ["Bearer dedicated", "Bearer shared"]
    assert capsys.readouterr().out.splitlines() == ["Firebase ios HTTP_403", "Firebase android READ_OK 1.3.65 (522)"]


def test_empty_releases_and_untrusted_errors(firebase, monkeypatch, capsys):
    monkeypatch.delenv("FIREBASE_IOS_SERVICE_ACCOUNT_JSON")

    def get(url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer shared"
        if "ios" in url:
            raise RuntimeError("private")
        return SimpleNamespace(status_code=200, json=lambda: {})

    assert not health.firebase_health(get)
    assert capsys.readouterr().out.splitlines() == ["Firebase ios UNVERIFIED_ACCESS", "Firebase android READ_OK_NO_RELEASE"]


@pytest.mark.parametrize("version,ok", [("1.3.65", True), ("private\n::warning::", False)])
def test_versions_sanitized(firebase, version, ok, capsys):
    def get(*args, **kwargs):
        return SimpleNamespace(status_code=200, json=lambda: {"releases": [{"displayVersion": version, "buildVersion": "522"}]})

    assert health.firebase_health(get) == ok
    assert "private" not in capsys.readouterr().out


@pytest.fixture
def project(tmp_path):
    target = tmp_path / "RandomTimerWatch"
    target.mkdir()
    (target / "Info.plist").write_bytes(plistlib.dumps({
        "WKCompanionAppBundleIdentifier": health.dist.MAIN_BUNDLE, "WKApplication": True,
    }))
    (target / "RandomTimerWatch.entitlements").write_bytes(plistlib.dumps({"com.apple.developer.healthkit": True}))
    project = tmp_path / "RandomTimer.xcodeproj/project.pbxproj"
    project.parent.mkdir()
    config = """isa = XCBuildConfiguration; buildSettings = {
    PRODUCT_BUNDLE_IDENTIFIER = com.igorganapolsky.randomtimer.watchkitapp;
    SDKROOT = watchos;
    CODE_SIGN_ENTITLEMENTS = RandomTimerWatch/RandomTimerWatch.entitlements;
    INFOPLIST_FILE = RandomTimerWatch/Info.plist;
    }; name = """
    project.write_text("RandomTimerWatch.app in Embed Watch Content\n" + config + "Debug;\n" + config + "Release;")
    return tmp_path


@pytest.mark.parametrize("registered,capability,profile,ok", [
    (True, True, True, True), (False, True, True, False), (True, False, True, False), (True, True, False, False),
])
def test_watch_read_only_coverage(project, monkeypatch, capsys, registered, capability, profile, ok):
    class Client:
        def get_all(self, path, params=None):
            if path == "/bundleIds":
                assert params == {"filter[identifier]": health.WATCH_ID}
                return [{"id": "private", "attributes": {"identifier": health.WATCH_ID}}] if registered else []
            assert path == "/bundleIds/private/bundleIdCapabilities"
            return [{"attributes": {"capabilityType": "HEALTHKIT"}}] if capability else []

    coverage = {health.dist.MAIN_BUNDLE, health.WIDGET_ID}
    if profile:
        coverage.add(health.WATCH_ID)
    monkeypatch.setattr(health, "active_adhoc_bundles", lambda client: coverage)
    assert health.watch_health(Client, project) == ok
    out = capsys.readouterr().out
    assert "private" not in out and "install UNVERIFIED" in out


def test_missing_or_broken_watch_and_apple_outage(project, capsys):
    path = project / "RandomTimer.xcodeproj/project.pbxproj"
    path.write_text(path.read_text().replace("Release;", "Unknown;"))
    assert health.watch_project(project) == "INVALID_TARGET"
    path.write_text("No target")

    def unavailable():
        raise RuntimeError("private")

    assert not health.watch_health(unavailable, project)
    assert capsys.readouterr().out.splitlines() == ["Watch project NOT_IN_DEVELOP", "Apple signing UNVERIFIED"]


@pytest.mark.parametrize("watch,missing,http,ok", [
    (False, None, 200, True), (True, None, 200, True), (True, "watch", 200, False),
    (False, "widget", 200, False), (False, "phone", 200, False), (False, None, 403, False),
])
def test_first_ios_release_needs_available_access_and_profiles(
        project, firebase, monkeypatch, watch, missing, http, ok, capsys):
    if not watch:
        (project / "RandomTimer.xcodeproj/project.pbxproj").write_text("Phone and widget")
    ids = {"phone": health.dist.MAIN_BUNDLE, "widget": health.WIDGET_ID}
    if watch:
        ids["watch"] = health.WATCH_ID
    ids.pop(missing, None)
    monkeypatch.setattr(health, "active_adhoc_bundles", lambda client: set(ids.values()))

    class Apple:
        def get_all(self, path, params=None):
            assert watch
            if path == "/bundleIds":
                return [{"id": "private", "attributes": {"identifier": health.WATCH_ID}}]
            assert path == "/bundleIds/private/bundleIdCapabilities"
            return [{"attributes": {"capabilityType": "HEALTHKIT"}}]

    urls = []

    def get(url, **kwargs):
        urls.append(url)
        return SimpleNamespace(status_code=http, json=lambda: {})

    assert health.ios_preflight(get, Apple, project) == ok
    assert len(urls) == 1 and ":ios:" in urls[0]
    assert "android" not in capsys.readouterr().out


@pytest.mark.parametrize("bad", [
    None, "expired_apple", "expired_cms", "other_team", "no_healthkit", "development",
    "no_devices", "wrong_type", "inactive", "missing_content", "invalid_cms",
])
def test_authenticated_profile_validation(monkeypatch, bad):
    team = health.TEAM_ID
    monkeypatch.setenv("APPLE_TEAM_ID", team)
    now = datetime.now(timezone.utc)
    future, past = now + timedelta(days=3), now - timedelta(days=3)
    raw_profile = {
        "ExpirationDate": past if bad == "expired_cms" else future,
        "TeamIdentifier": ["OTHER" if bad == "other_team" else team],
        "ApplicationIdentifierPrefix": [team],
        "ProvisionedDevices": [] if bad == "no_devices" else ["12345678-1234567890ABCDEF"],
        "Entitlements": {
            "get-task-allow": bad == "development",
            "application-identifier": f"{team}.{health.WATCH_ID}",
            "com.apple.developer.healthkit": bad != "no_healthkit",
        },
    }

    def decode(data):
        assert data == b"cms"
        if bad == "invalid_cms":
            raise health.dist.AdHocError("invalid fixture")
        return raw_profile

    monkeypatch.setattr(health.dist, "decode_profile", decode)
    attrs = {
        "profileType": "IOS_APP_STORE" if bad == "wrong_type" else "IOS_APP_ADHOC",
        "profileState": "INVALID" if bad == "inactive" else "ACTIVE",
        "expirationDate": (past if bad == "expired_apple" else future).isoformat(),
        "profileContent": base64.b64encode(b"cms").decode(),
    }
    if bad == "missing_content":
        attrs.pop("profileContent")

    class Apple:
        def get_all(self, path, params=None):
            assert path == "/profiles" and "profileContent" in params["fields[profiles]"]
            return [{"attributes": attrs}]

    assert health.active_adhoc_bundles(Apple()) == (set() if bad else {health.WATCH_ID})


def test_requires_a_compatible_pair_among_active_profiles(monkeypatch):
    records = []
    for label in ("phone", "different", "matching"):
        records.append({"attributes": {
            "profileType": "IOS_APP_ADHOC", "profileState": "ACTIVE",
            "expirationDate": "2999-01-01T00:00:00Z",
            "profileContent": base64.b64encode(label.encode()).decode(),
        }})

    def decode(raw):
        bundle = health.dist.MAIN_BUNDLE if raw == b"phone" else health.WIDGET_ID
        return {
            "TeamIdentifier": [health.TEAM_ID],
            "Entitlements": {"application-identifier": f"{health.TEAM_ID}.{bundle}"},
            "devices": {"second" if raw == b"different" else "first"},
        }

    monkeypatch.setattr(health.dist, "decode_profile", decode)
    monkeypatch.setattr(health.dist, "check_profile", lambda profile, bundle: profile["devices"])
    client = SimpleNamespace(get_all=lambda *args, **kwargs: records)
    assert health.active_adhoc_bundles(client) == {health.dist.MAIN_BUNDLE, health.WIDGET_ID}
    records.pop()
    with pytest.raises(health.dist.AdHocError, match="coverage"):
        health.active_adhoc_bundles(client)
