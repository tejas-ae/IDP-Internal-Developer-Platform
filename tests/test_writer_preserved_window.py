"""Exercise the launcher and retained cache receipts with simulated EKS effects."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from platform_core import writer_preserved_window as launcher
from platform_core import writer_retained_cache as cache
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected


@pytest.fixture
def scenario(tmp_path, monkeypatch, request):
    fault = getattr(request, "param", None)
    root = tmp_path.resolve()
    cloud = root / ".local/cloud"
    cloud.mkdir(parents=True, mode=0o700)
    probe = launcher.PreservedWriterWindow.__new__(launcher.PreservedWriterWindow)
    probe._review = SimpleNamespace(path=root / "historical.json", digest="f" * 64, current=lambda: None)
    marker = probe._review.path
    marker.write_bytes(b"historical receipt")
    probe._cache = {
        "addon_arn": f"arn:aws:eks:us-east-1:111122223333:addon/{cache.CLUSTER}/{cache.POD_IDENTITY_ADDON}/fixture",
        "addon_version": cache.AGENT_VERSION,
        "daemonset_uid": "fixture-daemonset",
        "original_daemonset_spec": {"template": {"spec": {"containers": [{"args": ["--port=80"]}]}}},
    }
    probe._cache_pin = checksum(probe._cache)
    prep = SimpleNamespace(
        selection=SimpleNamespace(root=root),
        binding={},
        directory=cloud / "operator",
        claim_path=cloud / "operator.claim",
    )
    probe.delivery = SimpleNamespace(preparation=prep, _directory_path=lambda _: cloud / "delivery")
    addon = {
        "addonName": cache.POD_IDENTITY_ADDON,
        "clusterName": cache.CLUSTER,
        "addonArn": probe._cache["addon_arn"],
        "addonVersion": cache.AGENT_VERSION,
        "health": {"issues": []},
        "status": "ACTIVE",
    }
    daemon = {
        "apiVersion": "apps/v1",
        "kind": "DaemonSet",
        "metadata": {
            "uid": probe._cache["daemonset_uid"],
            "generation": 41,
            "name": cache.POD_IDENTITY_ADDON,
            "namespace": "kube-system",
        },
        "status": {
            "numberReady": 1,
            "numberAvailable": 1,
            "desiredNumberScheduled": 1,
            "updatedNumberScheduled": 1,
            "observedGeneration": 41,
        },
        "spec": deepcopy(probe._cache["original_daemonset_spec"]),
    }
    calls = []

    def describe(service, method, **kwargs):
        assert service == "eks" and method == "describe_update"
        return {"update": {"id": kwargs["updateId"], "status": "Successful"}}

    probe._kube = SimpleNamespace(
        identity=SimpleNamespace(
            context={"account_id": "111122223333"},
            addon_update_client=lambda: SimpleNamespace(close=lambda: None),
        ),
        reads=SimpleNamespace(_call=describe),
        _current=lambda: None,
        selected_base_url="https://fixture.invalid",
        tls=True,
    )
    probe.code = SimpleNamespace(source_commit="c" * 40)
    probe.client = probe.resources = probe.deployment = probe.tls_context = None
    probe.attachment_options, probe._attachment_pin = {}, checksum({})
    probe._agent = lambda: (addon, daemon)
    if fault == "default_drift":
        daemon["metadata"]["generation"] += 1
    probe._authority = probe._scope = probe._http = None
    probe._cache_window = cache.RetainedCredentialCache(probe)
    proposal = {
        "source_commit": "c" * 40,
        "installation_receipt_sha256": "a" * 64,
        "fixture_digest": "sha256:" + "e" * 64,
        "bounds": deepcopy(launcher.BOUNDS),
        "execution_authorized": False,
        "deadlines_seconds": {"publisher_bootstrap": 120, "runner_startup": 60, "runner_release_wait": 240},
    }
    proposal["cache"] = cache.cache_scope(proposal, probe._cache, 41)
    probe._fresh_scope = lambda: proposal
    probe._owners = probe._components()

    def preflight(scope):
        assert scope == proposal
        if fault == "changed_preflight":
            raise Rejected("fixture_fresh_scope_changed")

    probe.preflight = preflight
    key = "writer-preserved-window-" + proposal["installation_receipt_sha256"]
    entry, result_path = (cloud / (key + suffix) for suffix in (".entry.json", ".progress.json"))
    cache_dir = cloud / (key + ".cache")

    def dispatch(client, request, path, guard, *, response_guard):
        applying = json.loads(request["configurationValues"]) == cache.DISABLED
        phase = "apply" if applying else "restore"
        assert entry.is_file() and path == cache_dir / f"cache-{phase}-request.json"
        assert request == proposal["cache"]["requests"][phase]
        guard()
        calls.append(phase)
        state = "response_unknown" if fault == f"lost_{phase}" else "returned"
        journal = {
            "state": state,
            "send_claimed": True,
            "request_sha256": checksum(request),
            "update_id": phase,
        }
        launcher._exclusive_json(path, journal)
        if state == "response_unknown":
            raise Rejected("simulated_transport_loss")
        addon["configurationValues"] = request["configurationValues"]
        generation = 42 if applying else 43
        daemon["metadata"]["generation"] = daemon["status"]["observedGeneration"] = generation
        daemon["spec"] = deepcopy(probe._cache["original_daemonset_spec"])
        if applying:
            daemon["spec"]["template"]["spec"]["containers"][0]["args"].append("--max-cache-size=0")
        response_guard()
        return {"id": phase}

    def writer(*args, cache_guard, **kwargs):
        calls.append("writer")
        cache_guard()
        if fault == "drift":
            daemon["metadata"]["generation"] += 1
        if fault in {"writer_error", "drift"}:
            raise Rejected("simulated_writer_stop")
        return deepcopy(launcher.COUNTS)

    monkeypatch.setattr(cache, "dispatch_cache_update_once", dispatch)
    monkeypatch.setattr(launcher, "verify_preserved_writers", writer)
    proposal_path, approval_path = (root / name for name in ("proposal.json", "approval.json"))
    durable_save(proposal_path, proposal)
    durable_save(
        approval_path,
        {
            "scope_sha256": checksum(proposal) if fault != "wrong_approval" else "d" * 64,
            "controller_sha256": launcher.controller_sha256(),
            "workflow_source_commit": proposal["source_commit"],
            "explicit_owner_approval": True,
        },
    )

    def execute():
        from platform_core.writer_operator import _private_json

        return launcher.execute_preserved_window(
            probe,
            proposal_path,
            _private_json(proposal_path)[1],
            approval_path,
            _private_json(approval_path)[1],
        )

    return SimpleNamespace(
        probe=probe,
        calls=calls,
        entry=entry,
        progress=result_path,
        cache=cache_dir,
        execute=execute,
        marker=marker,
        fault=fault,
    )


@pytest.mark.parametrize(
    ("scenario", "calls", "restoration"),
    [
        (None, ["apply", "writer", "restore"], "verified"),
        ("writer_error", ["apply", "writer", "restore"], "verified"),
        ("lost_apply", ["apply"], "requires_review"),
        ("lost_restore", ["apply", "writer", "restore"], "requires_review"),
        ("drift", ["apply", "writer"], "requires_review"),
        ("default_drift", [], "not_started"),
    ],
    indirect=["scenario"],
)
def test_one_attempt_restores_only_while_it_owns_the_acknowledged_change(scenario, calls, restoration):
    if scenario.fault is None:
        result = scenario.execute()
        assert result["state"] == "writer_verification_observed"
    else:
        with pytest.raises(Rejected, match="stopped_requires_review"):
            scenario.execute()
        result = json.loads(scenario.progress.read_text())
        assert result["state"] == "stopped_requires_review"
        if scenario.fault == "writer_error":
            assert result["failed_stage"] == "verify_writers"
    assert result["cache_restoration"] == restoration
    assert scenario.calls == calls
    before = {p: p.read_bytes() for p in scenario.cache.iterdir()}
    with pytest.raises(Rejected, match="already_entered"):
        scenario.execute()
    assert scenario.calls == calls
    assert {p: p.read_bytes() for p in scenario.cache.iterdir()} == before
    assert scenario.marker.read_bytes() == b"historical receipt"


@pytest.mark.parametrize("scenario", ["wrong_approval"], indirect=True)
def test_wrong_approval_stops_before_claim(scenario):
    with pytest.raises(Rejected, match="approval_scope_mismatch"):
        scenario.execute()
    assert scenario.calls == [] and not scenario.entry.exists() and not scenario.cache.exists()


@pytest.mark.parametrize("scenario", ["changed_preflight"], indirect=True)
def test_stale_preflight_retains_entry_without_cache_writes(scenario):
    with pytest.raises(Rejected, match="stopped_requires_review"):
        scenario.execute()
    assert json.loads(scenario.progress.read_text())["failed_stage"] == "read_only_preflight"
    assert scenario.calls == [] and scenario.entry.exists() and not scenario.cache.exists()
    with pytest.raises(Rejected, match="already_entered"):
        scenario.execute()
