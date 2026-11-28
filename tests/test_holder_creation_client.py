# ruff: noqa: F401, F811
"""Actual local HTTPS writes and private records; cloud/catalog responses simulated."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from test_pending_helper_window import controller as pending_controller
from test_prepared_recovery_controller import window as recovery_controller
from test_unstarted_helper_window import controller
from test_writer_exchange import certificates as runtime_certificates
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
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_startup import HolderStartupBudget


@pytest.fixture
def saved_creating(creating):
    path = Path(creating["cli_path"]).with_name("aws")
    creating["fixture_cli"] = path, path.read_bytes()
    return creating


@pytest.fixture
def secret_case(saved_creating, bootstrap_case, runtime_certificates):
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
        "certificate_sha256": runtime_certificates["pin"],
    }
    body = j.prepare_secret(sources, endpoint, runtime_certificates["ca"])
    s.update(secret_body=body, secret_client=client, startup=budget, secret_sources=sources)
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


def test_explicit_release_gate_waits_for_the_same_process_before_authentication(secret_case):
    s = secret_case
    gate = HolderReleaseGate(s["startup"])
    seen = []

    def observe(path):
        if path == s["secret_path"].rsplit("/", 1)[0]:
            seen.append((gate.state, s["startup"].state))

    s["after"] = observe
    with s["make"](
        catalog=s["catalog"], creation=s["creation"], startup=s["startup"], release=gate
    ) as client:
        assert client.create_holder("secret", s["secret_body"]).status_code == 201
        assert seen == [("waiting", "prepared")]
        s["tick"] += 125
        assert gate.remaining() == 115 and s["startup"].state == "prepared"
        pod = s["objects"][s["pod_path"]]
        pod["status"] = {
            "phase": "Running",
            "containerStatuses": [
                {
                    "name": "holder",
                    "restartCount": 0,
                    "state": {"running": {"startedAt": s["now"].isoformat()}},
                }
            ],
        }
        gate.observe_running(pod)
        assert gate.state == "authenticating" and s["startup"].remaining() == 60
        s["startup"].complete()
        assert gate.state == "completed"


def test_release_expiry_after_secret_acceptance_is_retained_without_retry(secret_case):
    s = secret_case
    gate = HolderReleaseGate(s["startup"])

    def expire(path):
        if path == s["secret_path"].rsplit("/", 1)[0]:
            s["tick"] += 241

    s["after"] = expire
    with s["make"](
        catalog=s["catalog"], creation=s["creation"], startup=s["startup"], release=gate
    ) as client:
        with pytest.raises(Rejected):
            client.create_holder("secret", s["secret_body"])
        before = len(s["requests"])
        with pytest.raises(Rejected):
            client.create_holder("secret", s["secret_body"])
        assert len(s["requests"]) == before
    slot = s["creation"]._read()["slots"]["secret"]
    assert slot["dispatched"] and slot["send_claimed"] and slot["acknowledged"] is None
    assert gate.state == "failed" and s["secret_path"] in s["objects"]


def test_release_gate_must_belong_to_the_exact_original_startup_object(secret_case):
    s = secret_case
    other = HolderStartupBudget(
        s["startup"].binding,
        s["startup"].selected,
        s["catalog"].guard,
        clock=lambda: s["now"],
        monotonic=lambda: s["tick"],
    )
    before = len(s["requests"])
    with pytest.raises(Rejected, match="original_release_gate"):
        s["make"](
            catalog=s["catalog"],
            creation=s["creation"],
            startup=s["startup"],
            release=HolderReleaseGate(other),
        )
    assert len(s["requests"]) == before


@pytest.mark.parametrize("replacement", [False, True])
def test_release_gate_cannot_be_removed_or_replaced_after_secret_dispatch(secret_case, replacement):
    s = secret_case
    gate = HolderReleaseGate(s["startup"])
    with s["make"](
        catalog=s["catalog"], creation=s["creation"], startup=s["startup"], release=gate
    ) as client:
        client.create_holder("secret", s["secret_body"])
        before = len(s["requests"])
        client.release = HolderReleaseGate(s["startup"]) if replacement else None
        with pytest.raises(Rejected, match="request_unavailable_no_raw_credentials_or_response"):
            client.get(s["pod_path"])
        assert len(s["requests"]) == before
        assert client.poisoned and gate.state == "failed"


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


@pytest.fixture
def handoff_case(secret_case):
    from platform_core.writer_bootstrap import OriginalWriterOperator
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = secret_case
    release = HolderReleaseGate(s["startup"])
    with s["make"](
        catalog=s["catalog"], creation=s["creation"], startup=s["startup"], release=release
    ) as client:
        selected = s["startup"].selected
        runner = PodStdioHoldingReader(
            s["creation"].binding, selected, client, s["catalog"].guard, clock=s["catalog"].clock
        )
        sources = replace(s["secret_sources"], runner_holder=runner)
        handoff = PreparedSecretRelease(client, sources, s["secret_body"]).reserve()
        operator = OriginalWriterOperator(
            s["creation"].selection,
            s["catalog"],
            sources,
            create=True,
            startup=s["startup"],
            pre_release=handoff,
        )
        from platform_core.deletion_inventory import checksum

        directory = (
            s["creation"].selection.root / ".local/cloud/writer-actions" / checksum(s["creation"].binding)
        )
        directory.mkdir(parents=True, mode=0o700)
        s.update(handoff=handoff, prepared_operator=operator, prepared_client=client, release_gate=release)
        yield s
        operator.close()


def secret_posts(s):
    path = s["secret_path"].rsplit("/", 1)[0]
    return [r for r in s["requests"] if r["method"] == "POST" and r["path"] == path]


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "role",
        "state",
        "policy",
        "stale",
        "stale_state",
        "stale_associations",
        "association",
        "slow_guard",
    ],
)
@pytest.mark.parametrize("phase", ["assembly", "configuration"])
def test_runner_refresh_uses_real_new_observations_and_preserves_configuration(
    handoff_case, monkeypatch, fault, phase
):
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from platform_core.writer_secret_release import PreparedSecretRelease

    sources = handoff_case["handoff"].sources
    original = deepcopy(sources.runner_selected)
    original["selected_at"] = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    current = deepcopy(sources.runner_api.snapshot())
    state = deepcopy(sources.state_reader())
    associations = deepcopy(sources.association_reader())
    now = datetime.now(UTC).isoformat()
    for observation in (current, state, associations):
        observation.update(started_at=now, observed_at=now)
    if fault == "role":
        current["role"]["id"] = "changed"
    elif fault == "state":
        state["version_id"] = "changed"
    elif fault == "policy":
        current["runner_fence"] = {}
    elif fault == "stale":
        current["observed_at"] = original["selected_at"]
    elif fault == "stale_state":
        state.update(started_at=original["selected_at"], observed_at=original["selected_at"])
    elif fault == "stale_associations":
        associations.update(started_at=original["selected_at"], observed_at=original["selected_at"])
    if fault == "association":
        original["association"]["associationId"] += "x"
    subject = object.__new__(PreparedSecretRelease)
    subject._phase = "assembling" if phase == "assembly" else "new"
    checks = []

    def guard(operator):
        checks.append(operator)
        if fault == "slow_guard" and len(checks) == 2:
            from platform_core import runner_fence

            monkeypatch.setattr(
                runner_fence,
                "datetime",
                SimpleNamespace(now=lambda zone: datetime.fromisoformat(now) + timedelta(seconds=31)),
            )

    subject._guard = guard
    if phase == "configuration":
        from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
        from platform_core.writer_binding_successor import BindingPreparationSuccessor

        subject.preparation = object.__new__(BindingPreparationSuccessor)
        subject.successor = object.__new__(UnstartedSecretReservation)
        subject._current = lambda: guard("configuration-validation")
    subject.sources = replace(
        sources,
        runner_selected=original,
        runner_api=SimpleNamespace(snapshot=lambda: deepcopy(current)),
        state_reader=lambda: deepcopy(state),
        association_reader=lambda: deepcopy(associations),
    )
    frozen = deepcopy(original)
    scope = subject.sources.scope()

    def selection():
        if phase == "assembly":
            return subject._runner_selection("original-constructor")
        return subject._configuration_sources().runner_selected

    if fault:
        with pytest.raises(Rejected):
            selection()
    else:
        selected = selection()
        assert selected["selected_at"] == now and selected["state_observation"] == state
        expected = "original-constructor" if phase == "assembly" else "configuration-validation"
        assert checks == [expected, expected]
    assert original == frozen and subject.sources.scope() == scope
    assert not secret_posts(handoff_case)


@pytest.mark.parametrize("fault", ["ready", "released", "foreign_successor"])
def test_configuration_refresh_cannot_run_after_reservation_or_with_foreign_successor(fault):
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
    from platform_core.writer_binding_successor import BindingPreparationSuccessor
    from platform_core.writer_secret_release import PreparedSecretRelease

    subject = object.__new__(PreparedSecretRelease)
    subject.preparation = object.__new__(BindingPreparationSuccessor)
    subject.successor = object.__new__(UnstartedSecretReservation)
    subject._phase = fault
    if fault == "foreign_successor":
        subject._phase, subject.successor = "new", object()
    with pytest.raises(Rejected, match="configuration_refresh_phase"):
        subject._configuration_sources()


def test_reserved_secret_has_no_http_send_or_started_clock(handoff_case):
    s = handoff_case
    slot = s["creation"]._read()["slots"]["secret"]
    assert slot["dispatched"] and slot["send_claimed"] and slot["acknowledged"] is None
    assert not secret_posts(s)
    assert s["startup"].state == s["release_gate"].state == "prepared"
    assert all(value not in repr(s["handoff"]) for value in s["secret_body"]["data"].values())


def test_prepared_release_reads_the_original_record_and_plan_once_per_check(handoff_case, monkeypatch):
    s = handoff_case
    original = s["creation"]._read
    reads = []

    def read():
        reads.append(True)
        return original()

    monkeypatch.setattr(s["creation"], "_read", read)
    returned = s["handoff"]._current()
    assert len(reads) == 1
    returned["send_claimed"] = False
    assert s["handoff"]._current()["send_claimed"] is True and len(reads) == 2
    assert not secret_posts(s)


@pytest.mark.parametrize("fault", [None, "assembly", "uncertain_send"])
def test_recovery_controller_prepares_before_release_and_binds_only_after_running(
    secret_case, tmp_path, monkeypatch, fault
):
    from contextlib import ExitStack
    from types import SimpleNamespace

    from test_preparation_continuation_window import startup_window

    from platform_core import writer_bootstrap
    from platform_core.deletion_inventory import checksum

    m = startup_window.__wrapped__(tmp_path, monkeypatch)
    s = secret_case
    gate = HolderReleaseGate(s["startup"])
    from platform_core.writer_sources import OriginalWriterResources

    resources = object.__new__(OriginalWriterResources)
    resources.operator = None
    resources.catalog = s["catalog"]
    resources.identity = SimpleNamespace(selection=s["creation"].selection)
    resources.binding = s["creation"].binding
    resources.selected = {}
    if fault == "uncertain_send":
        s["creation_uncertain"] = True

    if fault == "assembly":

        def fail(*args, **kwargs):
            raise RuntimeError("simulated-constructor-stop")

        monkeypatch.setattr(writer_bootstrap, "EcrProbeJournal", fail)

    with ExitStack() as stack:
        client = stack.enter_context(
            s["make"](catalog=s["catalog"], creation=s["creation"], startup=s["startup"], release=gate)
        )
        reader = PodStdioHoldingReader(
            s["creation"].binding, s["startup"].selected, client, s["catalog"].guard, clock=s["catalog"].clock
        )
        sources = replace(s["secret_sources"], runner_holder=reader)
        resources.bundle = sources
        resources.publisher_api, resources.runner_api = sources.publisher_api, sources.runner_api
        root = s["creation"].selection.root / ".local/cloud/writer-actions" / checksum(s["creation"].binding)
        root.mkdir(parents=True, mode=0o700)
        live = dict(
            client=client,
            catalog=s["catalog"],
            selection=s["creation"].selection,
            budget=s["startup"],
            preparation=None,
            stack=stack,
        )

        def verify(current):
            for name in ("publisher_ready", "deployment_observed", "sources_prepared"):
                m.startup_checkpoint(current, name)
            return m.prepare_and_release_holder(current, sources, s["secret_body"])

        if fault:
            expected = RuntimeError if fault == "assembly" else Rejected
            with pytest.raises(expected):
                m.verify_with_diagnostics(live, m.FOLDER, verify)
            assert len(secret_posts(s)) == (0 if fault == "assembly" else 1)
            assert resources.operator is None
        else:
            operator = m.verify_with_diagnostics(live, m.FOLDER, verify)
            assert len(secret_posts(s)) == 1
            assert gate.state == "waiting" and s["startup"].state == "prepared"
            with pytest.raises(Rejected, match="effects_not_started"):
                resources.bind(operator)
            assert resources.operator is None
            s["release_gate"] = gate
            running_handoff_pod(s)
            resources.bind(operator)
            assert resources.operator is operator
        assert s["creation"]._read()["slots"]["secret"]["send_claimed"] is True
        with pytest.raises(AssertionError):
            m.verify_with_diagnostics(live, m.FOLDER, verify)


def test_empty_operator_assembles_before_exact_secret_release(handoff_case):
    from datetime import timedelta

    s = handoff_case
    with s["prepared_operator"] as operator:
        assert s["objects"][s["pod_path"]]["status"]["phase"] == "Pending"
        assert s["startup"].state == "prepared" and not secret_posts(s)
        with pytest.raises(Rejected, match="effects_not_started"):
            operator.guard(operator.binding)
        response = s["prepared_client"].release_prepared_holder(s["handoff"])
        assert response.status_code == 201 and len(secret_posts(s)) == 1
        assert s["startup"].state == "prepared" and s["release_gate"].state == "waiting"
        with pytest.raises(Rejected, match="effects_not_started"):
            operator.guard(operator.binding)
        s["tick"] += 125
        assert s["release_gate"].remaining() == 115
        s["now"] += timedelta(seconds=3)
        pod = s["objects"][s["pod_path"]]
        pod["status"] = {
            "phase": "Running",
            "containerStatuses": [
                {
                    "name": "holder",
                    "restartCount": 0,
                    "state": {"running": {"startedAt": (s["now"] - timedelta(seconds=3)).isoformat()}},
                }
            ],
        }
        s["release_gate"].observe_running(pod)
        assert s["startup"].remaining() == 57
        operator.guard(operator.binding)
        assert operator.acquisitions._load()["slots"] == {}
        assert operator.remote.read()["requests"] == {}


@pytest.fixture
def connected_preparation(secret_case, monkeypatch):
    """Real binder/adapters/operator; only native snapshot responses are simulated."""
    import hashlib
    from contextlib import ExitStack

    from platform_core.deletion_inventory import checksum
    from platform_core.writer_connections import RetainedAwsIdentity
    from platform_core.writer_resource_reads import ConnectedWriterResources, OriginalWriterReadPool

    s = secret_case
    selection, catalog = s["creation"].selection, s["catalog"]
    original = s["secret_sources"]
    with ExitStack() as stack:
        identity = RetainedAwsIdentity(selection)
        pool = stack.enter_context(OriginalWriterReadPool(identity, catalog))
        tool = s["tool"]
        resources = ConnectedWriterResources(
            identity, catalog, tool, hashlib.sha256(tool.read_bytes()).hexdigest(), read_pool=pool
        )
        # Target selection is a fixture input; real adapters retain their write guards.
        resources.selected = deepcopy(
            {"publisher": original.publisher_selected, "runner": original.runner_selected}
        )
        resources.selected_sha256 = checksum(resources.selected)
        monkeypatch.setattr(resources.publisher_api, "snapshot", original.publisher_api.snapshot)
        monkeypatch.setattr(resources.runner_api, "snapshot", original.runner_api.snapshot)
        monkeypatch.setattr(resources.state, "observation", original.state_reader)
        monkeypatch.setattr(resources.associations, "collect", original.association_reader)
        monkeypatch.setattr(
            resources, "_execute", lambda *a, **kw: pytest.fail("Unexpected native resource dispatch")
        )
        gate = HolderReleaseGate(s["startup"])
        client = stack.enter_context(
            s["make"](catalog=catalog, creation=s["creation"], startup=s["startup"], release=gate)
        )
        runner = PodStdioHoldingReader(
            catalog.binding, s["startup"].selected, client, catalog.guard, clock=catalog.clock
        )
        sources = resources.sources(
            original.publisher_holder,
            runner,
            original.publications,
            original.jobs,
            original.deployment_selection,
            original.deployment_reader,
        )
        directory = selection.root / ".local/cloud/writer-actions" / checksum(catalog.binding)
        directory.mkdir(parents=True, mode=0o700)
        s.update(
            resources=resources,
            prepared_client=client,
            connected_sources=sources,
            release_gate=gate,
            connected_stack=stack,
        )
        yield s


@pytest.fixture
def connected_release(connected_preparation):
    from platform_core.writer_bootstrap import OriginalWriterOperator
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = connected_preparation
    handoff = PreparedSecretRelease(s["prepared_client"], s["connected_sources"], s["secret_body"]).reserve()
    operator = s["connected_stack"].enter_context(
        OriginalWriterOperator(
            s["creation"].selection,
            s["catalog"],
            s["connected_sources"],
            create=True,
            startup=s["startup"],
            pre_release=handoff,
        )
    )
    s.update(handoff=handoff, prepared_operator=operator)
    return s


def test_connected_resources_bind_before_release_without_unlocking_effects(connected_release):
    from platform_core.publication_fence import policies
    from platform_core.runner_fence import runner_policy

    s = connected_release
    resources, operator = s["resources"], s["prepared_operator"]
    before = {p.name: p.read_bytes() for p in operator.directory.iterdir()}
    resources.bind(operator)
    assert resources.operator is operator
    assert {p.name: p.read_bytes() for p in operator.directory.iterdir()} == before
    assert not secret_posts(s) and s["startup"].state == s["release_gate"].state == "prepared"
    with pytest.raises(Rejected, match="effects_not_started"):
        operator.guard(operator.binding)
    with pytest.raises(Rejected, match="effects_not_started"):
        operator.acquisitions._current("runner")
    with pytest.raises(Rejected, match="effects_not_started"):
        resources.publisher_api.put("identity", policies(resources.repository_arn)["identity"])
    with pytest.raises(Rejected, match="effects_not_started"):
        resources.publisher_api.put("repository", policies(resources.repository_arn)["repository"])
    with pytest.raises(Rejected, match="effects_not_started"):
        resources.runner_api.put(runner_policy())
    assert {p.name: p.read_bytes() for p in operator.directory.iterdir()} == before
    s["prepared_client"].release_prepared_holder(s["handoff"])
    assert len(secret_posts(s)) == 1
    with pytest.raises(Rejected, match="effects_not_started"):
        operator.guard(operator.binding)
    running_handoff_pod(s)
    operator.guard(operator.binding)
    assert resources.operator is operator
    with pytest.raises(Rejected, match="original_operator"):
        resources.bind(operator)
    assert len(secret_posts(s)) == 1


@pytest.mark.parametrize(
    "fault", ["binding", "sources", "publisher_api", "runner_api", "closed", "record", "progress", "startup"]
)
def test_pre_release_binding_refuses_foreign_or_progressed_components(connected_release, fault):
    s = connected_release
    resources, operator = s["resources"], s["prepared_operator"]
    if fault == "binding":
        resources.binding = resources.binding | {"service_id": str(uuid4())}
    elif fault == "sources":
        resources.bundle = replace(resources.bundle)
    elif fault == "publisher_api":
        resources.publisher_api = object()
    elif fault == "runner_api":
        resources.runner_api = object()
    elif fault == "closed":
        operator.close()
    elif fault == "record":
        s["creation"].pinned.digest = "f" * 64
    elif fault == "progress":
        operator.publisher.journal["steps"]["identity"] = {"state": "dispatched"}
    else:
        s["startup"].fail()
    with pytest.raises(Rejected):
        resources.bind(operator)
    assert resources.operator is None and not secret_posts(s)


def test_pre_release_binding_refuses_another_thread(connected_release):
    import threading

    s = connected_release
    errors = []

    def bind():
        try:
            s["resources"].bind(s["prepared_operator"])
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=bind)
    thread.start()
    thread.join(5)
    assert not thread.is_alive() and len(errors) == 1
    assert isinstance(errors[0], Rejected) and str(errors[0]) == "secret_release_binding_preparation_only"
    assert s["resources"].operator is None and not secret_posts(s)


def test_pending_controller_binds_real_resources_before_single_secret_send(
    connected_preparation, pending_controller, monkeypatch
):
    s, m = connected_preparation, pending_controller
    live = dict(
        client=s["prepared_client"],
        preparation=None,
        stack=s["connected_stack"],
        selection=s["creation"].selection,
        catalog=s["catalog"],
        budget=s["startup"],
        resources=s["resources"],
        tools={"kubectl": Path("/tmp/fixture-kubectl"), "aws": s["tool"]},
        installed={
            "kubectl_binary_sha256": "a" * 64,
            "aws_binary_sha256": "b" * 64,
            "attach_kubeconfig": "/tmp/fixture-kubeconfig",
            "kubeconfig_sha256": "c" * 64,
        },
    )
    monkeypatch.setattr(m, "PreparedHolderAttachment", lambda *a, **kw: object())
    monkeypatch.setattr(m, "server_context", lambda: object())
    observed = []

    def observe(path):
        if path == s["secret_path"].rsplit("/", 1)[0]:
            op = s["resources"].operator
            observed.append(op is not None and op.pre_release._phase == "sending")

    s["after"] = observe
    op = m.prepare_and_release_holder(live, s["connected_sources"], s["secret_body"])
    assert s["resources"].operator is op and observed == [True] and len(secret_posts(s)) == 1
    assert op.acquisitions._load()["slots"] == {} and s["startup"].state == "prepared"
    with pytest.raises(Rejected, match="effects_not_started"):
        op.guard(op.binding)
    with pytest.raises(Rejected):
        s["prepared_client"].release_prepared_holder(op.pre_release)
    assert len(secret_posts(s)) == 1


@pytest.mark.parametrize("route", ["ordinary", "early_handoff", "second_reservation"])
def test_reserved_secret_cannot_use_another_send_route(handoff_case, route):
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = handoff_case
    with pytest.raises(Rejected):
        if route == "ordinary":
            s["prepared_client"].create_holder("secret", s["secret_body"])
        elif route == "early_handoff":
            s["prepared_client"].release_prepared_holder(s["handoff"])
        else:
            PreparedSecretRelease(s["prepared_client"], s["handoff"].sources, s["secret_body"]).reserve()
    assert not secret_posts(s)
    assert s["creation"]._read()["slots"]["secret"]["send_claimed"] is True


def test_uncertain_prepared_secret_response_never_resends(handoff_case):
    s = handoff_case
    s["creation_uncertain"] = True
    with s["prepared_operator"]:
        with pytest.raises(Rejected, match="unacknowledged"):
            s["prepared_client"].release_prepared_holder(s["handoff"])
        assert len(secret_posts(s)) == 1
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["handoff"])
        assert len(secret_posts(s)) == 1
        assert s["creation"]._read()["slots"]["secret"]["acknowledged"] is None


@pytest.mark.parametrize("operation", ["publisher", "runner", "credential", "probe"])
def test_prepared_operator_cannot_dispatch_effects(handoff_case, operation):
    s = handoff_case
    with s["prepared_operator"] as op:
        with pytest.raises(Rejected, match="effects_not_started"):
            if operation == "publisher":
                op.publisher.install("identity")
            elif operation == "runner":
                op.runner.install()
            elif operation == "credential":
                op.acquisitions._current("runner")
            else:
                op.probes._context(
                    "old", s["startup"], lambda: pytest.fail("No probe observation before release")
                )
        assert op.acquisitions._load()["slots"] == {}
        assert op.remote.read()["requests"] == {}
        assert op.publisher.journal["steps"] == {} and op.runner.journal["state"] == "prepared"
        assert not secret_posts(s)


@pytest.mark.parametrize("fault", ["body", "sources", "record", "pending", "secret_present", "client_closed"])
def test_prepared_release_refuses_drift_before_any_secret_send(handoff_case, fault):
    s = handoff_case
    with s["prepared_operator"]:
        if fault == "body":
            s["handoff"]._body["data"]["ca.pem"] = "changed"
        elif fault == "sources":
            s["handoff"].sources.publisher_selected["role"]["id"] = "changed"
        elif fault == "record":
            s["creation"].pinned.digest = "f" * 64
        elif fault == "pending":
            s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
        elif fault == "client_closed":
            s["prepared_client"].close()
        else:
            s["missing"].discard(s["secret_path"])
            s["objects"][s["secret_path"]] = {"kind": "Secret"}
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["handoff"])
        assert not secret_posts(s)
        assert s["startup"].state == "failed"


def test_preparation_is_constructor_thread_only(handoff_case, monkeypatch):
    import threading

    from platform_core.writer_secret_release import PreparedSecretRelease

    finish = PreparedSecretRelease._finish
    results = []

    def check(self, op):
        def other_thread():
            try:
                op.publisher.read()
            except Rejected as error:
                results.append(str(error))

        thread = threading.Thread(target=other_thread)
        thread.start()
        thread.join(3)
        assert not thread.is_alive()
        return finish(self, op)

    monkeypatch.setattr(PreparedSecretRelease, "_finish", check)
    with handoff_case["prepared_operator"]:
        assert results == ["secret_release_constructor_only"]
        assert not secret_posts(handoff_case)


def test_failed_preparation_preserves_reserved_send_and_partial_history(handoff_case, monkeypatch):
    from platform_core import writer_bootstrap

    s = handoff_case

    def fail(*args, **kwargs):
        raise RuntimeError("simulated-pre-release-assembly-stop")

    monkeypatch.setattr(writer_bootstrap, "EcrProbeJournal", fail)
    with pytest.raises(RuntimeError, match="pre-release-assembly-stop"):
        with s["prepared_operator"]:
            pass
    assert not secret_posts(s)
    assert s["creation"]._read()["slots"]["secret"]["send_claimed"] is True
    assert s["startup"].state == "failed"
    with pytest.raises(Rejected):
        s["prepared_client"].release_prepared_holder(s["handoff"])


def running_handoff_pod(s):
    pod = s["objects"][s["pod_path"]]
    pod["metadata"]["creationTimestamp"] = s["now"].isoformat()
    image = pod["spec"]["containers"][0]["image"]
    pod["status"] = {
        "phase": "Running",
        "conditions": [{"type": k, "status": "True"} for k in ["Ready", "Initialized", "ContainersReady"]],
        "containerStatuses": [
            {
                "name": "holder",
                "ready": True,
                "started": True,
                "restartCount": 0,
                "containerID": "containerd://" + "a" * 64,
                "imageID": image,
                "state": {"running": {"startedAt": s["now"].isoformat()}},
            }
        ],
    }
    s["release_gate"].observe_running(pod)


@pytest.mark.parametrize("late", [False, True])
def test_pre_release_assembly_then_real_tls_tokenreview_uses_original_budget(
    handoff_case, bootstrap_case, runtime_certificates, late
):
    import socket
    import threading

    from platform_core.writer_auth import TOKEN_REVIEW
    from platform_core.writer_remote import HeldWriterAcquisitions
    from platform_core.writer_runtime import HolderRuntime, OperatorHolderConnection

    s = handoff_case
    with s["prepared_operator"] as op:
        s["prepared_client"].release_prepared_holder(s["handoff"])
        running_handoff_pod(s)
        c = op.sources.runner_holder.selected["context"]
        now = int(s["catalog"].clock().timestamp())
        claims = {
            "iss": c["issuer"],
            "aud": [op.verifier.audience],
            "sub": "system:serviceaccount:" + c["namespace"] + ":terraform",
            "iat": now,
            "nbf": now,
            "exp": now + 300,
            "jti": "fixture-pre-release-token",
            "kubernetes.io": {
                "namespace": c["namespace"],
                "serviceaccount": {"name": "terraform", "uid": c["service_account_uid"]},
                "pod": {"name": c["pod_name"], "uid": c["pod_uid"]},
            },
        }
        token = bootstrap_case["a"]["issuer"].sign(claims)
        s["token_review_response"] = lambda request: {
            "apiVersion": "authentication.k8s.io/v1",
            "kind": "TokenReview",
            "spec": request["spec"],
            "status": {
                "authenticated": True,
                "audiences": [op.verifier.audience],
                "user": {
                    "username": claims["sub"],
                    "uid": c["service_account_uid"],
                    "groups": [
                        "system:serviceaccounts",
                        "system:serviceaccounts:" + c["namespace"],
                        "system:authenticated",
                    ],
                    "extra": {
                        "authentication.kubernetes.io/pod-name": [c["pod_name"]],
                        "authentication.kubernetes.io/pod-uid": [c["pod_uid"]],
                        "authentication.kubernetes.io/credential-id": ["JTI=" + claims["jti"]],
                    },
                },
            },
        }
        held = HeldWriterAcquisitions(
            op.binding,
            op.verifier.scope,
            "runner",
            lambda *a: pytest.fail("Authentication cannot acquire a credential"),
            clock=s["catalog"].clock,
        )
        host, client = socket.socketpair()
        endpoint = {
            "address": "127.0.0.1",
            "port": 5443,
            "server_name": "operator.test",
            "certificate_sha256": runtime_certificates["pin"],
        }
        runtime = HolderRuntime(
            held, endpoint, runtime_certificates["ca"], lambda audience: token, connected_socket=client
        )
        results, errors = [], []

        def hold():
            try:
                results.append(runtime.run())
            except Exception as error:
                errors.append(type(error).__name__)

        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        connection = OperatorHolderConnection(
            op.remote, op.observations, "runner", host, runtime_certificates["server"](), startup=s["startup"]
        )
        try:
            if late:
                s["tick"] += 61
                with pytest.raises(Rejected, match="open_unresolved_no_retry"):
                    connection.open()
                assert s["startup"].state == "failed"
            else:
                connection.open()
                assert s["startup"].state == "completed"
                connection.finish()
            assert op.remote.read()["requests"] == {} and not held.held
        finally:
            connection.close()
            client.close()
            thread.join(3)
        assert not thread.is_alive()
        reviews = [r for r in s["requests"] if r["path"] == TOKEN_REVIEW]
        assert len(reviews) == (0 if late else 1)
        if not late:
            assert not errors and results == [{"commands_completed": 0, "permission_denial_verified": False}]


def test_prepared_acquisition_checks_each_fence_once_within_bootstrap_deadline(handoff_case, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from platform_core.publication_action import ActionPublicationFence
    from platform_core.runner_fence import RunnerFence
    from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline
    from platform_core.writer_secret_release import _PreparedAcquisitions

    # Replay the observed 23.3-second journal interval with equal-cost reads.
    # Other startup work and the holding-step age are simulated separately.
    elapsed = [109.487]
    start = datetime(2026, 11, 26, tzinfo=UTC)

    def clock():
        return start + timedelta(seconds=elapsed[0])

    budget = PublisherBootstrapDeadline(
        "fixture", (start + timedelta(seconds=12)).isoformat(), clock, monotonic=lambda: elapsed[0]
    )
    reads = []
    for name, fence in (("publisher", ActionPublicationFence), ("runner", RunnerFence)):
        original = fence.read

        def timed_read(self, name=name, original=original):
            result = original(self)
            reads.append(name)
            elapsed[0] += 5.825
            budget.remaining("fixture")
            return result

        monkeypatch.setattr(fence, "read", timed_read)

    with handoff_case["prepared_operator"] as op:
        assert isinstance(op.acquisitions, _PreparedAcquisitions)
        assert reads == ["publisher", "runner"]
        assert budget.remaining("fixture") > 0
        assert op.acquisitions._load()["slots"] == {}
        assert not secret_posts(handoff_case)


def test_prepared_acquisition_dispatch_still_reads_current_native_policy(handoff_case, monkeypatch):
    s = handoff_case
    with s["prepared_operator"] as op:
        s["prepared_client"].release_prepared_holder(s["handoff"])
        running_handoff_pod(s)

        def changed():
            raise Rejected("fixture_policy_changed")

        monkeypatch.setattr(op.publisher, "read", changed)
        with pytest.raises(Rejected, match="fixture_policy_changed"):
            op.acquisitions._current("runner")
        with pytest.raises(Rejected, match="initialization_finished"):
            op.acquisitions._check_initial_sources()
        assert op.acquisitions._load()["slots"] == {}


def test_pre_release_preparation_requires_fresh_native_policy(handoff_case, monkeypatch):
    s = handoff_case
    api = s["handoff"].sources.publisher_api
    value = deepcopy(api.snapshot())
    value["role"]["id"] = "AROA" + "Z" * 17
    monkeypatch.setattr(api, "snapshot", lambda: value)
    with pytest.raises(Rejected):
        with s["prepared_operator"]:
            pass
    assert not secret_posts(s) and s["startup"].state == "failed"


def test_saved_send_flags_cannot_reconstruct_the_in_memory_handoff(handoff_case):
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = handoff_case
    other = PreparedSecretRelease(s["prepared_client"], s["handoff"].sources, s["secret_body"])
    other._phase = "reserved"
    with pytest.raises(Rejected, match="reservation_not_retained"):
        other._current()
    assert not secret_posts(s)


def test_matching_handoff_metadata_cannot_use_another_handoffs_operator(handoff_case):
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = handoff_case
    with s["prepared_operator"] as op:
        other = PreparedSecretRelease(s["prepared_client"], s["handoff"].sources, s["secret_body"])
        with pytest.raises(Rejected, match="original_operator"):
            other._match(op)
        assert not secret_posts(s)


def test_prepared_release_expiry_after_remote_acceptance_stays_unresolved(handoff_case):
    s = handoff_case

    def expire(path):
        if path == s["secret_path"].rsplit("/", 1)[0]:
            s["tick"] += 241

    s["after"] = expire
    with s["prepared_operator"]:
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["handoff"])
        assert s["secret_path"] in s["objects"]
        assert len(secret_posts(s)) == 1 and s["startup"].state == "failed"
        assert s["creation"]._read()["slots"]["secret"]["acknowledged"] is None
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["handoff"])
        assert len(secret_posts(s)) == 1


@pytest.mark.parametrize("fault", [None, "record", "running", "secret", "client"])
def test_unstarted_pod_custody_is_read_only_and_refuses_drift(handoff_case, fault):
    from platform_core.unstarted_pod_custody import UnstartedPodCustody

    s = handoff_case
    creation = s["creation"]
    before = (creation.directory / "creation.json").read_bytes()
    with s["make"](catalog=s["catalog"], creation=creation) as client:
        review = UnstartedPodCustody(creation, client, creation.pinned.digest)
        if fault == "record":
            review.expected_record_hash = "f" * 64
        elif fault == "running":
            s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
        elif fault == "secret":
            s["missing"].discard(s["secret_path"])
            s["objects"][s["secret_path"]] = {"kind": "Secret"}
        elif fault == "client":
            client.close()
        if fault:
            with pytest.raises(Rejected):
                review.observe()
        else:
            result = review.observe()
            assert result["original_pod_never_started"] and result["secret_absent"]
            assert result["retry_authorized"] is result["sender_restored"] is False
    assert (creation.directory / "creation.json").read_bytes() == before
    assert not secret_posts(s)


def test_unstarted_custody_reads_one_creation_snapshot_per_check(handoff_case, monkeypatch):
    from unittest.mock import Mock

    from platform_core.unstarted_pod_custody import UnstartedPodCustody

    creation = handoff_case["creation"]
    with handoff_case["make"](catalog=handoff_case["catalog"], creation=creation) as client:
        custody = UnstartedPodCustody(creation, client, creation.pinned.digest)
        read = Mock(wraps=creation._read)
        monkeypatch.setattr(creation, "_read", read)
        custody.current()
        read.assert_called_once_with()


def test_successor_reservation_preserves_original_send_and_has_no_transport(handoff_case):
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = handoff_case
    creation = s["creation"]
    before = (creation.directory / "creation.json").read_bytes()
    with s["make"](catalog=s["catalog"], creation=creation) as client:
        custody = UnstartedPodCustody(creation, client, creation.pinned.digest)
        reservation = UnstartedSecretReservation(custody, "1" * 64)
        record = reservation.reserve()
        assert record["native_send_authorized"] is False
        assert record["original_pod_uid"] == custody.selected["pod"]["uid"]
        data = (reservation.directory / "reservation.json").read_bytes()
        with pytest.raises(Rejected):
            reservation.reserve()
        with pytest.raises(FileExistsError):
            UnstartedSecretReservation(custody, "2" * 64).reserve()
        assert (reservation.directory / "reservation.json").read_bytes() == data
    assert (creation.directory / "creation.json").read_bytes() == before and not secret_posts(s)


def test_successor_reservation_refuses_secret_presence_before_local_creation(handoff_case):
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = handoff_case
    with s["make"](catalog=s["catalog"], creation=s["creation"]) as client:
        custody = UnstartedPodCustody(s["creation"], client, s["creation"].pinned.digest)
        reservation = UnstartedSecretReservation(custody, "1" * 64)
        s["missing"].discard(s["secret_path"])
        s["objects"][s["secret_path"]] = {"kind": "Secret"}
        with pytest.raises(Rejected):
            reservation.reserve()
        assert not reservation.directory.exists()
    assert not secret_posts(s)


def test_uncertain_successor_reservation_sync_never_releases_another_attempt(handoff_case, monkeypatch):
    import os

    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = handoff_case
    with s["make"](catalog=s["catalog"], creation=s["creation"]) as client:
        custody = UnstartedPodCustody(s["creation"], client, s["creation"].pinned.digest)
        reservation = UnstartedSecretReservation(custody, "1" * 64)

        def fail(fd):
            raise OSError("simulated-uncertain-sync")

        with monkeypatch.context() as patch:
            patch.setattr(os, "fsync", fail)
            with pytest.raises(OSError):
                reservation.reserve()
        assert reservation.directory.exists()
        with pytest.raises(Rejected):
            reservation.reserve()
        with pytest.raises(FileExistsError):
            UnstartedSecretReservation(custody, "2" * 64).reserve()
    assert not secret_posts(s)


@pytest.fixture
def successor_handoff(handoff_case):
    from platform_core.deletion_inventory import checksum
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
    from platform_core.writer_bootstrap import OriginalWriterOperator
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = handoff_case
    before = (s["creation"].directory / "creation.json").read_bytes()
    with s["make"](catalog=s["catalog"], creation=s["creation"]) as reader:
        custody = UnstartedPodCustody(s["creation"], reader, s["creation"].pinned.digest)
        reservation = UnstartedSecretReservation(custody, checksum(s["secret_body"]))
        reservation.reserve()
        handoff = PreparedSecretRelease(
            s["prepared_client"], s["handoff"].sources, s["secret_body"], successor=reservation
        ).reserve()
        operator = OriginalWriterOperator(
            s["creation"].selection,
            s["catalog"],
            handoff.sources,
            create=True,
            startup=s["startup"],
            pre_release=handoff,
        )
        s.update(successor=reservation, successor_handoff=handoff, successor_operator=operator)
        yield s
        operator.close()
    assert (s["creation"].directory / "creation.json").read_bytes() == before


def test_successor_handoff_sends_once_and_acknowledges_only_new_record(successor_handoff):
    s = successor_handoff
    with s["successor_operator"] as operator:
        assert not secret_posts(s) and operator.acquisitions._load()["slots"] == {}
        s["prepared_client"].release_prepared_holder(s["successor_handoff"])
        assert len(secret_posts(s)) == 1
        new = s["successor"]._read()["slots"]["secret"]
        old = s["creation"]._read()["slots"]["secret"]
        assert new["acknowledged"]["uid"] == s["objects"][s["secret_path"]]["metadata"]["uid"]
        assert old["acknowledged"] is None and old["dispatched"] and old["send_claimed"]
        assert s["successor"]._read()["native_send_authorized"] is False
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["successor_handoff"])
        assert len(secret_posts(s)) == 1


def test_successor_uncertain_response_consumes_only_new_attempt(successor_handoff):
    s = successor_handoff
    s["creation_uncertain"] = True
    with s["successor_operator"]:
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["successor_handoff"])
        assert len(secret_posts(s)) == 1
        assert s["successor"]._read()["slots"]["secret"]["acknowledged"] is None
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["successor_handoff"])
        assert len(secret_posts(s)) == 1


def test_successor_record_cannot_rebind_another_handoff(successor_handoff):
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = successor_handoff
    with pytest.raises(Rejected, match="original_handoff"):
        PreparedSecretRelease(
            s["prepared_client"], s["handoff"].sources, s["secret_body"], successor=s["successor"]
        )
    assert not secret_posts(s)


def test_successor_saved_record_cannot_restore_nonce(successor_handoff):
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = successor_handoff
    other = UnstartedSecretReservation(s["successor"].custody, s["successor"].body_sha256)
    other.used, other.pinned = True, s["successor"].pinned
    with pytest.raises(Rejected, match="original_reservation_required"):
        other._read()
    assert not secret_posts(s)


@pytest.mark.parametrize("fault", ["body", "custody", "record"])
def test_successor_drift_before_send_never_posts(successor_handoff, fault):
    s = successor_handoff
    with s["successor_operator"]:
        if fault == "body":
            s["successor_handoff"]._body["data"]["ca.pem"] = "broken"
        elif fault == "custody":
            s["successor"].custody.expected_record_hash = "f" * 64
        else:
            path = s["successor"].directory / "reservation.json"
            path.write_bytes(path.read_bytes() + b" ")
        with pytest.raises(Rejected):
            s["prepared_client"].release_prepared_holder(s["successor_handoff"])
        assert not secret_posts(s)


def test_controller_composes_original_client_and_successor_journal_once(handoff_case, controller):
    from contextlib import ExitStack
    from types import SimpleNamespace

    from platform_core.deletion_inventory import checksum
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation

    s = handoff_case
    original = (s["creation"].directory / "creation.json").read_bytes()
    with ExitStack() as stack:
        reader = stack.enter_context(s["make"](catalog=s["catalog"], creation=s["creation"]))
        custody = UnstartedPodCustody(s["creation"], reader, s["creation"].pinned.digest)
        reservation_path = UnstartedSecretReservation(custody, checksum(s["secret_body"])).directory
        live = dict(
            client=s["prepared_client"],
            preparation=None,
            stack=stack,
            selection=s["creation"].selection,
            catalog=s["catalog"],
            budget=s["startup"],
            helper=SimpleNamespace(custody=custody),
            scope={"secret_reservation_directory": str(reservation_path)},
        )
        operator = controller.prepare_and_release_holder(live, s["handoff"].sources, s["secret_body"])
        assert operator.pre_release.successor is live["secret_reservation"]
        assert operator.acquisitions._load()["slots"] == {} and len(secret_posts(s)) == 1
        assert live["secret_reservation"]._read()["slots"]["secret"]["acknowledged"] is not None
        assert (s["creation"].directory / "creation.json").read_bytes() == original


def test_successor_uncertain_send_claim_sync_stays_consumed(handoff_case, monkeypatch):
    from platform_core.deletion_inventory import checksum
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = handoff_case
    with s["make"](catalog=s["catalog"], creation=s["creation"]) as reader:
        reservation = UnstartedSecretReservation(
            UnstartedPodCustody(s["creation"], reader, s["creation"].pinned.digest),
            checksum(s["secret_body"]),
        )
        reservation.reserve()
        handoff = PreparedSecretRelease(
            s["prepared_client"], s["handoff"].sources, s["secret_body"], successor=reservation
        )

        def fail(record):
            raise OSError("simulated-uncertain-claim-sync")

        monkeypatch.setattr(reservation, "_save", fail)
        with pytest.raises(OSError):
            handoff.reserve()
        with pytest.raises(Rejected):
            handoff.reserve()
        with pytest.raises(FileExistsError):
            UnstartedSecretReservation(reservation.custody, reservation.body_sha256).reserve()
    assert not secret_posts(s)


@pytest.mark.parametrize("fault", [None, "running", "secret", "record"])
def test_new_delivery_gate_requires_actual_unstarted_custody(handoff_case, fault):
    from platform_core.unstarted_pod_custody import UnstartedPodCustody
    from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery
    from platform_core.writer_unstarted_delivery import UnstartedPublisherDelivery

    s = handoff_case
    creation = s["creation"]
    before = (creation.directory / "creation.json").read_bytes()
    with s["make"](catalog=s["catalog"], creation=creation) as reader:
        custody = UnstartedPodCustody(creation, reader, creation.pinned.digest)
        delivery = object.__new__(UnstartedPublisherDelivery)
        delivery.custody, delivery.creation = custody, creation
        record, plan = creation._read(), creation.active_plan()
        assert not RecoveredPublisherDelivery._unstarted_original(delivery, record, plan)
        if fault == "running":
            s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
        elif fault == "secret":
            s["missing"].discard(s["secret_path"])
            s["objects"][s["secret_path"]] = {"kind": "Secret"}
        elif fault == "record":
            custody.expected_record_hash = "f" * 64
        if fault:
            with pytest.raises(Rejected):
                delivery._unstarted_original(record, plan)
        else:
            assert delivery._unstarted_original(record, plan)
    assert (creation.directory / "creation.json").read_bytes() == before and not secret_posts(s)


def test_new_delivery_rejects_metadata_in_place_of_concrete_custody():
    from platform_core.writer_unstarted_delivery import UnstartedPublisherDelivery

    with pytest.raises(Rejected, match="concrete_custody"):
        UnstartedPublisherDelivery(unstarted_custody={"original_pod_never_started": True})


@pytest.fixture
def acknowledged_successor_review(successor_handoff):
    from datetime import timedelta

    from platform_core.writer_successor_secret_review import SuccessorSecretAcknowledgment

    s = successor_handoff
    with s["successor_operator"]:
        s["prepared_client"].release_prepared_holder(s["successor_handoff"])
        original = (s["creation"].directory / "creation.json").read_bytes()
        pod = deepcopy(s["objects"][s["pod_path"]])
        now = s["catalog"].clock()
        pod["status"] = {
            "phase": "Failed",
            "containerStatuses": [
                {
                    "name": "holder",
                    "restartCount": 0,
                    "state": {
                        "terminated": {
                            "exitCode": 1,
                            "reason": "Error",
                            "startedAt": (now - timedelta(seconds=50)).isoformat(),
                            "finishedAt": now.isoformat(),
                        }
                    },
                }
            ],
        }
        secret = deepcopy(s["objects"][s["secret_path"]])
        arguments = dict(
            parent_record_sha256=s["successor"].custody.expected_record_hash,
            reservation_sha256=s["successor"].pinned.digest,
            body_sha256=s["successor"].body_sha256,
        )
        before = len(s["requests"])
        yield s, pod, secret, arguments, SuccessorSecretAcknowledgment
        assert len(s["requests"]) == before
        assert (s["creation"].directory / "creation.json").read_bytes() == original


def test_successor_ack_review_preserves_both_journals_and_grants_no_sender(acknowledged_successor_review):
    from platform_core.holder_creation import HolderReplacementReview
    from platform_core.writer_successor_secret_review import review_failed_successor_holder

    s, pod, secret, args, cls = acknowledged_successor_review
    ack = cls(s["creation"], **args)
    assert ack.current() == s["successor"]._read()["slots"]["secret"]["acknowledged"]
    report = review_failed_successor_holder(ack, pod, secret)
    assert report["provided_snapshots_match"] and report["failed_unrestarted_process"]
    for key in [
        "sender_restored",
        "authenticated_native_read_performed",
        "remote_credentials_absent_proven",
        "retry_authorized",
        "creation_authorized",
        "deletion_authorized",
    ]:
        assert report[key] is False
    assert not any(hasattr(ack, name) for name in ["reserve", "dispatch", "claim_send", "acknowledge"])
    with pytest.raises(Rejected, match="acknowledged_parent_required"):
        HolderReplacementReview(s["creation"], pod, secret, existing_only=True)
    assert s["creation"]._read()["slots"]["secret"]["acknowledged"] is None


@pytest.mark.parametrize(
    "fault",
    [
        "missing_ack",
        "send_not_claimed",
        "wrong_body",
        "wrong_parent",
        "wrong_scope",
        "wrong_pod",
        "schema_bool",
        "authorization_flag",
        "extra_file",
        "hardlink",
    ],
)
def test_successor_ack_review_rejects_invalid_record_even_with_matching_hash(
    acknowledged_successor_review, fault
):
    import hashlib
    import json
    import os

    s, _, _, args, cls = acknowledged_successor_review
    path = s["successor"].directory / "reservation.json"
    value = json.loads(path.read_text())
    if fault == "missing_ack":
        value["slots"]["secret"]["acknowledged"] = None
    elif fault == "send_not_claimed":
        value["slots"]["secret"]["send_claimed"] = False
    elif fault == "wrong_body":
        value["slots"]["secret"]["body_sha256"] = "f" * 64
    elif fault == "wrong_parent":
        value["selection"]["parent_record_sha256"] = "f" * 64
    elif fault == "wrong_scope":
        value["scope_sha256"] = "f" * 64
    elif fault == "wrong_pod":
        value["original_pod_uid"] = str(uuid4())
    elif fault == "schema_bool":
        value["schema"] = True
    elif fault == "authorization_flag":
        value["native_send_authorized"] = True
    elif fault == "extra_file":
        (path.parent / "unexpected.json").write_text("{}")
    else:
        os.link(path, path.parent.parent / "outside-hardlink")
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")))
    args["reservation_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(Rejected):
        cls(s["creation"], **args)


@pytest.mark.parametrize(
    "fault",
    ["pod_uid", "secret_uid", "configuration", "running", "restart", "successful_exit", "reversed_time"],
)
def test_successor_ack_review_rejects_changed_or_nonterminal_snapshots(acknowledged_successor_review, fault):
    from platform_core.writer_successor_secret_review import review_failed_successor_holder

    s, pod, secret, args, cls = acknowledged_successor_review
    ack = cls(s["creation"], **args)
    if fault == "pod_uid":
        pod["metadata"]["uid"] = str(uuid4())
    elif fault == "secret_uid":
        secret["metadata"]["uid"] = str(uuid4())
    elif fault == "configuration":
        secret["data"]["ca.pem"] = "changed"
    elif fault == "running":
        pod["status"]["phase"] = "Running"
    elif fault == "restart":
        pod["status"]["containerStatuses"][0]["restartCount"] = 1
    elif fault == "successful_exit":
        pod["status"]["containerStatuses"][0]["state"]["terminated"]["exitCode"] = 0
    else:
        times = pod["status"]["containerStatuses"][0]["state"]["terminated"]
        times["startedAt"], times["finishedAt"] = times["finishedAt"], times["startedAt"]
    with pytest.raises(Rejected):
        review_failed_successor_holder(ack, pod, secret)


@pytest.mark.parametrize("existing", [False, True])
def test_acknowledged_replacement_uses_separate_ack_and_original_creation_gate(
    acknowledged_successor_review, existing, monkeypatch
):
    from platform_core.deletion_inventory import require
    from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
    from platform_core.holder_creation import HolderCreationJournal
    from platform_core.writer_pod import RunnerHolderPod
    from platform_core.writer_prepared_recovery import PreparedStartupRecovery

    s, pod, secret, args, cls = acknowledged_successor_review
    ack = cls(s["creation"], **args)
    # This test isolates the creation/ack adapter; the real nine-lock coordinator
    # and exclusive claim are exercised by the preparation tests.
    cap = object.__new__(PreparedStartupRecovery)
    cap.create, cap.scope, cap.claimed = True, "a" * 64, False

    def match(selection, catalog, binding):
        assert (
            selection is s["creation"].selection
            and catalog is s["catalog"]
            and binding == s["creation"].binding
        )

    def unprogressed():
        require(not cap.claimed, "test_preparation_claimed")

    cap.match, cap.unprogressed = match, unprogressed
    review = AcknowledgedSuccessorReplacement(
        ack, pod, secret, writer_preparation=cap, existing_only=existing
    )
    assert review.review["secret"] == ack.current()
    assert s["creation"]._read()["slots"]["secret"]["acknowledged"] is None
    reads = []
    original_read = s["creation"]._read

    def checked_read():
        reads.append(True)
        return original_read()

    with monkeypatch.context() as patch:
        patch.setattr(s["creation"], "_read", checked_read)
        review.current()
        # One original parent traversal per fresh graph walk, before and after.
        assert len(reads) == 2
        review.current()
        assert len(reads) == 4
    plan = RunnerHolderPod(s["catalog"], s["creation"].plan.image)
    if existing:
        with pytest.raises(Rejected, match="existing_only"):
            HolderCreationJournal(s["creation"].selection, plan, replacement=review, create=True)
    else:
        child = HolderCreationJournal(s["creation"].selection, plan, replacement=review, create=True)
        child.directory.mkdir(parents=True, mode=0o700)
        with child:
            body = child.prepare_pod()
            before = (child.directory / "creation.json").read_bytes()
            cap.claimed = True
            with pytest.raises(Rejected, match="test_preparation_claimed"):
                child.dispatch("pod", body)
            assert (child.directory / "creation.json").read_bytes() == before


def test_distinct_helper_keeps_original_admission_and_configuration(
    acknowledged_successor_review, runtime_certificates
):
    import hashlib
    import json

    from platform_core.deletion_inventory import checksum
    from platform_core.holder_acknowledged_replacement import prepare_preserved_helper
    from platform_core.holder_admission import admitted_holder_labels, holder_admission_revision
    from platform_core.holder_creation import HolderCreationJournal
    from platform_core.runner_drain import runner_work_preconditions
    from platform_core.runner_jobs import admission_objects, job_manifest
    from platform_core.writer_prepared_recovery import PreparedStartupRecovery
    from platform_core.writer_successor_secret_review import RetainedSecretAcknowledgment

    s, old_pod, old_secret, args, cls = acknowledged_successor_review
    original = s["creation"]
    earlier = cls(original, **args)
    row = json.loads(earlier.pinned.path.read_bytes())
    directory = original.selection.root / ".local/cloud/writer-stopped-secret-reservations" / ("f" * 64)
    directory.mkdir(parents=True, mode=0o700)
    receipt = {
        "path": str(directory),
        "helper_uid": earlier.selected["pod"]["uid"],
        "configuration_name": original.plan.secret_name,
        "creation_sha256": args["parent_record_sha256"],
        "coordinator_sha256": "c" * 64,
        "delivery_sha256": "d" * 64,
    }
    account = "a" * 64
    row["selection"].update(
        directory=str(directory), stopped_configuration=receipt, retained_account_sha256=account
    )
    row["scope_sha256"] = checksum(row["selection"])
    path = directory / "reservation.json"
    raw = json.dumps(row).encode()
    path.write_bytes(raw)
    path.chmod(0o600)
    receipt = {**receipt, "record_sha256": hashlib.sha256(raw).hexdigest()}
    ack = RetainedSecretAcknowledgment(
        original, receipt=receipt, account_sha256=account, body_sha256=args["body_sha256"]
    )
    with pytest.raises(Rejected, match="successor_ack_record_changed"):
        RetainedSecretAcknowledgment(
            original, receipt=receipt, account_sha256="b" * 64, body_sha256=args["body_sha256"]
        )
    preserved = (
        ack.pinned.path.read_bytes(),
        earlier.pinned.path.read_bytes(),
        deepcopy(old_pod),
        deepcopy(old_secret),
    )
    cap = object.__new__(PreparedStartupRecovery)
    cap.create, cap.scope = True, "a" * 64
    cap.match = lambda selection, catalog, binding: None
    cap.unprogressed = lambda: None
    parent_plan = original.plan
    _, contract = job_manifest(
        parent_plan.namespace,
        "example.invalid/runner@sha256:" + "a" * 64,
        {"service_id": parent_plan.binding["service_id"], "operation_id": str(uuid4()), "generation": 1},
        "a" * 64,
    )
    policy, binding = admission_objects(parent_plan.namespace, uuid4().hex[:12], contract["data"])[2:4]
    for obj in (policy, binding):
        obj["metadata"].update(uid=str(uuid4()), resourceVersion="1", generation=1)
    status = {"observedGeneration": 1, "typeChecking": {}}
    policy["status"] = status

    def pins(policy):
        return {
            key: object_pin(item, item["kind"], item["metadata"]["name"], None)
            for key, item in (("policy", policy), ("binding", binding))
        }

    creator = "arn:aws:iam::111122223333:user/holder-test"
    installed = holder_admission_revision(
        parent_plan, policy, binding, creator=creator, reviewed_pins=pins(policy)
    )["policy"]
    installed["status"] = status

    def prepare(candidate, secret=old_secret, *, predecessor=old_pod):
        return prepare_preserved_helper(
            ack,
            predecessor,
            secret,
            writer_preparation=cap,
            policy=candidate,
            binding=binding,
            creator=creator,
            reviewed_pins=pins(candidate),
        )

    child, revision = prepare(installed)
    plan = child.plan
    assert plan.name != parent_plan.name and plan.secret_name != parent_plan.secret_name
    assert plan.name == prepare(installed)[0].plan.name
    assert not child.directory.exists()
    assert (
        child.directory
        == HolderCreationJournal(
            original.selection,
            parent_plan,
            replacement=type(child.replacement)(earlier, old_pod, old_secret, writer_preparation=cap),
            create=True,
        ).directory
    )
    assert revision["installation_approved"] is False
    revised = revision["policy"]["spec"]
    previous = installed["spec"]
    assert revised["variables"][:-1] == previous["variables"]
    assert revised["variables"][-1]["name"] == "successorHolderAllowed"
    assert plan.secret_name in revised["variables"][-1]["expression"]
    for before, after in zip(previous["validations"], revised["validations"], strict=True):
        assert after["expression"].endswith(": (" + before["expression"] + ")")
    child.directory.mkdir(parents=True, mode=0o700)
    with child:
        manifest = child.prepare_pod()
        assert manifest["metadata"]["name"] == plan.name
        assert any(
            volume.get("secret", {}).get("secretName") == plan.secret_name
            for volume in manifest["spec"]["volumes"]
        )
        child.dispatch("pod", manifest)
        child.claim_send("pod", manifest)
        pending = deepcopy(manifest)
        pending["metadata"].update(
            uid=str(uuid4()), labels=admitted_holder_labels(manifest), resourceVersion="1"
        )
        pending["spec"] = admitted_holder_spec(manifest)
        pending["spec"]["nodeName"] = "simulated-selected-node"
        pending["status"] = {"phase": "Pending", "conditions": [{"type": "PodScheduled", "status": "True"}]}
        child.acknowledge("pod", manifest, pending)
        prefix = f"/api/v1/namespaces/{plan.namespace}"
        selected = plan.select(
            s["objects"][prefix],
            s["objects"][prefix + "/serviceaccounts/terraform"],
            pending,
            ack.selected["context"]["issuer"],
            reviewed_pod_pin=object_pin(pending, "Pod", plan.name, plan.namespace),
        )
        with pytest.raises(Rejected, match="holder_startup_original_context"):
            HolderStartupBudget(plan.binding, selected, plan.catalog.guard)
        startup = HolderStartupBudget(
            plan.binding, selected, plan.catalog.guard, preserved_replacement=child.replacement
        )
        assert startup.state == "prepared"
        client = s["make"](catalog=plan.catalog, creation=child, startup=startup)
        holder = PodStdioHoldingReader(
            plan.binding, selected, client, plan.catalog.guard, clock=plan.catalog.clock
        )
        configuration = child.prepare_secret(
            replace(s["secret_sources"], runner_holder=holder),
            {
                "address": "127.0.0.1",
                "port": 5443,
                "server_name": "operator.test",
                "certificate_sha256": runtime_certificates["pin"],
            },
            runtime_certificates["ca"],
        )
        metadata = configuration["metadata"]
        assert metadata["name"] == plan.secret_name and configuration["immutable"] is True
        assert metadata["ownerReferences"] == [
            {"apiVersion": "v1", "kind": "Pod", "name": plan.name, "uid": selected["pod"]["uid"]}
        ]

        # Startup auth is tested separately. Feed drain the selected plan and
        # isolate the fresh exec check to exercise the inventory exceptions.
        holder.collect = lambda: None
        snapshot = plan.catalog.guard(plan.binding)
        physical = s["secret_sources"].jobs.collect(plan.binding["service_id"])
        observed = plan.catalog.clock()
        physical.update(started_at=observed.isoformat(), observed_at=observed.isoformat())
        physical["pods"]["items"].extend([old_pod, pending])
        result = runner_work_preconditions(plan.binding, snapshot, physical, observed, holder=holder)
        assert result["retained_failed_holder_pods"] == result["original_live_holder_pods"] == 1
        orphan = deepcopy(pending)
        orphan["metadata"].update(name="foreign-holder", uid=str(uuid4()))
        physical["pods"]["items"].append(orphan)
        with pytest.raises(Rejected, match="foreign_or_orphan"):
            runner_work_preconditions(plan.binding, snapshot, physical, observed, holder=holder)
        physical["pods"]["items"][-3:] = [pending]
        with pytest.raises(Rejected, match="retained_holder_changed"):
            runner_work_preconditions(plan.binding, snapshot, physical, observed, holder=holder)
    bad_policy = deepcopy(installed)
    bad_policy["spec"]["validations"].pop()
    with pytest.raises(Rejected, match="holder_admission_original_policy_changed"):
        prepare(bad_policy)
    bad_secret = deepcopy(old_secret)
    bad_secret["data"].clear()
    with pytest.raises(Rejected):
        prepare(installed, bad_secret)
    restarted = deepcopy(old_pod)
    restarted["status"]["containerStatuses"][0]["restartCount"] = 1
    with pytest.raises(Rejected, match="failed_unrestarted_holder"):
        prepare(installed, predecessor=restarted)
    assert (ack.pinned.path.read_bytes(), earlier.pinned.path.read_bytes(), old_pod, old_secret) == preserved


def test_recovery_controller_prepares_static_attachment_and_tls_before_secret_release(
    secret_case, recovery_controller, monkeypatch
):
    from contextlib import ExitStack

    from platform_core.deletion_inventory import checksum

    s = secret_case
    release = HolderReleaseGate(s["startup"])
    marks = []
    with s["make"](
        catalog=s["catalog"], creation=s["creation"], startup=s["startup"], release=release
    ) as client:
        runner = PodStdioHoldingReader(
            s["creation"].binding, s["startup"].selected, client, s["catalog"].guard, clock=s["catalog"].clock
        )
        sources = replace(s["secret_sources"], runner_holder=runner)

        def attachment(reader, **options):
            assert reader is runner and options["startup"] is s["startup"]
            assert s["startup"].state == "prepared" and not secret_posts(s)
            marks.append("attachment")
            return object()

        def context():
            assert s["startup"].state == "prepared" and not secret_posts(s)
            marks.append("tls_context")
            return object()

        monkeypatch.setattr(recovery_controller, "PreparedHolderAttachment", attachment)
        monkeypatch.setattr(recovery_controller, "server_context", context)
        directory = (
            s["creation"].selection.root / ".local/cloud/writer-actions" / checksum(s["creation"].binding)
        )
        directory.mkdir(parents=True, mode=0o700)
        with ExitStack() as stack:
            live = dict(
                client=client,
                preparation=None,
                stack=stack,
                selection=s["creation"].selection,
                catalog=s["catalog"],
                budget=s["startup"],
                tools={"kubectl": Path("/tmp/reviewed-kubectl"), "aws": Path("/tmp/reviewed-aws")},
                installed={
                    "kubectl_binary_sha256": "a" * 64,
                    "aws_binary_sha256": "b" * 64,
                    "attach_kubeconfig": "/tmp/reviewed-kubeconfig",
                    "kubeconfig_sha256": "c" * 64,
                },
            )
            op = recovery_controller.prepare_and_release_holder(live, sources, s["secret_body"])
            assert marks == ["attachment", "tls_context"] and len(secret_posts(s)) == 1
            assert op.acquisitions._load()["slots"] == {} and s["startup"].state == "prepared"


@pytest.mark.parametrize("fault", ["ack_pointer", "ack_scope", "reservation_digest", "review_secret", "plan"])
def test_acknowledged_replacement_delegation_still_refuses_custody_drift(
    acknowledged_successor_review, fault
):
    from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
    from platform_core.writer_prepared_recovery import PreparedStartupRecovery

    s, pod, secret, args, cls = acknowledged_successor_review
    ack = cls(s["creation"], **args)
    cap = object.__new__(PreparedStartupRecovery)
    cap.create, cap.scope = False, "a" * 64
    cap.match = lambda selection, catalog, binding: None
    review = AcknowledgedSuccessorReplacement(ack, pod, secret, writer_preparation=cap, existing_only=True)
    if fault == "ack_pointer":
        review.acknowledgment = object()
    elif fault == "ack_scope":
        ack.scope = "f" * 64
    elif fault == "reservation_digest":
        ack.pinned.digest = "f" * 64
    elif fault == "review_secret":
        review.review["secret"]["uid"] = str(uuid4())
    else:
        s["creation"].plan.selected["pod"]["uid"] = str(uuid4())
    with pytest.raises(Rejected):
        review.current()


def test_expired_publisher_setup_refuses_before_reserving_a_secret(connected_preparation):
    from datetime import timedelta

    from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = connected_preparation
    sources = s["connected_sources"]
    budget = PublisherBootstrapDeadline(
        sources.publisher_holder.scope,
        (s["now"] - timedelta(seconds=119)).isoformat(),
        lambda: s["now"],
        monotonic=lambda: s["tick"],
    )
    original = (s["creation"].directory / "creation.json").read_bytes()
    s["now"] += timedelta(seconds=2)
    with pytest.raises(Rejected, match="preparation_expired"):
        PreparedSecretRelease(
            s["prepared_client"], sources, s["secret_body"], preparation_budget=budget
        ).reserve()
    assert (s["creation"].directory / "creation.json").read_bytes() == original
    assert not secret_posts(s) and s["startup"].state == "prepared"


def test_preparation_expiry_during_empty_operator_assembly_retains_claim_without_send(
    connected_preparation, monkeypatch
):
    from datetime import timedelta

    from platform_core import writer_bootstrap
    from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = connected_preparation
    sources = s["connected_sources"]
    budget = PublisherBootstrapDeadline(
        sources.publisher_holder.scope, s["now"].isoformat(), lambda: s["now"], monotonic=lambda: s["tick"]
    )
    handoff = PreparedSecretRelease(
        s["prepared_client"], sources, s["secret_body"], preparation_budget=budget
    ).reserve()
    actual = writer_bootstrap.EcrProbeJournal

    def expired(*args, **kwargs):
        s["now"] += timedelta(seconds=121)
        return actual(*args, **kwargs)

    monkeypatch.setattr(writer_bootstrap, "EcrProbeJournal", expired)
    with pytest.raises(Rejected, match="preparation_expired"):
        with writer_bootstrap.OriginalWriterOperator(
            s["creation"].selection,
            s["catalog"],
            sources,
            create=True,
            startup=s["startup"],
            pre_release=handoff,
        ):
            pytest.fail("expired setup must not return an operator")
    slot = s["creation"]._read()["slots"]["secret"]
    assert slot["send_claimed"] and slot["dispatched"] and slot["acknowledged"] is None
    assert not secret_posts(s) and handoff._phase == "failed"


def test_successor_guard_reads_the_original_creation_once_per_check(successor_handoff, monkeypatch):
    s = successor_handoff
    creation = s["creation"]
    read_plan = creation.read_selected_plan
    calls = []

    def counted():
        calls.append(None)
        return read_plan()

    monkeypatch.setattr(creation, "read_selected_plan", counted)
    handoff = s["successor_handoff"]
    for expected in (1, 2):
        assert handoff._current()["send_claimed"]
        assert len(calls) == expected
    assert not secret_posts(s)


def test_publisher_expiry_during_post_token_signing_blocks_transport(connected_preparation, monkeypatch):
    from datetime import timedelta

    from platform_core.writer_bootstrap import OriginalWriterOperator
    from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline
    from platform_core.writer_secret_release import PreparedSecretRelease

    s = connected_preparation
    sources, client = s["connected_sources"], s["prepared_client"]
    budget = PublisherBootstrapDeadline(
        sources.publisher_holder.scope,
        (s["now"] - timedelta(seconds=118)).isoformat(),
        lambda: s["now"],
        monotonic=lambda: s["tick"],
    )
    handoff = PreparedSecretRelease(client, sources, s["secret_body"], preparation_budget=budget).reserve()
    original_token = client._token

    def late_token():
        token = original_token()
        if client._pending_secret_release is handoff:
            s["now"] += timedelta(seconds=3)
            s["tick"] += 3
        return token

    monkeypatch.setattr(client, "_token", late_token)
    with OriginalWriterOperator(
        s["creation"].selection,
        s["catalog"],
        sources,
        create=True,
        startup=s["startup"],
        pre_release=handoff,
    ):
        with pytest.raises(Rejected, match="request_unavailable_no_raw_credentials_or_response"):
            client.release_prepared_holder(handoff)
    assert client.last_request_diagnostic["stage"] == "request_budget"
    assert client.last_request_diagnostic["category"] == "guard_rejected"
    slot = s["creation"]._read()["slots"]["secret"]
    assert slot["send_claimed"] and slot["dispatched"] and slot["acknowledged"] is None
    assert not secret_posts(s) and handoff._phase == "failed"
