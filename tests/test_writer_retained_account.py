import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from test_writer_recovery_driver import rehearsal_for

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.writer_acknowledged_native import VerifiedWorkingCode
from platform_core.writer_bootstrap import WriterBootstrapSources
from platform_core.writer_connections import CLUSTER, POD_IDENTITY_ADDON, OriginalAwsReads
from platform_core.writer_context import REPOSITORY, GithubHoldingReader
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_kubernetes import AGENT, OriginalKubernetesClient
from platform_core.writer_operator import _private_json
from platform_core.writer_retained_account import RetainedAccountObservations
from platform_core.writer_retained_recovery_execution import RetainedRecoveryHooks, execute_retained_recovery

pytest_plugins = ("test_stopped_preparation_review",)
ACCOUNT = "111122223333"
OPERATOR = f"arn:aws:iam::{ACCOUNT}:user/fixture"
BUCKET = "idp-state-abcdefghijklmnop"
PREFIX = "/api/v1/namespaces/original"
SOURCE = "3" * 40


@pytest.fixture
def account(stopped, monkeypatch):
    calls = []
    inputs = rehearsal_for(stopped)
    cache = stopped["values"]["cache_review"]["scope"]
    addon = {
        "clusterName": CLUSTER,
        "addonName": POD_IDENTITY_ADDON,
        "addonArn": cache["addon_arn"],
        "addonVersion": cache["addon_version"],
        "status": "ACTIVE",
        "health": {"issues": []},
    }
    daemon = {
        "apiVersion": "apps/v1",
        "kind": "DaemonSet",
        "metadata": {
            "uid": cache["daemonset_uid"],
            "name": POD_IDENTITY_ADDON,
            "namespace": "kube-system",
            "generation": 27,
        },
        "spec": cache["original_daemonset_spec"],
        "status": {
            "observedGeneration": 27,
            "numberReady": 1,
            "numberAvailable": 1,
            "updatedNumberScheduled": 1,
            "desiredNumberScheduled": 1,
        },
    }
    with stopped["freeze"]() as review:
        code = object.__new__(VerifiedWorkingCode)
        code.source_commit = SOURCE
        monkeypatch.setattr(code, "current", lambda: {"source_commit": SOURCE})
        code_root = Path(__file__).resolve().parents[1]
        monkeypatch.setattr(code, "file", lambda name: code_root / name)
        reads = object.__new__(OriginalAwsReads)
        reads.identity = SimpleNamespace(
            context={"account_id": ACCOUNT, "principal_arn": OPERATOR},
            selection=SimpleNamespace(root=review.runtime),
            foundation={"state_bucket_name": BUCKET},
        )

        def aws(service, method, **kwargs):
            calls.append((service, method))
            if (service, method) == ("sts", "get_caller_identity"):
                assert kwargs == {}
                return {"Account": ACCOUNT, "Arn": OPERATOR}
            assert (service, method, kwargs) == (
                "eks",
                "describe_addon",
                {"clusterName": CLUSTER, "addonName": POD_IDENTITY_ADDON},
            )
            return {"addon": addon}

        monkeypatch.setattr(reads, "_call", aws)
        github = object.__new__(PrivateGithubDelivery)

        def gh(args):
            assert args[:3] == ["api", "--method", "GET"]
            calls.append(("github", args[3]))
            return json.dumps(
                {
                    f"repos/{REPOSITORY}/actions/runs/123": inputs["run"],
                    f"repos/{REPOSITORY}/actions/jobs/456": inputs["job"],
                }[args[3]]
            ).encode()

        monkeypatch.setattr(github, "_run", gh)
        paths = {
            PREFIX: (200, inputs["namespace"]),
            PREFIX + "/serviceaccounts/terraform": (200, inputs["service_account"]),
            PREFIX + "/pods/holder": (200, inputs["pod"]),
            PREFIX + "/secrets/holder-profile": (404, inputs["configuration"]["body"]),
            AGENT: (200, daemon),
        }

        def transport(request):
            calls.append((request.method, request.url.path))
            status, data = paths[request.url.path]
            return httpx.Response(status, json=data)

        kube = object.__new__(OriginalKubernetesClient)
        httpx.Client.__init__(
            kube,
            transport=httpx.MockTransport(transport),
            base_url="https://eks.invalid",
            headers={"Accept-Encoding": "identity"},
        )
        kube.origin = "https://eks.invalid/"
        kube.retained_review = review
        kube._retained_paths = frozenset(paths)
        kube.catalog = SimpleNamespace(binding=review.binding)
        kube.authenticated, kube.poisoned = True, False
        kube.reads, kube.identity = reads, reads.identity
        kube.clock = lambda: datetime(2026, 11, 21, 18, tzinfo=UTC)

        def send(request, **kwargs):
            kube._route(request)
            return httpx.Client.send(kube, request, **kwargs)

        monkeypatch.setattr(kube, "send", send)
        with closing(kube):
            adapter = RetainedAccountObservations(review, code, kube, github)
            yield SimpleNamespace(
                adapter=adapter,
                review=review,
                kube=kube,
                calls=calls,
                paths=paths,
                addon=addon,
                daemon=daemon,
                inputs=inputs,
                stopped=stopped,
            )


def test_account_adapter_reads_only_original_targets(account):
    a = account
    assert a.calls == []
    assert a.adapter.observe(a.adapter._scope) == {k: v for k, v in a.inputs.items() if k != "kind"}
    assert a.calls == [
        ("sts", "get_caller_identity"),
        ("github", f"repos/{REPOSITORY}/actions/runs/123"),
        ("github", f"repos/{REPOSITORY}/actions/jobs/456"),
        ("eks", "describe_addon"),
        ("GET", AGENT),
        ("GET", PREFIX),
        ("GET", PREFIX + "/serviceaccounts/terraform"),
        ("GET", PREFIX + "/pods/holder"),
        ("GET", PREFIX + "/secrets/holder-profile"),
    ]


@pytest.mark.parametrize(
    "mode", ["wrong_addon", "wrong_daemon", "not_ready", "present", "wrong_source", "wrong_scope"]
)
def test_original_account_observations_fail_closed(account, mode):
    a = account
    scope = a.adapter._scope
    if mode == "wrong_addon":
        a.addon["addonArn"] += "-different"
    elif mode == "wrong_daemon":
        a.daemon["metadata"]["uid"] = "replacement"
    elif mode == "not_ready":
        a.daemon["status"]["numberReady"] = True
    elif mode == "present":
        a.paths[PREFIX + "/secrets/holder-profile"] = (200, {})
    elif mode == "wrong_source":
        a.inputs["run"]["head_sha"] = "4" * 40
    else:
        scope = {**scope, "source_commit": "4" * 40}
    with pytest.raises(Rejected):
        a.adapter.observe(scope)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", PREFIX + "/secrets"),
        ("GET", PREFIX + "/secrets/another"),
        ("GET", PREFIX + "/pods/another"),
        ("GET", AGENT + "?watch=true"),
        ("POST", PREFIX + "/secrets"),
        ("DELETE", PREFIX + "/pods/holder"),
        ("POST", "/apis/authentication.k8s.io/v1/tokenreviews"),
    ],
)
def test_retained_kubernetes_reader_refuses_extra_routes(account, method, path):
    previous = list(account.calls)
    with pytest.raises(Rejected):
        account.kube.request(method, path, json={})
    assert account.calls == previous


@pytest.mark.parametrize(
    "failure",
    [None, "same_body", "old_nonce", "wrong_claim", "expired", "expires_before_send", "altered_receipt"],
)
def test_configuration_reservation_binds_new_delivery_and_preserves_old_claim(account, monkeypatch, failure):
    a = account
    scope = a.adapter._scope
    paths = {k: Path(v) for k, v in scope["paths"].items()}
    original = {name: path.read_bytes() for name, path in a.stopped["paths"].items()}
    check = object.__new__(UnstartedPodCustody)
    check.selected = {"pod": scope["retained_helper_pin"]}
    check.scope = "c" * 64
    check.expected_record_hash = scope["parent_digests"]["creation"]
    plan = SimpleNamespace(catalog=a.kube.catalog, secret_name="holder-profile")
    check.creation = SimpleNamespace(
        directory=a.stopped["directories"]["creation"],
        plan=plan,
        binding=scope["binding"],
        scope="a" * 64,
        selection=a.kube.identity.selection,
        active_plan=lambda: plan,
    )
    check.current = lambda: None
    check.observe = lambda: {"observed_at": a.kube.clock().isoformat()}
    holder = object.__new__(GithubHoldingReader)
    holder.selected = {"context": {"source": SOURCE, "run_id": "789", "attempt": "1"}, "workflow_id": 321}
    holder.scope = "d" * 64
    holder.collect = lambda: None
    budget_calls = []

    def remaining(selected):
        assert selected == holder.scope
        budget_calls.append(selected)
        if failure == "expired" or (failure == "expires_before_send" and len(budget_calls) == 3):
            raise Rejected("publisher_bootstrap_preparation_expired")

    holder.bootstrap_budget = lambda: SimpleNamespace(remaining=remaining)
    sources = WriterBootstrapSources(
        {}, None, {}, None, None, None, holder, SimpleNamespace(selected={}), None, None, {}, None
    )
    plan.configuration = lambda *args: {"private-profile": "only a fixture"}
    if failure == "same_body":
        import platform_core.writer_retained_account as retained

        monkeypatch.setattr(
            retained, "checksum", lambda value: "b" * 64 if "private-profile" in value else checksum(value)
        )
    if failure == "wrong_claim":
        check.expected_record_hash = "0" * 64

    def prepare_coordinator(current, receipts):
        durable_save(paths["coordinator"] / "preparation.json", {"fixture": "coordinator"})
        return {
            "path": str(paths["coordinator"]),
            "helper_uid": scope["retained_helper_pin"]["uid"],
            "record_sha256": _private_json(paths["coordinator"] / "preparation.json")[1],
        }

    def prepare_delivery(current, receipts):
        path = paths["delivery"] / "delivery.json"
        durable_save(
            path,
            {
                "binding": scope["binding"],
                "scope": {"source": SOURCE, "owner": ACCOUNT, "bucket": BUCKET},
                "nonce": "old-delivery-nonce" if failure == "old_nonce" else "fresh-delivery-nonce",
                "steps": {
                    "secret": {"state": "checked"},
                    "dispatch": {"state": "checked", "response": {"workflow_run_id": 789}},
                },
            },
        )
        return dict(
            path=str(paths["delivery"]),
            source_commit=SOURCE,
            run_id=789,
            attempt=1,
            record_sha256=_private_json(path)[1],
        )

    def reserve(current, receipts):
        if failure == "altered_receipt" and receipts:
            receipts["prepare_delivery"]["run_id"] = 790
        return a.adapter.reserve_configuration(
            current, receipts, custody=check, sources=sources, endpoint={}, ca=""
        )

    sends = []

    def stop_before_sender(*args):
        sends.append("entered")
        raise Rejected("fixture_no_sender")

    approval = a.review.ledger / "local-fixture-approval.json"
    durable_save(
        approval,
        {
            "scope_sha256": checksum(scope),
            "controller_sha256": scope["controller_sha256"],
            "published_scope_commit": SOURCE,
            "explicit_owner_approval": True,
        },
    )
    with pytest.raises(Rejected, match="active_stage_required"):
        reserve(scope, {})
    assert not paths["configuration"].exists()
    hooks = RetainedRecoveryHooks(
        a.adapter.observe, prepare_coordinator, prepare_delivery, reserve, stop_before_sender
    )
    with pytest.raises(Rejected, match="stopped_requires_review"):
        execute_retained_recovery(
            a.review.path, a.review.digest, source_commit=SOURCE, approval=approval, hooks=hooks
        )
    if failure in {None, "expires_before_send"}:
        record, _ = _private_json(paths["configuration"] / "reservation.json")
        assert record["state"] == "reserved"
        assert record["slots"]["secret"] == {
            "body_sha256": checksum({"private-profile": "only a fixture"}),
            "dispatched": False,
            "send_claimed": False,
            "acknowledged": None,
        }
        assert "only a fixture" not in json.dumps(record)
    else:
        assert not paths["configuration"].exists()
    assert sends == (["entered"] if failure is None else [])
    assert all(method != "POST" for method, _ in a.calls)
    assert {name: path.read_bytes() for name, path in a.stopped["paths"].items()} == original
