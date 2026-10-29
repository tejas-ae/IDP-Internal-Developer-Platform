# ruff: noqa: F401, F811
"""Real original components and private files; simulated Kubernetes/issuer data."""

import base64
import json
from copy import deepcopy
from dataclasses import replace
from importlib import import_module
from uuid import uuid4

import httpx
import pytest
from test_writer_bootstrap import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_bootstrap import setup as bootstrap_case
from test_writer_operator import present
from test_writer_probe_credentials import ORIGINAL_CLIENT

from platform_core.deletion_inventory import checksum, object_pin
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_pod import (
    IDENTITY_ENV,
    IDENTITY_MOUNT,
    IDENTITY_VOLUME,
    RunnerHolderPod,
    admitted_holder_labels,
)
from platform_core.writer_startup import HolderStartupBudget

IMAGE = "registry.test/idp/holder@sha256:" + "d" * 64


@pytest.fixture
def setup(bootstrap_case):
    b = bootstrap_case
    plan = RunnerHolderPod(b["catalog"], IMAGE)
    objects = b["s"]["objects"]
    objects["namespace"]["metadata"]["labels"] = {"idp-runner": "controlled"}
    pod = plan.manifest()
    pod["metadata"].update(
        uid=str(uuid4()), resourceVersion="1", creationTimestamp=b["a"]["issuer"].now.isoformat()
    )
    pod["metadata"]["labels"] = admitted_holder_labels(pod)
    spec = pod["spec"]
    spec["nodeName"] = "simulated-original-node"
    spec["containers"][0]["env"] += deepcopy(IDENTITY_ENV)
    spec["containers"][0]["volumeMounts"].append(deepcopy(IDENTITY_MOUNT))
    spec["volumes"].insert(0, deepcopy(IDENTITY_VOLUME))
    pod["status"] = {
        "phase": "Pending",
        "conditions": [{"type": "PodScheduled", "status": "True"}],
    }
    objects["pod"] = pod

    def select():
        return plan.select(
            objects["namespace"],
            objects["service_account"],
            pod,
            b["a"]["contexts"]["runner"]["issuer"],
            reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
        )

    def sources():
        selected = select()
        paths = {
            "namespace": "/api/v1/namespaces/" + plan.namespace,
            "service_account": f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform",
            "pod": f"/api/v1/namespaces/{plan.namespace}/pods/{plan.name}",
        }

        def read(request):
            assert request.method == "GET" and not request.url.query
            key = next(k for k, v in paths.items() if v == request.url.path)
            return httpx.Response(200, json=deepcopy(objects[key]))

        holder = PodStdioHoldingReader(
            plan.binding,
            selected,
            ORIGINAL_CLIENT(base_url="https://eks.invalid", transport=httpx.MockTransport(read)),
            b["catalog"].guard,
            clock=b["catalog"].clock,
        )
        return replace(b["source"], runner_holder=holder)

    b.update(plan=plan, pod=pod, select=select, sources=sources)
    return b


def endpoint(certificates):
    return {
        "address": "127.0.0.1",
        "port": 5443,
        "server_name": "operator.test",
        "certificate_sha256": certificates["pin"],
    }


def running(s):
    pod = s["pod"]
    pod["status"] = {
        "phase": "Running",
        "conditions": [{"type": k, "status": "True"} for k in ("Ready", "Initialized", "ContainersReady")],
        "containerStatuses": [
            {
                "name": "holder",
                "ready": True,
                "started": True,
                "restartCount": 0,
                "state": {"running": {"startedAt": pod["metadata"]["creationTimestamp"]}},
                "containerID": "containerd://" + "c" * 64,
                "imageID": IMAGE,
            }
        ],
    }


def startup_sources(s):
    sources = s["sources"]()
    tick = [100.0]
    budget = HolderStartupBudget(
        s["plan"].binding,
        s["plan"].selected,
        s["catalog"].guard,
        clock=s["catalog"].clock,
        monotonic=lambda: tick[0],
    )
    sources.runner_holder.client.startup = budget
    s["s"]["runner"] = sources.runner_holder
    return sources, budget, tick


def test_proposal_contains_no_guessed_identity_or_private_profile(setup):
    p = setup["plan"]
    manifest = p.manifest()
    assert "uid" not in manifest["metadata"] and "status" not in manifest
    assert "nodeName" not in manifest["spec"]
    config = next(v["secret"] for v in manifest["spec"]["volumes"] if v["name"] == "holder-config")
    assert config["optional"] is False and config["defaultMode"] == 0o440
    assert config["secretName"] == p.secret_name
    assert p.binding["action_id"] in p.name
    assert p.binding["action_id"] in p.secret_name
    assert "profile.json" not in manifest.get("data", {})
    assert list(setup["directory"].iterdir()) == []


def test_missing_original_action_refuses_before_an_image_can_be_used(setup):
    before = sorted(setup["directory"].iterdir())
    present({"value": setup["value"]})
    with pytest.raises(Rejected, match="holder_pod_original_action_required"):
        RunnerHolderPod(setup["catalog"], IMAGE)
    assert sorted(setup["directory"].iterdir()) == before


@pytest.mark.parametrize("image", ["holder:latest", "sha256:" + "d" * 64, IMAGE + " ", None])
def test_image_configuration_id_or_mutable_tag_is_not_a_registry_reference(setup, image):
    with pytest.raises(Rejected, match="registry_manifest_required"):
        RunnerHolderPod(setup["catalog"], image)


def test_scheduled_pending_selection_survives_only_status_progress(setup, certificates):
    sources = setup["sources"]()
    p = setup["plan"]
    secret = p.configuration(sources, endpoint(certificates), certificates["ca"])
    assert list(setup["directory"].iterdir()) == []
    assert secret["immutable"] is True
    assert secret["metadata"]["ownerReferences"][0]["uid"] == setup["pod"]["metadata"]["uid"]
    profile = json.loads(base64.b64decode(secret["data"]["profile.json"]))
    assert profile["context"] == p.selected["context"]
    assert (
        import_module("writer_holder").build_holder(profile, certificates["ca"]).holder.binding == p.binding
    )
    pod = setup["pod"]
    pod["status"] = {
        "phase": "Running",
        "conditions": [{"type": k, "status": "True"} for k in ("Ready", "Initialized", "ContainersReady")],
        "containerStatuses": [
            {
                "name": "holder",
                "ready": True,
                "started": True,
                "restartCount": 0,
                "state": {"running": {"startedAt": pod["metadata"]["creationTimestamp"]}},
                "containerID": "containerd://" + "c" * 64,
                "imageID": IMAGE,
            }
        ],
    }
    with OriginalWriterOperator(setup["selection"], setup["catalog"], sources, create=True) as op:
        assert profile["holder_selection_sha256"] == op.verifier.scope
        assert op.contexts.runner.collect()["context"] == profile["context"]
        assert not setup["b"]["p_api"].writes and not setup["b"]["r_api"].writes
        assert not setup["a"]["issuer"].requests


@pytest.mark.parametrize(
    "mutation",
    [
        lambda p: p["spec"].pop("nodeName"),
        lambda p: p["status"].update(phase="Running"),
        lambda p: p["status"].update(conditions=[]),
    ],
)
def test_identity_cannot_be_selected_before_scheduling_or_after_start(setup, mutation):
    mutation(setup["pod"])
    with pytest.raises(Rejected, match="scheduled_pending_required"):
        setup["select"]()


@pytest.mark.parametrize(
    "override",
    [
        {"started": True},
        {"ready": True},
        {"restartCount": 1},
        {"containerID": "containerd://" + "a" * 64},
        {"lastState": {"terminated": {"exitCode": 1}}},
        {"state": {"running": {}}},
    ],
)
def test_a_waiting_status_cannot_hide_an_earlier_process(setup, override):
    setup["pod"]["status"]["containerStatuses"] = [
        {
            "name": "holder",
            "ready": False,
            "started": False,
            "restartCount": 0,
            "state": {"waiting": {}},
            **override,
        }
    ]
    with pytest.raises(Rejected, match="must_never_have_started"):
        setup["select"]()


@pytest.mark.parametrize(
    "mutation",
    [
        lambda s: s["containers"][0].update(args=["--check"]),
        lambda s: s["containers"][0].update(stdin=False),
        lambda s: s["containers"][0].update(envFrom=[{"secretRef": {"name": "other"}}]),
        lambda s: s["containers"].append(deepcopy(s["containers"][0])),
        lambda s: s["volumes"][2]["secret"].update(optional=True),
        lambda s: s["volumes"].append({"name": "host", "hostPath": {"path": "/"}}),
        lambda s: s["containers"][0]["env"].append({"name": "AWS_ACCESS_KEY_ID", "value": "other"}),
        lambda s: s.update(serviceAccountName="default"),
        lambda s: s.update(automountServiceAccountToken=True),
    ],
)
def test_even_a_reviewed_pin_cannot_override_the_fixed_holder_contract(setup, mutation):
    mutation(setup["pod"]["spec"])
    with pytest.raises(Rejected, match="admitted_spec_changed"):
        setup["select"]()


def test_independent_pin_and_one_selection_are_required(setup):
    p = setup["plan"]
    wrong = object_pin(setup["pod"], "Pod", p.name, p.namespace) | {"definition_sha256": "a" * 64}
    with pytest.raises(Rejected, match="reviewed_definition"):
        p.select(
            setup["s"]["objects"]["namespace"],
            setup["s"]["objects"]["service_account"],
            setup["pod"],
            setup["a"]["contexts"]["runner"]["issuer"],
            reviewed_pod_pin=wrong,
        )
    setup["select"]()
    with pytest.raises(Rejected, match="already_selected"):
        setup["select"]()


def test_catalog_and_proposal_changes_stop_rendering(setup):
    setup["plan"].image = IMAGE.replace("d" * 64, "a" * 64)
    with pytest.raises(Rejected, match="proposal_changed"):
        setup["plan"].manifest()


def test_missing_action_after_preparation_stops_selection(setup):
    present({"value": setup["value"]})
    with pytest.raises(Rejected, match="original_binding_required"):
        setup["select"]()


def test_configuration_requires_same_live_operator_selection(setup, certificates):
    sources = setup["sources"]()
    setup["plan"].selected["context"]["pod_uid"] = str(uuid4())
    with pytest.raises(Rejected, match="selection_changed"):
        setup["plan"].configuration(sources, endpoint(certificates), certificates["ca"])


def test_selection_mutation_during_publisher_read_stops_secret_rendering(setup, certificates):
    sources = setup["sources"]()

    def change(_):
        setup["plan"].selected["context"]["pod_uid"] = str(uuid4())

    setup["s"]["gh"].hook = change
    with pytest.raises(Rejected, match="selection_changed"):
        setup["plan"].configuration(sources, endpoint(certificates), certificates["ca"])
    assert list(setup["directory"].iterdir()) == []


def test_remote_route_and_changed_action_cannot_release_configuration(setup, certificates):
    sources = setup["sources"]()
    target = endpoint(certificates) | {"address": "192.0.2.1"}
    with pytest.raises(Rejected, match="stdio_loopback_required"):
        setup["plan"].configuration(sources, target, certificates["ca"])
    present({"value": setup["value"]})
    with pytest.raises(Rejected, match="original_binding_required"):
        setup["plan"].configuration(sources, endpoint(certificates), certificates["ca"])


def test_operator_and_attachment_consume_the_same_startup_window(setup):
    sources, budget, tick = startup_sources(setup)
    budget.start()
    tick[0] += 40
    running(setup)
    with OriginalWriterOperator(
        setup["selection"], setup["catalog"], sources, create=True, startup=budget
    ) as operator:
        assert budget.state == "active" and budget.remaining() == 20
        tick[0] += 19
        attachment = setup["s"]["make"](startup=budget)
        with attachment:
            assert budget.state == "active" and attachment.startup_timer.is_alive()
            # Runtime TLS/token completion is exercised by its separate live-pipe tests.
            budget.complete()
            attachment._startup_expire()
            assert not attachment.expired
            tick[0] += 61
            assert budget.limit(900) == 900
            attachment.connection.settimeout(2)
            attachment.connection.sendall(b"same-window")
            assert attachment.connection.recv(11) == b"same-window"
            operator.guard(operator.binding)
        assert attachment.child.returncode == 0 and not attachment.expired
    assert not setup["b"]["p_api"].writes and not setup["b"]["r_api"].writes
    assert not setup["a"]["issuer"].requests


@pytest.mark.parametrize("state", ["prepared", "completed"])
def test_operator_requires_the_active_original_window_before_opening_files(setup, state):
    sources, budget, _ = startup_sources(setup)
    if state == "completed":
        budget.start().complete()
    operator = OriginalWriterOperator(
        setup["selection"], setup["catalog"], sources, create=True, startup=budget
    )
    running(setup)
    with pytest.raises(Rejected, match="active_window_required"):
        operator.__enter__()
    assert operator.closed and operator.fd is None and budget.state == "failed"
    assert list(setup["directory"].iterdir()) == []


def test_expiry_during_operator_context_read_preserves_partial_history(setup, monkeypatch):
    sources, budget, tick = startup_sources(setup)
    running(setup)
    budget.start()
    before = deepcopy(setup["value"])
    transport = sources.runner_holder.client._transport
    original = transport.handler

    def late(request):
        result = original(request)
        tick[0] += 60
        return result

    monkeypatch.setattr(transport, "handler", late)
    operator = OriginalWriterOperator(
        setup["selection"], setup["catalog"], sources, create=True, startup=budget
    )
    with pytest.raises(Rejected, match="startup_deadline"):
        operator.__enter__()
    assert budget.state == "failed" and operator.closed and operator.fd is None
    assert list(setup["directory"].iterdir())
    assert setup["value"] == before


def test_two_attachment_observations_cannot_each_get_a_new_startup_window(setup, monkeypatch):
    sources, budget, tick = startup_sources(setup)
    running(setup)
    budget.start()
    original = sources.runner_holder.collect

    def slow():
        observed = original()
        tick[0] += 31
        return observed

    monkeypatch.setattr(sources.runner_holder, "collect", slow)
    attachment = setup["s"]["make"](startup=budget)
    with pytest.raises(Rejected, match="startup_deadline"):
        attachment.__enter__()
    assert budget.state == "failed" and attachment.stream is None
    assert attachment.child.poll() is not None
    assert all(p.closed for p in (attachment.child.stdin, attachment.child.stdout, attachment.child.stderr))
    assert not attachment.timer.is_alive() and not attachment.startup_timer.is_alive()
    with pytest.raises(Rejected, match="already_used"):
        attachment.__enter__()


def test_late_child_creation_is_reaped_without_sending_a_marker(setup, monkeypatch):
    from platform_core import writer_attach

    _, budget, tick = startup_sources(setup)
    running(setup)
    budget.start()
    original = writer_attach.subprocess.Popen

    def late(*args, **kwargs):
        child = original(*args, **kwargs)
        tick[0] += 60
        return child

    monkeypatch.setattr(writer_attach.subprocess, "Popen", late)
    attachment = setup["s"]["make"](startup=budget)
    with pytest.raises(Rejected, match="startup_deadline"):
        attachment.__enter__()
    assert budget.state == "failed" and attachment.stream is None
    assert attachment.child.poll() is not None and attachment.startup_timer is None
    assert all(p.closed for p in (attachment.child.stdin, attachment.child.stdout, attachment.child.stderr))


def test_api_omitted_false_tty_keeps_the_raw_pin_and_running_contract(setup):
    setup["pod"]["spec"]["containers"][0].pop("tty")
    before = object_pin(setup["pod"], "Pod", setup["plan"].name, setup["plan"].namespace)
    sources = setup["sources"]()
    assert sources.runner_holder.selected["pod"] == before
    running(setup)
    assert sources.runner_holder.collect()["context"] == setup["plan"].selected["context"]
    assert "tty" not in setup["pod"]["spec"]["containers"][0]


@pytest.mark.parametrize("value", [None, 0, "false", True])
def test_tty_omission_does_not_allow_nonfalse_or_untyped_values(setup, value):
    setup["pod"]["spec"]["containers"][0]["tty"] = value
    with pytest.raises(Rejected, match="admitted_spec_changed"):
        setup["select"]()


def test_observed_eks_projection_selects_without_replacing_its_raw_pin(setup):
    from pathlib import Path

    s = setup
    observed = json.loads((Path(__file__).parent / "fixtures/eks-pod-identity-projection.json").read_text())
    spec = s["pod"]["spec"]
    spec["volumes"][0] = deepcopy(observed["volume"])
    spec["containers"][0]["volumeMounts"][-1] = deepcopy(observed["mount"])
    before = object_pin(s["pod"], "Pod", s["plan"].name, s["plan"].namespace)
    selected = s["select"]()
    assert selected["pod"] == before
    assert spec["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] == 82346


@pytest.mark.parametrize("seconds", [79200, 82346, 86400])
def test_identity_lifetime_range_keeps_the_exact_observed_definition(setup, seconds):
    s = setup
    token = s["pod"]["spec"]["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]
    token["expirationSeconds"] = seconds
    before = object_pin(s["pod"], "Pod", s["plan"].name, s["plan"].namespace)
    assert s["select"]()["pod"] == before
    assert token["expirationSeconds"] == seconds


@pytest.mark.parametrize("seconds", [79199, 86401, 600, None, True, 82346.0, "82346"])
def test_identity_lifetime_outside_the_reviewed_default_window_refuses(setup, seconds):
    s = setup
    s["pod"]["spec"]["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]["expirationSeconds"] = (
        seconds
    )
    with pytest.raises(Rejected, match="identity_token_lifetime"):
        s["select"]()


@pytest.mark.parametrize("field,value", [("audience", "foreign"), ("path", "other")])
def test_identity_lifetime_variation_does_not_allow_projection_retargeting(setup, field, value):
    s = setup
    token = s["pod"]["spec"]["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"]
    token.update(expirationSeconds=82346)
    token[field] = value
    with pytest.raises(Rejected, match="identity_projection"):
        s["select"]()


def test_identity_lifetime_variation_does_not_allow_an_extra_projection(setup):
    s = setup
    s["pod"]["spec"]["volumes"][0]["projected"]["sources"].append({"secret": {"name": "foreign"}})
    with pytest.raises(Rejected, match="identity_projection"):
        s["select"]()


def test_captured_eks_label_and_prepend_mutations_select_without_erasing_the_pin(setup):
    from pathlib import Path

    s = setup
    observed = json.loads((Path(__file__).parent / "fixtures/eks-pod-identity-projection.json").read_text())
    pod = s["pod"]
    pod["metadata"]["labels"].update(observed["identity_labels"] | observed["scheduled_topology_labels"])
    volumes = pod["spec"]["volumes"]
    volumes[:] = [v for v in volumes if v["name"] != "eks-pod-identity-token"]
    volumes.insert(observed["volume_position"], deepcopy(observed["volume"]))
    before = object_pin(pod, "Pod", s["plan"].name, s["plan"].namespace)
    assert s["select"]()["pod"] == before
    assert pod["spec"]["volumes"][0] == observed["volume"]


@pytest.mark.parametrize("change", ["missing", "wrong", "extra", "action"])
def test_provider_label_does_not_relax_other_owned_labels(setup, change):
    labels = setup["pod"]["metadata"]["labels"]
    if change == "missing":
        labels.pop("eks.amazonaws.com/pod-identity")
    elif change == "wrong":
        labels["eks.amazonaws.com/pod-identity"] = "disabled"
    elif change == "extra":
        labels["other"] = "value"
    else:
        labels["writer-action"] = str(uuid4())
    with pytest.raises(Rejected, match="owned_metadata"):
        setup["select"]()


@pytest.mark.parametrize(
    "topology",
    [
        {"topology.kubernetes.io/region": "us-east-1"},
        {"topology.kubernetes.io/zone": "us-east-1a"},
        {"topology.kubernetes.io/region": "us-west-2", "topology.kubernetes.io/zone": "us-east-1a"},
        {"topology.kubernetes.io/region": "us-east-1", "topology.kubernetes.io/zone": "us-east-1z"},
        {"topology.kubernetes.io/region": "us-east-1", "topology.kubernetes.io/zone": None},
    ],
)
def test_invalid_scheduling_labels_refuse_even_with_a_reviewed_pin(setup, topology):
    setup["pod"]["metadata"]["labels"].update(topology)
    with pytest.raises(Rejected, match="scheduling_labels"):
        setup["select"]()


def test_appending_the_identity_volume_no_longer_matches_the_captured_mutation(setup):
    volumes = setup["pod"]["spec"]["volumes"]
    volumes.append(volumes.pop(0))
    with pytest.raises(Rejected, match="admitted_spec_changed"):
        setup["select"]()
