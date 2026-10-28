# ruff: noqa: F401, F811
"""Actual local HTTPS writes and private records; cloud/catalog responses simulated."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from test_writer_kubernetes import (
    ACCOUNT,
    ARN,
    KEY,
    base_files,
    case,
    certificates,
    connection,
    creating,
    files,
    operator_case,
    setup,
    wired,
)
from test_writer_pod import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)

from platform_core.deletion_inventory import object_pin
from platform_core.holder_admission import admitted_holder_spec
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_context import GithubHoldingReader
from platform_core.writer_startup import HolderStartupBudget


@pytest.fixture
def saved_creating(creating):
    path = Path(creating["cli_path"]).with_name("aws")
    creating["fixture_cli"] = path, path.read_bytes()
    return creating


@pytest.fixture
def secret_case(saved_creating, bootstrap_case, certificates):
    s = saved_creating
    b = bootstrap_case
    # The older attachment fixture uses the same temporary executable name.
    # Restore the HTTPS fixture's own CLI before reviewing its bytes.
    path, raw = s["fixture_cli"]
    path.write_bytes(raw)
    path.chmod(0o700)
    j = s["creation"]
    plan = s["creation_plan"]
    assert plan.binding == b["catalog"].binding
    assert b["catalog"].expected == s["identity"]["selection"].expected
    # Both fixture families now use this one original catalog and action guard.
    plan.catalog = b["catalog"]
    s["catalog"] = b["catalog"]
    with s["make"](catalog=s["catalog"], creation=j) as client:
        client.create_holder("pod", s["pod_body"])
    pod = s["objects"][s["pod_path"]]
    pod["spec"] = admitted_holder_spec(s["pod_body"])
    pod["spec"]["nodeName"] = "simulated-selected-node"
    pod["spec"]["containers"][0].pop("tty")
    pod["status"] = {"phase": "Pending", "conditions": [{"type": "PodScheduled", "status": "True"}]}
    namespace = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": plan.namespace,
            "uid": str(uuid4()),
            "resourceVersion": "1",
            "labels": {"idp-runner": "controlled", "kubernetes.io/metadata.name": plan.namespace},
        },
        "status": {"phase": "Active"},
    }
    account = {
        "apiVersion": "v1",
        "kind": "ServiceAccount",
        "metadata": {
            "name": "terraform",
            "namespace": plan.namespace,
            "uid": str(uuid4()),
            "resourceVersion": "1",
        },
        "automountServiceAccountToken": False,
    }
    s["objects"][f"/api/v1/namespaces/{plan.namespace}"] = namespace
    s["objects"][f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform"] = account
    selected = plan.select(
        namespace,
        account,
        pod,
        "https://oidc.eks.us-east-1.amazonaws.com/id/" + "A" * 32,
        reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
    )
    budget = HolderStartupBudget(
        plan.binding, selected, s["catalog"].guard, clock=lambda: s["now"], monotonic=lambda: s["tick"]
    )
    client = s["make"](catalog=s["catalog"], creation=j, startup=budget)
    reader = PodStdioHoldingReader(
        plan.binding, selected, client, s["catalog"].guard, clock=s["catalog"].clock
    )
    prior = b["source"].publisher_holder
    publisher = GithubHoldingReader(
        plan.binding, prior.selected, prior.reader, s["catalog"].guard, clock=s["catalog"].clock
    )
    sources = replace(b["source"], runner_holder=reader, publisher_holder=publisher)
    endpoint = {
        "address": "127.0.0.1",
        "port": 5443,
        "server_name": "operator.test",
        "certificate_sha256": "e" * 64,
    }
    body = j.prepare_secret(sources, endpoint, certificates["ca"])
    s.update(secret_body=body, secret_client=client, startup=budget)
    yield s


def test_exact_immutable_secret_starts_the_window_after_pending_and_absence_reads(secret_case):
    s = secret_case
    j = s["creation"]
    seen = []

    def observe(path):
        if path == s["secret_path"].rsplit("/", 1)[0]:
            slot = j._read()["slots"]["secret"]
            seen.append((s["startup"].state, slot["dispatched"], slot["send_claimed"]))

    s["after"] = observe
    with s["secret_client"] as client:
        response = client.create_holder("secret", s["secret_body"])
        assert response.status_code == 201
    assert seen == [("active", True, True)]
    assert s["startup"].state == "active"
    record = j._read()["slots"]["secret"]
    assert record["acknowledged"]["uid"] == s["objects"][s["secret_path"]]["metadata"]["uid"]
    assert all(
        v not in (j.directory / "creation.json").read_text() for v in s["secret_body"]["data"].values()
    )


@pytest.mark.parametrize("fault", ["pod_uid", "pod_started", "namespace_uid", "account_uid"])
def test_changed_identity_or_started_process_stops_before_secret_dispatch(secret_case, fault):
    s = secret_case
    plan = s["creation_plan"]
    if fault == "pod_uid":
        s["objects"][s["pod_path"]]["metadata"]["uid"] = str(uuid4())
    elif fault == "pod_started":
        s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
    elif fault == "namespace_uid":
        s["objects"][f"/api/v1/namespaces/{plan.namespace}"]["metadata"]["uid"] = str(uuid4())
    else:
        s["objects"][f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform"]["metadata"]["uid"] = (
            str(uuid4())
        )
    with s["secret_client"] as client:
        with pytest.raises(Rejected):
            client.create_holder("secret", s["secret_body"])
    assert not s["creation"]._read()["slots"]["secret"]["dispatched"]
    assert s["startup"].state == "failed"
    assert not any(r["path"] == s["secret_path"].rsplit("/", 1)[0] for r in s["requests"])


def test_preexisting_secret_never_gets_replaced_or_updated(secret_case):
    s = secret_case
    s["missing"].discard(s["secret_path"])
    s["objects"][s["secret_path"]] = deepcopy(s["secret_body"])
    with s["secret_client"] as client:
        with pytest.raises(Rejected, match="not_proven_absent"):
            client.create_holder("secret", s["secret_body"])
    assert not s["creation"]._read()["slots"]["secret"]["dispatched"]
    assert s["startup"].state == "failed"


def test_expiry_after_secret_is_accepted_preserves_uncertainty_without_retry(secret_case):
    s = secret_case

    def late(path):
        if path == s["secret_path"].rsplit("/", 1)[0]:
            s["tick"] += 60

    s["after"] = late
    with s["secret_client"] as client:
        with pytest.raises(Rejected):
            client.create_holder("secret", s["secret_body"])
    slot = s["creation"]._read()["slots"]["secret"]
    assert slot["dispatched"] and slot["send_claimed"] and slot["acknowledged"] is None
    assert s["startup"].state == "failed" and s["secret_path"] in s["objects"]
