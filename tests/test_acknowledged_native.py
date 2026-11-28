# ruff: noqa: F811
"""Working hook delegation with local journals and simulated provider clients."""

import hashlib
import importlib.util
import io
import json
import sys
import tarfile
from contextlib import ExitStack
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_acknowledged_window import case  # noqa: F401
from test_binding_helper_window import controller as base_controller  # noqa: F401

import platform_core.writer_acknowledged_native as native
import platform_core.writer_acknowledged_window as window
from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_connections import OriginalAwsReads


@pytest.fixture
def wired(case, base_controller, monkeypatch):
    t, cap, base = case, case["cap"], base_controller
    code_root = Path(native.__file__).parents[2]
    monkeypatch.syspath_prepend(str(code_root / "scripts"))
    spec = importlib.util.spec_from_file_location("native_replacement_test", code_root / native.REPLACEMENT)
    maintained = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maintained)
    calls, faults = [], {"preflight": None, "replacement": False, "cache_unknown": False, "result": False}
    ident = SimpleNamespace(
        context={"account_id": "111122223333", "principal_arn": "arn:aws:iam::111122223333:user/operator"},
        foundation={"state_bucket_name": "idp-state-abcdefghijklmnop"},
    )
    cap.resources = SimpleNamespace(identity=ident, select=lambda: {"reviewed": True})
    (cap.selection.root / ".local/cloud").mkdir(parents=True, mode=0o700)
    cap.context.creation = object()
    cap.context.review.scope["workflow_id"] = 1234
    cap.match_creation = lambda child: None
    monkeypatch.setattr(native, "AcknowledgedPreparationSuccessor", type(cap))

    class Code:
        code = code_root
        source_commit = "1" * 40

        def current(self):
            return deepcopy(t["proof"])

        def file(self, relative):
            return self.code / relative

        def module(self, module, relative):
            assert Path(module.__file__) == self.file(relative)

    monkeypatch.setattr(native, "VerifiedWorkingCode", Code)
    cache = t["ledger"] / "writer-working-cache"
    cache.mkdir(mode=0o700)
    script = (code_root / native.CACHE_CODE).read_bytes()
    (cache / "cache-window.py").write_bytes(script)
    (cache / "cache-window.py").chmod(0o600)
    daemon = dict(
        metadata=dict(uid="agent", generation=25),
        spec={"original": True},
        status=dict(
            observedGeneration=25,
            desiredNumberScheduled=1,
            numberReady=1,
            numberAvailable=1,
            updatedNumberScheduled=1,
        ),
    )
    review = dict(
        original_generation=25,
        original_daemonset_spec=daemon["spec"],
        daemonset_uid="agent",
        addon_arn="original-addon",
        addon_version="fixed",
    )
    cache_scope = dict(
        scope_sha256=checksum(review), controller_sha256=hashlib.sha256(script).hexdigest(), generation=25
    )
    durable_save(
        cache / "review.json",
        dict(scope=review, **{k: cache_scope[k] for k in ("scope_sha256", "controller_sha256")}),
    )
    addon = dict(
        status="ACTIVE", health={}, configurationValues="{}", addonArn="original-addon", addonVersion="fixed"
    )

    def describe(**kwargs):
        calls.append("addon-read")
        row = deepcopy(addon)
        if faults["preflight"] == "cache":
            row["configurationValues"] = '{"agent":{"changed":true}}'
        return {"addon": row}

    def sts(*args):
        calls.append("caller-read")
        return dict(
            Account="different" if faults["preflight"] == "caller" else ident.context["account_id"],
            Arn=ident.context["principal_arn"],
        )

    reads = object.__new__(OriginalAwsReads)
    reads.clients = {"eks": SimpleNamespace(describe_addon=describe), "s3": object()}
    reads._call = sts
    assert not hasattr(reads, "call")
    catalog = SimpleNamespace(binding=cap.binding, guard=lambda binding: None)
    cap.catalog = catalog
    reader = object()
    pod = dict(
        apiVersion="v1", kind="Pod", metadata=dict(name="old", namespace="ns", uid="old", resourceVersion="1")
    )
    secret = dict(
        apiVersion="v1",
        kind="Secret",
        metadata=dict(
            name="config",
            namespace="ns",
            uid="secret",
            resourceVersion="1",
            ownerReferences=[dict(apiVersion="v1", kind="Pod", name="old", uid="old")],
        ),
    )

    class Helper(maintained.NativeReplacement):
        def __init__(self):
            self.parent, self.catalog, self.selection = cap.context.creation, catalog, cap.selection
            self.client, self.reads = reader, reads
            self.review = SimpleNamespace(writer_preparation=cap)
            self.child = SimpleNamespace(
                replacement=self.review,
                directory=cap.selection.root / "new-helper",
                fd=None,
                plan=SimpleNamespace(selected={"same": True}, preserved_replacement=None),
            )
            self.originals, self.paths = {"pod": pod, "secret": secret}, {"pod": "pod", "secret": "secret"}
            self.scope = dict(binding=cap.binding, access_reviews=[{"allowed": True}])
            self.scope_hash = checksum(self.scope)
            self.output = self.approved_commit = None
            self.present = {"pod": True, "secret": True}

        def guard(self):
            cap.unprogressed()

        def check_original(self, kind):
            calls.append("check-" + kind)

        def access_reviews(self):
            return deepcopy(self.scope["access_reviews"])

        def get(self, path):
            return deepcopy(daemon)

        def delete(self, kind):
            calls.append("delete-" + kind)
            maintained.deletion_request(kind, self.originals[kind], pod if kind == "secret" else None)
            if faults["replacement"]:
                raise TimeoutError("simulated native response loss")
            self.present[kind] = False
            return 200, dict(apiVersion="v1", kind="Status", status="Success", code=200)

        def wait_absent(self, kind):
            assert self.present[kind] is False

        def prepare_child(self):
            self.child.directory.mkdir(mode=0o700)

        def create_child(self):
            calls.append("create-pod")
            self.child.fd = 1

        def verify_pending(self):
            return self.child.plan.selected

        def verify_no_secret(self):
            assert not self.present["secret"]

    helper = Helper()
    expected_native = dict(
        helper=helper.scope,
        cache=cache_scope,
        workflow_id=1234,
        fixture_manifest_digest="sha256:" + "a" * 64,
        resource_targets={"reviewed": True},
    )

    class Client:
        def __init__(self, *args, **kwargs):
            calls.append("scoped-client")
            self.last_request_diagnostic = None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def _pending_holder(self):
            calls.append("pending-read")

        def _absent_creation(self, kind):
            calls.append("no-secret-read")

    monkeypatch.setattr(native, "OriginalKubernetesClient", Client)
    monkeypatch.setattr(native, "HolderStartupBudget", lambda *a: SimpleNamespace(state="prepared"))
    monkeypatch.setattr(native, "HolderReleaseGate", lambda *a, **kw: SimpleNamespace(state="prepared"))
    with ExitStack() as stack:
        frame = dict(
            stack=stack,
            selection=cap.selection,
            catalog=catalog,
            identity=ident,
            reads=reads,
            github=object(),
            native_reader=reader,
            settings=object(),
            read_pool=object(),
            publications=object(),
            catalog_before={"old": True},
            tools={"aws": Path("/tmp/aws"), "kubectl": Path("/tmp/kubectl")},
            tls={"expires_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat()},
            installed={},
            pin={"aws_executable_sha256": "a" * 64, "kubeconfig_sha256": "b" * 64},
            connection=t["ledger"] / "tls",
            repository=code_root,
        )
        factory = native.WorkingAccountHooks(
            Code(),
            base,
            maintained,
            cap,
            helper,
            frame,
            cache_directory=cache,
            native_scope=expected_native,
            scope_document="docs/PROPOSAL.md",
        )
        adapter = window.AcknowledgedExecutionAdapter(
            cap, t["plan"], factory.hooks, source_commit="1" * 40, native_scope=expected_native
        )
        factory.bind(adapter)
        monkeypatch.setattr(base, "server_context", lambda: object())
        monkeypatch.setattr(
            base,
            "target_identity",
            lambda value: {"changed": True} if faults["preflight"] == "targets" else value,
        )
        monkeypatch.setattr(
            base,
            "catalog_rows",
            lambda settings: {"different": True} if faults["preflight"] == "catalog" else {"old": True},
        )
        monkeypatch.setattr(
            base,
            "fixture",
            lambda resources: {
                "digest": "wrong"
                if faults["preflight"] == "fixture"
                else expected_native["fixture_manifest_digest"]
            },
        )

        class Delivery:
            directory = Path(adapter.plan["paths"]["delivery_review"])

            def __enter__(self):
                cap._delivery = self
                return self

            def __exit__(self, *args):
                return None

        monkeypatch.setattr(base, "make_delivery", lambda *a, **kw: Delivery())

        def cache_operation(stage, expected):
            calls.append("cache-" + stage)
            if stage == "apply":
                durable_save(
                    cache / "execution.json",
                    dict(
                        scope_sha256=cache_scope["scope_sha256"],
                        stages={
                            "apply": {
                                "result": "unknown" if faults["cache_unknown"] else "verified",
                                "generation": 26,
                            }
                        },
                    ),
                )
                if faults["cache_unknown"]:
                    raise TimeoutError("simulated cache uncertainty")
            else:
                row = json.loads((cache / "execution.json").read_bytes())
                row["stages"]["restore"] = {"result": "verified", "generation": 27}
                durable_save(cache / "execution.json", row)

        monkeypatch.setattr(base, "cache_operation", cache_operation)

        def verify(live):
            calls.append("writer-verification")
            assert live is frame and live["preparation"] is cap and live["delivery"] is cap._delivery
            durable_save(
                adapter.execution / "window-result.json",
                dict(
                    scope_sha256="wrong" if faults["result"] else adapter.scope_sha256,
                    proofs_admitted=0,
                    resource_deletions=0,
                    shared_teardown=False,
                ),
            )

        monkeypatch.setattr(base, "verify_writers", verify)

        def git(args, **kwargs):
            data = window.__file__
            content = (
                Path(data).read_bytes()
                if args[-1].endswith("writer_acknowledged_window.py")
                else adapter.scope_sha256.encode()
            )
            return SimpleNamespace(returncode=0, stdout=content)

        monkeypatch.setattr(native.subprocess, "run", git)

        def approve():
            adapter.write_review()
            durable_save(
                adapter.review_directory / "window-approval.json",
                dict(
                    scope_sha256=adapter.scope_sha256,
                    controller_sha256=adapter.controller_sha256,
                    published_scope_commit="3" * 40,
                    explicit_owner_approval=True,
                ),
            )

        yield dict(
            factory=factory,
            adapter=adapter,
            approve=approve,
            calls=calls,
            faults=faults,
            frame=frame,
            cache=cache,
            helper=helper,
            base=base,
            code=Code(),
        )


def test_construction_and_direct_hook_calls_make_no_provider_requests(wired):
    t = wired
    assert not t["calls"] and not t["adapter"].execution.exists()
    for name in ("native_preflight", *window.STAGES, "restore_cache_if_owned"):
        with pytest.raises(Rejected, match="active_hook"):
            getattr(t["factory"], name)(t["adapter"].scope)
    assert not t["calls"]


def test_approved_wiring_uses_maintained_replacement_cache_and_delivery_paths_once(wired):
    t = wired
    t["approve"]()
    result = t["adapter"].execute()
    assert result["state"] == "completed" and result["native_writer_proof_claimed"] is False
    assert [v for v in t["calls"] if v.startswith("delete-")] == ["delete-secret", "delete-pod"]
    assert t["calls"].count("create-pod") == 1
    assert t["calls"].count("cache-apply") == t["calls"].count("cache-restore") == 1
    assert t["calls"].count("writer-verification") == 1
    original = list(t["calls"])
    with pytest.raises(Rejected):
        t["factory"].replace_helper(t["adapter"].scope)
    with pytest.raises(Rejected):
        t["adapter"].execute()
    assert t["calls"] == original


@pytest.mark.parametrize("fault", ["caller", "catalog", "cache", "fixture", "targets"])
def test_fresh_preflight_refuses_changed_working_inputs_before_any_write(wired, fault):
    t = wired
    t["approve"]()
    t["faults"]["preflight"] = fault
    with pytest.raises(Rejected):
        t["adapter"].execute()
    assert not t["adapter"].execution.exists()
    assert not any(v.startswith(("delete-", "cache-", "create-")) for v in t["calls"])


@pytest.mark.parametrize(
    "fault", ["originals", "paths", "tools", "tls", "identity", "module_path", "read_pool", "publications"]
)
def test_changed_bound_objects_are_refused_before_preflight(wired, fault):
    t = wired
    t["approve"]()
    if fault == "originals":
        t["helper"].originals["pod"]["metadata"]["uid"] = "other"
    elif fault == "paths":
        t["helper"].paths["pod"] = "/another"
    elif fault == "tools":
        t["frame"]["tools"]["aws"] = Path("/another")
    elif fault == "tls":
        t["frame"]["tls"]["expires_at"] = "changed"
    elif fault == "identity":
        t["frame"]["identity"] = object()
    elif fault in {"read_pool", "publications"}:
        t["frame"][fault] = object()
    else:
        t["base"].FOLDER = t["adapter"].execution.with_name("other")
    with pytest.raises(Rejected):
        t["adapter"].execute()
    assert not t["calls"] and not t["adapter"].execution.exists()


def test_unknown_replacement_preserves_consumed_send_and_skips_cache(wired):
    t = wired
    t["approve"]()
    t["faults"]["replacement"] = True
    with pytest.raises(Rejected):
        t["adapter"].execute()
    row = json.loads((t["helper"].output / "replacement-execution/state.json").read_bytes())
    assert (
        row["secret_deletions_requested"] == 1
        and row["pod_deletions_requested"] == row["pod_creations_requested"] == 0
    )
    assert not any(v.startswith("cache-") for v in t["calls"])
    before = list(t["calls"])
    with pytest.raises(Rejected):
        t["adapter"].execute()
    assert t["calls"] == before


def test_unknown_cache_apply_is_not_replaced_by_an_unowned_restore(wired):
    t = wired
    t["approve"]()
    t["faults"]["cache_unknown"] = True
    with pytest.raises(Rejected):
        t["adapter"].execute()
    row = json.loads((t["adapter"].execution / "window-execution.json").read_bytes())
    assert row["state"] == "cache_restoration_requires_review"
    assert t["calls"].count("cache-apply") == 1 and "cache-restore" not in t["calls"]


def test_foreign_writer_result_cannot_finish_the_window(wired):
    t = wired
    t["approve"]()
    t["faults"]["result"] = True
    with pytest.raises(Rejected):
        t["adapter"].execute()
    assert t["calls"].count("writer-verification") == 1 and t["calls"].count("cache-restore") == 1


@pytest.mark.parametrize("fault", [None, "namespace", "policy_spec", "policy_generation", "policy_warning"])
def test_helper_builder_checks_original_installation_without_get_delete_or_create(wired, monkeypatch, fault):
    from platform_core.deletion_inventory import object_pin

    t = wired
    cap = t["factory"].preparation
    frame = t["frame"]

    def obj(kind, name, namespace=None):
        m = dict(name=name, uid=kind + "-uid", resourceVersion="1")
        if namespace:
            m["namespace"] = namespace
        return dict(apiVersion="v1", kind=kind, metadata=m)

    originals = {
        "namespace": obj("Namespace", "ns"),
        "account": obj("ServiceAccount", "sa", "ns"),
        "policy": obj("ValidatingAdmissionPolicy", "policy"),
        "binding": obj("ValidatingAdmissionPolicyBinding", "binding"),
        "pod": obj("Pod", "holder", "ns"),
        "secret": obj("Secret", "config", "ns"),
        "node": obj("Node", "node"),
    }
    originals["policy"].update(
        spec={"fixed": True}, status={"observedGeneration": 1, "typeChecking": {"expressionWarnings": []}}
    )
    originals["policy"]["metadata"]["generation"] = 1
    originals["pod"]["spec"] = {"nodeName": "node"}
    originals["secret"]["metadata"]["ownerReferences"] = [
        dict(apiVersion="v1", kind="Pod", name="holder", uid=originals["pod"]["metadata"]["uid"])
    ]
    originals["node"]["metadata"]["labels"] = {"eks.amazonaws.com/nodegroup": "idp-development-main"}
    originals["node"]["status"] = {"conditions": [{"type": "Ready", "status": "True"}]}
    selected = {
        "namespace": object_pin(originals["namespace"], "Namespace", "ns", None),
        "service_account": object_pin(originals["account"], "ServiceAccount", "sa", "ns"),
    }

    class Plan:
        namespace, name, secret_name, image = "ns", "holder", "config", "image"

        def __init__(self, *args):
            self.selected = selected

        def manifest(self):
            return {"image": self.image}

    parent = SimpleNamespace(active_plan=lambda: Plan())
    cap.context.creation = parent
    cap.context.acknowledgment = object()

    class Review:
        def __init__(self, ack, pod, secret, **kwargs):
            assert (
                ack is cap.context.acknowledgment
                and pod == originals["pod"]
                and secret == originals["secret"]
            )
            self.writer_preparation = cap
            self.review = {"pinned": True}

    class Child:
        def __init__(self, selection, plan, **kwargs):
            self.plan = plan
            self.directory = cap.selection.root / "helper-child"

    monkeypatch.setattr(native, "AcknowledgedSuccessorReplacement", Review)
    monkeypatch.setattr(native, "RunnerHolderPod", Plan)
    monkeypatch.setattr(native, "HolderCreationJournal", Child)
    monkeypatch.setattr(
        native,
        "RetainedHolderInstallation",
        lambda selection: SimpleNamespace(paths=lambda: {"policy": "/policy", "binding": "/binding"}),
    )
    frame["pin"].update(
        policy_spec_sha256=checksum(originals["policy"]["spec"]),
        reviewed_current_pins={
            "binding": object_pin(originals["binding"], "ValidatingAdmissionPolicyBinding", "binding", None)
        },
    )
    durable_save(
        cap.context.review.ledger / "holder-installation-execution/approved-window/state.json",
        dict(policy_uid=originals["policy"]["metadata"]["uid"], policy_generation=1),
    )
    client = native.OriginalKubernetesClient()
    client.catalog = cap.catalog
    client.selected_base_url = "https://eks.invalid"
    client.tls = True
    frame["native_reader"] = client
    t["calls"].clear()
    import httpx

    monkeypatch.setattr(
        native.httpx,
        "HTTPTransport",
        lambda **kw: httpx.MockTransport(lambda r: pytest.fail("Builder sent a native request")),
    )
    if fault == "namespace":
        originals["namespace"]["metadata"]["uid"] = "another"
    elif fault == "policy_spec":
        originals["policy"]["spec"]["fixed"] = False
    elif fault == "policy_generation":
        originals["policy"]["status"]["observedGeneration"] = 2
    elif fault == "policy_warning":
        originals["policy"]["status"]["typeChecking"]["expressionWarnings"].append({"warning": "bad"})
    if fault:
        with pytest.raises(Rejected):
            native.reviewed_helper(t["code"], t["factory"].maintained, cap, frame, originals)
    else:
        helper = native.reviewed_helper(t["code"], t["factory"].maintained, cap, frame, originals)
        assert helper.parent is parent and not helper.child.directory.exists()
    assert not t["calls"]


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("changed", [False, True])
def test_original_source_collection_checks_targets_in_both_scope_layouts(
    base_controller, monkeypatch, nested, changed
):
    base, calls = base_controller, []
    now = datetime.now(UTC).isoformat()
    sources = SimpleNamespace(
        runner_selected=dict(selected_at=now, state_observation=dict(started_at=now, observed_at=now))
    )

    class Resources:
        def __init__(self, *args, **kwargs):
            calls.append("construct")

        def select(self):
            return {"target": "changed" if changed else "reviewed"}

        def sources(self, *args):
            calls.append("sources")
            return sources

    monkeypatch.setattr(base, "ConnectedWriterResources", Resources)
    monkeypatch.setattr(base, "target_identity", deepcopy)
    monkeypatch.setattr(base, "RunnerDrainReader", lambda client: client)
    scope = dict(resource_targets={"target": "reviewed"})
    live = dict(
        identity=object(),
        catalog=SimpleNamespace(clock=lambda: datetime.now(UTC)),
        tools={"aws": Path("/tmp/aws")},
        installed={"aws_binary_sha256": "a" * 64},
        read_pool=object(),
        publications=object(),
        client=object(),
        scope=dict(native=scope) if nested else scope,
    )
    if changed:
        with pytest.raises(AssertionError):
            base.collect_sources(live, object(), object(), object(), SimpleNamespace(collect=lambda: None))
        assert calls == ["construct"]
    else:
        _, result = base.collect_sources(
            live, object(), object(), object(), SimpleNamespace(collect=lambda: None)
        )
        assert result is sources and calls == ["construct", "sources"]


def test_existing_delivery_entry_selects_the_acknowledged_journal_without_legacy_branches(
    base_controller, tmp_path, monkeypatch
):
    import platform_core.writer_acknowledged_delivery as delivery
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor

    base = base_controller
    base.CONNECTION = tmp_path / "connection"
    (base.CONNECTION / "tls").mkdir(parents=True)
    (base.CONNECTION / "tls/ca.pem").write_text("test-ca")
    preparation = object.__new__(AcknowledgedPreparationSuccessor)
    creation, expected, calls = object(), object(), []
    monkeypatch.setattr(
        delivery,
        "AcknowledgedPublisherDelivery",
        lambda *args, **kwargs: calls.append((args, kwargs)) or expected,
    )
    live = dict(
        preparation=preparation,
        creation=creation,
        selection=object(),
        catalog=object(),
        github=object(),
        reads=SimpleNamespace(clients={"s3": object()}),
        identity=SimpleNamespace(
            foundation={"state_bucket_name": "bucket"}, context={"account_id": "account"}
        ),
        source="f" * 40,
        tls={"endpoint": {"address": "127.0.0.1"}},
    )
    assert base.make_delivery(live, create=True) is expected
    assert calls[0][1] == dict(preparation=preparation, creation=creation, create=True)


def test_existing_release_entry_selects_the_acknowledged_controller_and_records_real_milestones(
    base_controller, monkeypatch
):
    import platform_core.writer_acknowledged_controller as controller
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor

    base, calls = base_controller, []
    prep = object.__new__(AcknowledgedPreparationSuccessor)
    operator, handoff, attachment, tls, budget = (object() for _ in range(5))

    def prepare(**kwargs):
        assert kwargs["preparation"] is prep and kwargs["tls_context"] is tls
        kwargs["checkpoint"]("operator_assembled")
        kwargs["checkpoint"]("resources_bound_before_release")
        return controller.AcknowledgedHolderPreparation(operator, attachment, tls, handoff, budget)

    monkeypatch.setattr(controller, "prepare_acknowledged_holder", prepare)
    monkeypatch.setattr(base, "server_context", lambda: tls)
    monkeypatch.setattr(base, "startup_checkpoint", lambda live, name: calls.append(name))
    live = dict(
        preparation=prep,
        stack=object(),
        client=object(),
        resources=object(),
        tools={"kubectl": Path("/tmp/kubectl"), "aws": Path("/tmp/aws")},
        installed={
            "kubectl_binary_sha256": "a" * 64,
            "aws_binary_sha256": "b" * 64,
            "attach_kubeconfig": "/tmp/config",
            "kubeconfig_sha256": "c" * 64,
        },
    )
    assert base.prepare_and_release_holder(live, object(), object()) is operator
    assert calls == ["operator_assembled", "resources_bound_before_release", "secret_created"]
    assert live["secret_handoff"] is handoff and live["prepared_attachment"] is attachment
    assert live["publisher_bootstrap_budget"] is budget


@pytest.fixture
def verified_code(tmp_path):
    code = tmp_path / "code"
    receipt = tmp_path / "receipt"
    receipt.mkdir(mode=0o700)
    root = Path(native.__file__).parents[2]
    names = (native.SELF, native.BASE, native.REPLACEMENT, native.CACHE_CODE)
    hashes = {}
    for name in names:
        p = code / name
        p.parent.mkdir(parents=True, exist_ok=True)
        data = (root / name).read_bytes()
        p.write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as archive:
        for name in names:
            archive.add(code / name, arcname=name, recursive=False)
    archive = raw.getvalue()
    (receipt / "source.tar.gz").write_bytes(archive)
    (receipt / "source.tar.gz").chmod(0o600)
    durable_save(receipt / "input-hashes.json", hashes)
    proof = dict(
        source_commit="1" * 40,
        success=True,
        source_input_count=len(names),
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    durable_save(receipt / "verification.json", proof)
    spec = importlib.util.spec_from_file_location("verified_native_copy", code / native.SELF)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    sha = hashlib.sha256((receipt / "verification.json").read_bytes()).hexdigest()
    return module.VerifiedWorkingCode(code, receipt / "verification.json", sha), code, receipt


def test_verified_code_rechecks_unchanged_archive_receipt_and_module_bytes(verified_code):
    source, code, receipt = verified_code
    assert source.current()["success"] is True
    path = code / native.BASE
    before = path.read_bytes()
    path.write_bytes(before + b"\n# altered\n")
    with pytest.raises(Rejected):
        source.current()
    path.write_bytes(before)
    assert source.current()["success"] is True


@pytest.mark.parametrize("name", ["source.tar.gz", "verification.json", "input-hashes.json"])
def test_archive_or_receipt_replacement_refuses_source_lease(verified_code, name):
    source, code, receipt = verified_code
    p = receipt / name
    before = p.read_bytes()
    p.write_bytes(before + b"\n")
    with pytest.raises((Rejected, ValueError)):
        source.current()


@pytest.mark.parametrize("expired", [False, True])
def test_failed_helper_path_publishes_inside_original_window_before_runner_wait(
    base_controller, monkeypatch, tmp_path, expired
):
    from datetime import UTC, datetime

    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
    from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline

    base = base_controller
    base.CONNECTION = tmp_path / "connection"
    (base.CONNECTION / "tls").mkdir(parents=True)
    (base.CONNECTION / "tls/ca.pem").write_text("test-ca")
    base.FOLDER = tmp_path
    calls = []
    now = datetime(2026, 11, 28, tzinfo=UTC)
    tick = 0
    budget = PublisherBootstrapDeadline("publisher", now.isoformat(), lambda: now, monotonic=lambda: tick)
    operator = object()
    binding = {"service_id": "fixture"}
    sdk = object()
    mailbox = object()
    catalog = SimpleNamespace(
        binding=binding,
        clock=lambda: now,
        guard=lambda value: {"execution": {"plan": {"ownership": {"branch": "fixture"}}}},
    )
    publisher = SimpleNamespace(scope="publisher", selected={"job_id": 1})
    preparation = object.__new__(AcknowledgedPreparationSuccessor)

    def sign(current, bucket, owner, guard, client, *, clock):
        assert (current, bucket, owner, guard, client, clock) == (
            binding,
            "bucket",
            "owner",
            catalog.guard,
            sdk,
            catalog.clock,
        )
        calls.append("sign")
        return SimpleNamespace(holder=mailbox)

    def release(live, sources, secret):
        nonlocal tick
        calls.append("acknowledge")
        live["publisher_bootstrap_budget"] = budget
        tick = 116 if expired else 113
        return operator

    def publish(selected, payload, *, preparation_budget):
        nonlocal tick
        assert (selected, payload, preparation_budget) == (operator, mailbox, budget)
        tick += 4
        preparation_budget.remaining(publisher.scope)
        calls.append("publish")

    def wait_runner(live, selected):
        nonlocal tick
        assert selected is operator
        tick += 8
        assert tick > 120
        calls.append("runner")
        raise Rejected("fixture_stop_after_startup_order")

    delivery = SimpleNamespace(
        s3=sdk,
        prepare_grant=lambda: calls.append("grant"),
        install_secret=lambda: calls.append("install"),
        dispatch=lambda: calls.append("dispatch") or {"workflow_run_id": 1},
        publish=publish,
    )
    monkeypatch.setattr(base, "prepare_mailboxes", sign)
    monkeypatch.setattr(base, "wait_for_job", lambda *args: publisher)
    monkeypatch.setattr(base, "PodStdioHoldingReader", lambda *args, **kwargs: object())
    monkeypatch.setattr(base, "service_name", lambda value: "fixture")
    monkeypatch.setattr(base, "object_pin", lambda *args: {})
    monkeypatch.setattr(
        base.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="f" * 40 + "\trefs/heads/fixture\n"),
    )
    monkeypatch.setattr(base, "DeploymentWriterReader", lambda *args: SimpleNamespace(collect=lambda: None))
    monkeypatch.setattr(base, "collect_sources", lambda *args: (object(), object()))
    monkeypatch.setattr(base, "prepare_and_release_holder", release)
    monkeypatch.setattr(base, "open_prepared_runner", wait_runner)
    live = dict(
        catalog=catalog,
        stack=object(),
        scope={"workflow_id": 1},
        delivery=delivery,
        preparation=preparation,
        publications=SimpleNamespace(reader=object()),
        source="f" * 40,
        identity=SimpleNamespace(foundation={"state_bucket_name": "bucket"}, context={"account_id": "owner"}),
        active=SimpleNamespace(selected={}),
        client=SimpleNamespace(get=lambda route: SimpleNamespace(status_code=200, json=lambda: {})),
        creation=SimpleNamespace(active_plan=lambda: SimpleNamespace(configuration=lambda *args: {})),
        tls={"endpoint": {}},
    )
    failure = "publisher_bootstrap_preparation_expired" if expired else "fixture_stop_after_startup_order"
    with pytest.raises(Rejected, match=failure):
        base.verify_writers(live)
    assert calls == ["grant", "sign", "install", "dispatch", "acknowledge"] + (
        [] if expired else ["publish", "runner"]
    )
