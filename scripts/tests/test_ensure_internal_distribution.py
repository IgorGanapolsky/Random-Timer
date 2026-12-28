from __future__ import annotations

from datetime import datetime, timezone

from scripts import ensure_internal_distribution as eid

FIXED_NOW_UTC = datetime(2026, 12, 28, 15, 0, 0, tzinfo=timezone.utc)
FUTURE_EXPIRY = "2027-03-27T20:03:13-07:00"
PAST_EXPIRY = "2026-12-27T05:17:16-08:00"


def _verifier(client):
    return eid.TestFlightInternalDistributor(client=client, now_provider=lambda: FIXED_NOW_UTC)


class _FakeASCClient:
    def __init__(self):
        self.posts = []

    def get(self, path, params=None):
        if path == "/apps":
            return {"data": [{"id": "app-1"}]}
        if path == "/builds":
            return {
                "data": [
                    {
                        "id": "build-453",
                        "attributes": {
                            "version": "453",
                            "processingState": "VALID",
                            "expired": False,
                            "expirationDate": FUTURE_EXPIRY,
                        },
                        "relationships": {
                            "preReleaseVersion": {"data": {"id": "prv-1"}},
                            "buildBetaDetail": {"data": {"id": "build-453"}},
                        },
                    }
                ],
                "included": [
                    {"id": "prv-1", "type": "preReleaseVersions", "attributes": {"version": "1.3.18"}},
                    {
                        "id": "build-453",
                        "type": "buildBetaDetails",
                        "attributes": {"internalBuildState": "IN_BETA_TESTING"},
                    },
                ],
            }
        raise AssertionError(path)

    def get_all(self, path, params=None):
        if path == "/apps/app-1/betaGroups":
            return [{"id": "group-1", "attributes": {"name": "Internal Testers", "isInternalGroup": True}}]
        if path == "/betaGroups/group-1/builds":
            return [
                {
                    "id": "build-453",
                    "attributes": {
                        "version": "453",
                        "processingState": "VALID",
                        "expired": False,
                        "expirationDate": FUTURE_EXPIRY,
                    },
                }
            ]
        if path == "/betaGroups/group-1/betaTesters":
            return [{"attributes": {"email": "iganapolsky@gmail.com"}}]
        raise AssertionError(path)

    def request(self, method, path, payload=None, params=None):
        self.posts.append((method, path, payload))
        return {}


def test_ios_internal_distribution_ensures_build_visibility():
    client = _FakeASCClient()
    verifier = eid.TestFlightInternalDistributor(client=client)
    result = verifier.ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is True
    assert result["status"] == "VISIBLE"
    assert "build 453" in result["details"]
    assert client.posts == []


def test_ios_internal_distribution_fails_when_required_tester_missing():
    class _MissingTesterClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/betaTesters":
                return [{"attributes": {"email": "other@example.com"}}]
            return super().get_all(path, params)

    verifier = eid.TestFlightInternalDistributor(client=_MissingTesterClient())
    result = verifier.ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert "Required internal TestFlight testers missing" in result["details"]


def test_ios_internal_distribution_requests_expired_field():
    class _RecordingClient(_FakeASCClient):
        def __init__(self):
            super().__init__()
            self.params = []

        def get(self, path, params=None):
            self.params.append((path, dict(params or {})))
            return super().get(path, params)

        def get_all(self, path, params=None):
            self.params.append((path, dict(params or {})))
            return super().get_all(path, params)

    client = _RecordingClient()
    result = eid.TestFlightInternalDistributor(client=client).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is True
    build_fields = [params.get("fields[builds]", "") for path, params in client.params if path == "/builds"]
    group_fields = [
        params.get("fields[builds]", "") for path, params in client.params if path == "/betaGroups/group-1/builds"
    ]
    assert build_fields and all("expired" in fields.split(",") for fields in build_fields)
    assert group_fields and all("expired" in fields.split(",") for fields in group_fields)


def test_ios_internal_distribution_fails_when_valid_build_is_expired():
    """Regression: build 1.3.65 (520) was VALID but expired, and the daily check still passed."""

    class _ExpiredBuildClient(_FakeASCClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["data"][0]["attributes"]["expired"] = True
            return payload

    client = _ExpiredBuildClient()
    result = eid.TestFlightInternalDistributor(client=client).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert result["status"] == "ERROR"
    assert "EXPIRED" in result["details"]
    assert "processingState=VALID" in result["details"]
    assert client.posts == []


def test_ios_internal_distribution_fails_when_expiry_state_missing():
    class _NoExpiryClient(_FakeASCClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["data"][0]["attributes"].pop("expired", None)
            return payload

    result = eid.TestFlightInternalDistributor(client=_NoExpiryClient()).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert "expiry state" in result["details"]


def test_ios_internal_distribution_fails_when_group_has_no_unexpired_builds():
    class _ExpiredGroupBuildClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/builds":
                return [
                    {
                        "id": "build-453",
                        "attributes": {"version": "453", "processingState": "VALID", "expired": True},
                    }
                ]
            return super().get_all(path, params)

    result = eid.TestFlightInternalDistributor(client=_ExpiredGroupBuildClient()).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert "selected TestFlight build is not an unexpired VALID build" in result["details"]
    assert "Internal Testers" in result["details"]


def test_ios_internal_distribution_fails_when_selected_build_expired_in_group_but_other_build_unexpired():
    """Regression (Dot review on PR #2068): the initial lookup shows the selected build as VALID and
    not expired, but the group snapshot shows that same build ID as expired while a different
    attached build is still unexpired. The check must reject instead of false-passing."""

    class _MixedSnapshotClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/builds":
                return [
                    {
                        "id": "build-453",
                        "attributes": {"version": "453", "processingState": "VALID", "expired": True},
                    },
                    {
                        "id": "build-452",
                        "attributes": {"version": "452", "processingState": "VALID", "expired": False},
                    },
                ]
            return super().get_all(path, params)

    client = _MixedSnapshotClient()
    result = eid.TestFlightInternalDistributor(client=client).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert result["status"] == "ERROR"
    assert "selected TestFlight build is not an unexpired VALID build" in result["details"]
    assert "Internal Testers" in result["details"]
    assert "selected build 453: processingState=VALID, expired=True" in result["details"]
    assert client.posts == []


def test_ios_internal_distribution_fails_when_selected_build_not_valid_in_group_snapshot():
    class _InvalidSelectedInGroupClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/builds":
                return [
                    {
                        "id": "build-453",
                        "attributes": {"version": "453", "processingState": "PROCESSING", "expired": False},
                    },
                    {
                        "id": "build-452",
                        "attributes": {"version": "452", "processingState": "VALID", "expired": False},
                    },
                ]
            return super().get_all(path, params)

    result = eid.TestFlightInternalDistributor(client=_InvalidSelectedInGroupClient()).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert "selected build 453: processingState=PROCESSING, expired=False" in result["details"]


def test_ios_internal_distribution_fails_when_group_has_no_builds_attached():
    class _EmptyGroupClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/builds":
                return []
            return super().get_all(path, params)

    result = eid.TestFlightInternalDistributor(client=_EmptyGroupClient()).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert "missing from TestFlight group 'Internal Testers'" in result["details"]


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload
        self.status_code = 200
        self.text = "{}"

    def json(self):
        return self._payload


class _FakeRequests:
    def __init__(self):
        self.calls = []

    def request(self, method, url, headers=None, params=None, json=None, timeout=None):
        self.calls.append((method, url, params, json))
        if url.endswith("/releases"):
            return _FakeResponse(
                {
                    "releases": [
                        {
                            "name": "projects/712918404489/apps/1:712918404489:android:abc/releases/rel-1",
                            "displayVersion": "1.3.18",
                            "buildVersion": "557",
                            "createTime": "2026-04-09T12:00:00Z",
                        }
                    ]
                }
            )
        if url.endswith(":distribute"):
            return _FakeResponse({})
        if url.endswith("/testers"):
            return _FakeResponse({"testers": [{"email": "iganapolsky@gmail.com"}]})
        if url.endswith("/groups/internal-testers"):
            return _FakeResponse({"name": "projects/712918404489/groups/internal-testers", "testerCount": 1, "releaseCount": 4})
        raise AssertionError(url)


class _FakeRequestsWithoutProjectTesters(_FakeRequests):
    def request(self, method, url, headers=None, params=None, json=None, timeout=None):
        if url.endswith("/testers"):
            return _FakeResponse({"testers": []})
        return super().request(method, url, headers=headers, params=params, json=json, timeout=timeout)


class _FakeRequestsWithEmptyGroup(_FakeRequests):
    def request(self, method, url, headers=None, params=None, json=None, timeout=None):
        if url.endswith("/groups/internal-testers"):
            return _FakeResponse({"name": "projects/712918404489/groups/internal-testers", "testerCount": 0, "releaseCount": 4})
        return super().request(method, url, headers=headers, params=params, json=json, timeout=timeout)


def _firebase_verifier(fake_requests):
    verifier = eid.FirebaseInternalDistributor(
        app_id="1:712918404489:android:abc",
        service_account_key="{}",
        requests_module=fake_requests,
    )
    verifier._get_token = lambda: "token"
    return verifier


def _ensure_firebase(
    fake_requests,
    *,
    group_aliases=None,
    tester_emails=None,
    required_testers=None,
):
    return _firebase_verifier(fake_requests).ensure(
        build_version="557",
        display_version="1.3.18",
        group_aliases=group_aliases if group_aliases is not None else ["internal-testers"],
        tester_emails=tester_emails if tester_emails is not None else ["iganapolsky@gmail.com"],
        required_testers=required_testers if required_testers is not None else ["iganapolsky@gmail.com"],
    )


def test_firebase_internal_distribution_distributes_and_verifies():
    fake_requests = _FakeRequests()
    result = _ensure_firebase(fake_requests)

    assert result["passed"] is True
    assert result["status"] == "VISIBLE"
    assert "internal-testers" in result["details"]
    assert any(call[1].endswith(":distribute") for call in fake_requests.calls)


def test_firebase_internal_distribution_allows_project_tester_list_propagation_delay():
    result = _ensure_firebase(_FakeRequestsWithoutProjectTesters())

    assert result["passed"] is True
    assert result["status"] == "VISIBLE"
    assert "project tester list pending" in result["details"]
    assert "direct tester distribution accepted for 1 tester" in result["details"]


def test_firebase_internal_distribution_allows_empty_group_when_direct_tester_delivery_succeeded():
    result = _ensure_firebase(_FakeRequestsWithEmptyGroup())

    assert result["passed"] is True
    assert result["status"] == "VISIBLE"
    assert "group warnings: Firebase group 'internal-testers' has no testers" in result["details"]
    assert "direct tester distribution accepted for 1 tester" in result["details"]


def test_firebase_internal_distribution_fails_when_required_tester_not_distributed_or_visible():
    result = _ensure_firebase(
        _FakeRequestsWithoutProjectTesters(),
        tester_emails=["other@example.com"],
        required_testers=["iganapolsky@gmail.com"],
    )

    assert result["passed"] is False
    assert "not included in direct distribution" in result["details"]


def test_firebase_internal_distribution_fails_without_visibility_targets():
    result = _ensure_firebase(
        _FakeRequests(),
        group_aliases=[],
        tester_emails=[],
        required_testers=[],
    )

    assert result["passed"] is False
    assert "no tester emails or group aliases" in result["details"]


def _build(
    build_id,
    number,
    state="VALID",
    expired=False,
    expiration_date=FUTURE_EXPIRY,
    version="1.3.18",
):
    attrs = {"version": number, "processingState": state}
    if expired is not None:
        attrs["expired"] = expired
    if expiration_date is not None:
        attrs["expirationDate"] = expiration_date
    return {
        "id": build_id,
        "attributes": attrs,
        "relationships": {
            "preReleaseVersion": {"data": {"id": "prv-1"}},
            "buildBetaDetail": {"data": {"id": build_id}},
        },
    }


def _beta_detail(build_id, state="IN_BETA_TESTING"):
    return {
        "id": build_id,
        "type": "buildBetaDetails",
        "attributes": {"internalBuildState": state},
    }


class _PendingNewestClient(_FakeASCClient):
    """Newest upload 454 is still PROCESSING; older 453 is VALID, unexpired and attached."""

    older_expired = False
    older_expiration_date = FUTURE_EXPIRY
    older_internal_beta_state = "IN_BETA_TESTING"
    older_attached = True

    def get(self, path, params=None):
        if path == "/builds":
            return {
                "data": [
                    _build("build-454", "454", state="PROCESSING"),
                    _build(
                        "build-453",
                        "453",
                        expired=self.older_expired,
                        expiration_date=self.older_expiration_date,
                    ),
                ],
                "included": [
                    {"id": "prv-1", "type": "preReleaseVersions", "attributes": {"version": "1.3.18"}},
                    _beta_detail("build-454", "PROCESSING"),
                    _beta_detail("build-453", self.older_internal_beta_state),
                ],
            }
        return super().get(path, params)

    def get_all(self, path, params=None):
        if path == "/betaGroups/group-1/builds":
            rows = [
                {
                    "id": "build-453",
                    "attributes": {
                        "version": "453",
                        "processingState": "VALID",
                        "expired": self.older_expired,
                        "expirationDate": self.older_expiration_date,
                    },
                }
            ]
            return rows if self.older_attached else []
        return super().get_all(path, params)


def _ensure(client, *, allow_older_available_fallback=True):
    return _verifier(client).ensure(
        marketing_version="1.3.18",
        groups=["Internal Testers"],
        required_testers=["iganapolsky@gmail.com"],
        allow_older_available_fallback=allow_older_available_fallback,
    )


def test_pending_newest_upload_does_not_hide_older_available_attached_build():
    client = _PendingNewestClient()
    result = _ensure(client)

    assert result["passed"] is True
    assert result["status"] == "VISIBLE"
    assert "build 453" in result["details"]
    assert client.posts == []


def test_pending_newest_upload_does_not_fall_back_to_expired_older_build():
    class _ExpiredOlder(_PendingNewestClient):
        older_expired = True

    client = _ExpiredOlder()
    result = _ensure(client)

    assert result["passed"] is False
    assert client.posts == []


def test_pending_newest_upload_fails_when_older_build_not_attached():
    class _UnattachedOlder(_PendingNewestClient):
        older_attached = False

    result = _ensure(_UnattachedOlder())

    assert result["passed"] is False


def test_expired_newest_valid_build_does_not_fall_back_to_older_build():
    class _ExpiredNewest(_PendingNewestClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["data"][0] = _build("build-454", "454", expired=True)
            return payload

    result = _ensure(_ExpiredNewest())

    assert result["passed"] is False
    assert "EXPIRED" in result["details"]


def test_verifier_rejects_non_internal_group_without_post():
    class _ExternalGroupClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/apps/app-1/betaGroups":
                return [{"id": "group-1", "attributes": {"name": "Internal Testers", "isInternalGroup": False}}]
            return super().get_all(path, params)

    client = _ExternalGroupClient()
    result = _ensure(client)

    assert result["passed"] is False
    assert "not an internal group" in result["details"]
    assert client.posts == []


def test_post_upload_receipt_does_not_fall_back_to_older_build_by_default():
    """CodeRabbit on 1efb17c8: a delivery receipt must verify the newest upload, not an older build."""
    client = _PendingNewestClient()
    result = _ensure(client, allow_older_available_fallback=False)

    assert result["passed"] is False
    assert "build 453" not in result["details"]
    assert client.posts == []


def test_cli_fallback_flag_is_opt_in(monkeypatch):
    seen = {}

    class _Recorder:
        def ensure(self, **kwargs):
            seen.update(kwargs)
            return {"passed": True, "status": "VISIBLE", "details": "ok"}

    monkeypatch.setattr(eid, "TestFlightInternalDistributor", _Recorder)
    base = ["--platform", "ios", "--ios-version", "1.3.18", "--ios-groups", "Internal Testers"]
    monkeypatch.setattr(eid.sys, "argv", ["ensure_internal_distribution.py", *base])
    assert eid.main() == 0
    assert seen["allow_older_available_fallback"] is False

    monkeypatch.setattr(
        eid.sys, "argv", ["ensure_internal_distribution.py", *base, "--ios-allow-older-available-fallback"]
    )
    assert eid.main() == 0
    assert seen["allow_older_available_fallback"] is True


def test_fallback_reads_each_group_snapshot_once():
    class _CountingPendingClient(_PendingNewestClient):
        def __init__(self):
            super().__init__()
            self.group_build_reads = 0

        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["data"][1:1] = [_build(f"build-mid-{i}", str(440 + i)) for i in range(5)]
            return payload

        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/builds":
                self.group_build_reads += 1
            return super().get_all(path, params)

    client = _CountingPendingClient()
    result = _ensure(client)

    assert result["passed"] is True
    # One read per candidate during the search would be 6; cached search plus final verification is 2.
    assert client.group_build_reads <= 2


def test_ios_internal_distribution_requests_expiration_date_and_build_beta_detail():
    class _RecordingClient(_FakeASCClient):
        def __init__(self):
            super().__init__()
            self.params = []

        def get(self, path, params=None):
            self.params.append((path, dict(params or {})))
            return super().get(path, params)

        def get_all(self, path, params=None):
            self.params.append((path, dict(params or {})))
            return super().get_all(path, params)

    client = _RecordingClient()
    result = _ensure(client, allow_older_available_fallback=False)

    assert result["passed"] is True
    build_calls = [params for path, params in client.params if path == "/builds"]
    group_calls = [params for path, params in client.params if path == "/betaGroups/group-1/builds"]
    assert build_calls
    assert "expirationDate" in build_calls[0]["fields[builds]"].split(",")
    assert "buildBetaDetail" in build_calls[0]["include"].split(",")
    assert "internalBuildState" in build_calls[0]["fields[buildBetaDetails]"].split(",")
    assert group_calls
    assert "expirationDate" in group_calls[0]["fields[builds]"].split(",")


def test_ios_internal_distribution_fails_when_expiration_date_missing_or_past():
    class _MissingExpDateClient(_FakeASCClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["data"][0]["attributes"].pop("expirationDate", None)
            return payload

    res_missing = _ensure(_MissingExpDateClient(), allow_older_available_fallback=False)
    assert res_missing["passed"] is False
    assert "missing expirationDate" in res_missing["details"]

    class _PastExpDateClient(_FakeASCClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["data"][0]["attributes"]["expirationDate"] = PAST_EXPIRY
            return payload

    res_past = _ensure(_PastExpDateClient(), allow_older_available_fallback=False)
    assert res_past["passed"] is False
    assert "in the past" in res_past["details"]


def test_ios_internal_distribution_fails_when_group_snapshot_expiration_date_in_past():
    class _PastGroupExpClient(_FakeASCClient):
        def get_all(self, path, params=None):
            if path == "/betaGroups/group-1/builds":
                return [
                    {
                        "id": "build-453",
                        "attributes": {
                            "version": "453",
                            "processingState": "VALID",
                            "expired": False,
                            "expirationDate": PAST_EXPIRY,
                        },
                    }
                ]
            return super().get_all(path, params)

    result = _ensure(_PastGroupExpClient(), allow_older_available_fallback=False)
    assert result["passed"] is False
    assert "selected TestFlight build is not an unexpired VALID build" in result["details"]


def test_ios_internal_distribution_fails_when_internal_beta_state_blocked_or_missing():
    class _BlockedBetaStateClient(_FakeASCClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["included"][1]["attributes"]["internalBuildState"] = "MISSING_EXPORT_COMPLIANCE"
            return payload

    res_blocked = _ensure(_BlockedBetaStateClient(), allow_older_available_fallback=False)
    assert res_blocked["passed"] is False
    assert "MISSING_EXPORT_COMPLIANCE" in res_blocked["details"]

    class _MissingBetaDetailClient(_FakeASCClient):
        def get(self, path, params=None):
            payload = super().get(path, params)
            if path == "/builds":
                payload["included"] = [item for item in payload["included"] if item["type"] != "buildBetaDetails"]
            return payload

    res_missing = _ensure(_MissingBetaDetailClient(), allow_older_available_fallback=False)
    assert res_missing["passed"] is False
    assert "internalBuildState=None" in res_missing["details"]


def test_pending_newest_upload_skips_older_build_with_blocked_beta_state_or_past_expiry():
    class _BlockedOlder(_PendingNewestClient):
        older_internal_beta_state = "EXPIRED"

    assert _ensure(_BlockedOlder())["passed"] is False

    class _PastExpiryOlder(_PendingNewestClient):
        older_expiration_date = PAST_EXPIRY

    assert _ensure(_PastExpiryOlder())["passed"] is False


def test_verifier_has_no_mutating_group_attach_helper():
    assert not hasattr(eid.TestFlightInternalDistributor, "_ensure_build_in_group")
