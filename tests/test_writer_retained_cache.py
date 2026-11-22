# ruff: noqa: F811
"""The retained cache controller uses a real SDK client with simulated provider reads and writes."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from botocore.exceptions import ReadTimeoutError
from test_writer_connections import files, setup  # noqa: F401

from platform_core import writer_retained_cache as cache
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_connections import CLUSTER, POD_IDENTITY_ADDON, RetainedAwsIdentity
from platform_core.writer_operator import _private_json
from platform_core.writer_retained_recovery_execution import _invoke, _scope, claim_retained_stage

pytest_plugins = ("test_stopped_preparation_review",)


@pytest.fixture
def window(stopped, setup, tmp_path, monkeypatch, request):
    fault = getattr(request, "param", None)
    directory = tmp_path / "cache-records"
    directory.mkdir(mode=0o700)
    sent, polls, ticks = [], [], [0]

    def sleep(seconds):
        assert 0 < seconds <= 5
        ticks[0] += seconds

    monkeypatch.setattr(cache, "time", SimpleNamespace(monotonic=lambda: ticks[0], sleep=sleep))

    with stopped["freeze"]() as review:
        plan = review.plan()
        plan["paths"]["coordinator"] = str(directory)
        scope = _scope(review, plan, "2" * 40, verify_writers=True, cache_aware=True)
        reviewed = review._json("cache_review")["scope"]
        daemon = {
            "apiVersion": "apps/v1",
            "kind": "DaemonSet",
            "metadata": {
                "uid": reviewed["daemonset_uid"],
                "name": POD_IDENTITY_ADDON,
                "namespace": "kube-system",
                "generation": 27,
            },
            "spec": deepcopy(reviewed["original_daemonset_spec"]),
            "status": {
                "observedGeneration": 27,
                "numberReady": 1,
                "numberAvailable": 1,
                "updatedNumberScheduled": 1,
                "desiredNumberScheduled": 1,
            },
        }
        addon = {
            "clusterName": CLUSTER,
            "addonName": POD_IDENTITY_ADDON,
            "addonArn": reviewed["addon_arn"],
            "addonVersion": reviewed["addon_version"],
            "status": "ACTIVE",
            "health": {"issues": []},
        }
        identity = RetainedAwsIdentity(setup["selection"])
        choices = scope["credential_cache"]["requests"]
        active = []

        def send(**selected):
            operation = "apply" if not active else "restore"
            assert selected == choices[operation]
            sent.append(operation)
            active.append(operation)
            journal = directory / f"cache-{operation}-request.json"
            assert _private_json(journal)[0]["state"] == "send_claimed"
            if fault == f"lost_{operation}":
                raise ReadTimeoutError(endpoint_url="https://fixture.invalid")
            return {"update": {"id": "simulated-" + operation}}

        def new_client():
            client = identity.addon_update_client()
            monkeypatch.setattr(client, "update_addon", send)
            return client

        def describe(service, method, **kwargs):
            operation = active[-1]
            expected_id = "simulated-" + operation
            assert (service, method, kwargs) == (
                "eks",
                "describe_update",
                {"name": CLUSTER, "addonName": POD_IDENTITY_ADDON, "updateId": expected_id},
            )
            polls.append(operation)
            if fault == "timeout" or polls.count(operation) == 1:
                return {"update": {"id": expected_id, "status": "InProgress"}}
            generation = 28 if operation == "apply" else 29
            addon["configurationValues"] = choices[operation]["configurationValues"]
            daemon["metadata"]["generation"] = generation
            daemon["status"]["observedGeneration"] = generation
            daemon["status"]["numberReady"] = int(polls.count(operation) >= 3)
            daemon["spec"] = deepcopy(reviewed["original_daemonset_spec"])
            if operation == "apply":
                args = daemon["spec"]["template"]["spec"]["containers"][0]["args"]
                args.insert(0, "--max-cache-size=0")
                if fault == "extra_flag":
                    args.append("--unexpected=value")
            return {"update": {"id": expected_id, "status": "Successful"}}

        def current(selected):
            assert selected == scope
            review.current()

        account = SimpleNamespace(
            _kube=SimpleNamespace(
                identity=SimpleNamespace(
                    context={"account_id": "111122223333"}, addon_update_client=new_client
                ),
                reads=SimpleNamespace(_call=describe),
            ),
            _cache=reviewed,
            _review=review,
            _agent=lambda: (addon, daemon),
            _current=current,
        )
        controller = account._cache_window = cache.RetainedCredentialCache(account)

        def invoke(operation, receipts=None):
            name = f"{operation}_cache"

            def hook(scope, prior):
                claim_retained_stage(review, scope, name, prior)
                return controller.update(scope, operation, prior)

            return _invoke(review, scope, name, SimpleNamespace(**{name: hook}), receipts or {})

        yield SimpleNamespace(
            scope=scope,
            controller=controller,
            directory=directory,
            sent=sent,
            polls=polls,
            addon=addon,
            daemon=daemon,
            invoke=invoke,
        )


def test_native_checks_apply_and_restore_and_requires_the_active_stage(window):
    with pytest.raises(Rejected, match="active_stage_required"):
        window.controller.update(window.scope, "apply", {})
    assert window.controller.observation(window.scope)["configuration"] == {}
    assert window.sent == []
    applied = window.invoke("apply")
    assert applied["generation"] == 28 and window.polls == ["apply"] * 3
    assert window.controller.applied_observation(window.scope)["configuration"] == cache.DISABLED
    restored = window.invoke("restore", {"apply_cache": applied})
    assert restored["generation"] == 29 and window.polls == ["apply"] * 3 + ["restore"] * 3
    assert restored["daemonset_spec_sha256"] == checksum(window.daemon["spec"])
    assert json.loads(window.addon["configurationValues"]) == {}
    assert window.sent == ["apply", "restore"]


@pytest.mark.parametrize("window", ["lost_apply", "timeout", "extra_flag"], indirect=True)
def test_unverified_apply_creates_no_ownership_and_cannot_restore(window):
    with pytest.raises(Rejected):
        window.invoke("apply")
    assert not (window.directory / "cache-apply.json").exists()
    with pytest.raises(Rejected, match="apply_ownership_required"):
        window.invoke("restore")
    assert not (window.directory / "cache-restore-request.json").exists()
    assert window.sent == ["apply"]


@pytest.mark.parametrize("drift", ["generation", "specification", "journal"])
def test_restoration_refuses_to_change_an_agent_that_no_longer_matches_the_apply(window, drift):
    applied = window.invoke("apply")
    if drift == "generation":
        window.daemon["metadata"]["generation"] += 1
    elif drift == "specification":
        args = window.daemon["spec"]["template"]["spec"]["containers"][0]["args"]
        args[0:1] = ["--max-cache-size", "0"]  # same flags, different raw specification
    else:
        with (window.directory / "cache-apply-request.json").open("a") as handle:
            handle.write("\n")
    with pytest.raises(Rejected, match="owned_apply_drifted|apply_record_changed"):
        window.invoke("restore", {"apply_cache": applied})
    assert not (window.directory / "cache-restore-request.json").exists()
    assert window.sent == ["apply"]


@pytest.mark.parametrize("window", ["lost_restore"], indirect=True)
def test_restore_transport_loss_preserves_the_one_send_and_original_apply(window):
    applied = window.invoke("apply")
    journal = window.directory / "cache-restore-request.json"
    with pytest.raises(Rejected, match="response_unknown"):
        window.invoke("restore", {"apply_cache": applied})
    saved = journal.read_bytes()
    assert _private_json(journal)[0]["state"] == "response_unknown"
    assert not (window.directory / "cache-restore.json").exists()
    assert window.controller.applied_observation(window.scope)["generation"] == 28
    with pytest.raises(FileExistsError):
        window.invoke("restore", {"apply_cache": applied})
    assert saved == journal.read_bytes() and window.sent == ["apply", "restore"]
