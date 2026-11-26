"""Synthetic retained files/locks only; the review never opens account clients."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum, object_pin
from platform_core.runner_contract import Rejected
from platform_core.writer_stopped_preparation import StoppedPreparationReview, file_pin


@pytest.fixture
def stopped(tmp_path):
    runtime, ledger = tmp_path / "runtime", tmp_path / "ledger"
    cloud = runtime / ".local/cloud"
    cloud.mkdir(parents=True, mode=0o700)
    ledger.mkdir(mode=0o700)
    directories = {
        "creation": cloud / "creation",
        "coordinator": cloud / "coordinator",
        "delivery": cloud / "delivery",
        "review": ledger / "review",
        "execution": ledger / "execution",
    }
    for p in directories.values():
        p.mkdir(mode=0o700)
    (directories["execution"] / "helper").mkdir(mode=0o700)
    binding = {"service_id": "original-service", "action_id": "original-action"}
    pod = dict(
        apiVersion="v1",
        kind="Pod",
        metadata=dict(name="holder", namespace="original", uid="original-pod", resourceVersion="1"),
        spec=dict(
            nodeName="original-node",
            containers=[dict(name="holder", image="verified-image")],
            volumes=[dict(name="holder-config", secret=dict(secretName="holder-profile", optional=False))],
        ),
        status=dict(phase="Pending", conditions=[dict(type="PodScheduled", status="True")]),
    )
    namespace = dict(
        kind="Namespace", metadata=dict(name="original", uid="namespace-uid", resourceVersion="1")
    )
    service_account = dict(
        kind="ServiceAccount",
        metadata=dict(name="terraform", namespace="original", uid="account-uid", resourceVersion="1"),
    )
    selected = dict(
        context={"pod_uid": pod["metadata"]["uid"]},
        pod=object_pin(pod, "Pod", "holder", "original"),
        namespace=object_pin(namespace, "Namespace", "original", None),
        service_account=object_pin(service_account, "ServiceAccount", "terraform", "original"),
    )
    plan = dict(
        paths=dict(
            coordinator_review=str(directories["coordinator"]),
            delivery_review=str(directories["delivery"]),
            window_review=str(directories["execution"]),
        )
    )
    cache_scope = dict(
        original_generation=25,
        restore=dict(configurationValues="{}"),
        addon_arn="arn:aws:eks:us-east-1:111122223333:addon/idp-development/eks-pod-identity-agent/original",
        addon_version="v1.3.10-eksbuild.3",
        daemonset_uid="original-agent",
        original_daemonset_spec={
            "selector": {"matchLabels": {"app": "eks-pod-identity-agent"}},
            "template": {"spec": {"containers": [{"name": "agent", "args": ["--log-level", "info"]}]}},
        },
    )
    scope = dict(
        binding=binding,
        controller_sha256="c" * 64,
        recovery_plan_sha256=checksum(plan),
        source_commit="1" * 40,
        preparation_scope_sha256="p" * 64,
        native=dict(
            helper=dict(canonical_child_directory=str(directories["creation"]), new_pod_manifest=pod),
            cache=dict(scope_sha256=checksum(cache_scope)),
            workflow_id=321,
            fixture_manifest_digest="sha256:" + "d" * 64,
        ),
    )
    scope_hash = checksum(scope)
    preparation = dict(
        binding=binding,
        directory=str(directories["coordinator"]),
        scope_sha256=scope["preparation_scope_sha256"],
        created_at="2026-11-21T18:00:00+00:00",
        parent=str(cloud / "previous-operator"),
        parent_hashes={"preparation.json": "b" * 64},
    )
    values = dict(
        review=dict(
            scope=scope,
            scope_sha256=scope_hash,
            controller_sha256=scope["controller_sha256"],
            execution_authorized=False,
        ),
        approval=dict(
            scope_sha256=scope_hash,
            controller_sha256=scope["controller_sha256"],
            published_scope_commit="2" * 40,
            explicit_owner_approval=True,
        ),
        entry=dict(
            state="stopped_requires_review",
            publication="2" * 40,
            automatic_retry=False,
            scope_sha256=scope_hash,
        ),
        launch=dict(scope_sha256=scope_hash),
        execution=dict(
            state="stopped_requires_review",
            scope_sha256=scope_hash,
            controller_sha256=scope["controller_sha256"],
            stage="verify_writers",
            stages=dict(
                replace_helper="returned",
                prepare_delivery="returned",
                apply_cache="returned",
                verify_writers="entered",
            ),
            cache_restoration="owned_hook_returned",
            proofs_admitted=0,
            application_resource_deletions=0,
            shared_teardown=False,
        ),
        assembled=dict(scope=scope, scope_sha256=scope_hash, recovery_plan=plan),
        creation=dict(
            binding=binding,
            scope_sha256="e" * 64,
            slots=dict(
                pod=dict(acknowledged=dict(uid="original-pod")),
                secret=dict(dispatched=True, send_claimed=True, acknowledged=None, body_sha256="b" * 64),
            ),
        ),
        pod=pod,
        selection=dict(binding=binding, selected=selected, image="verified-image"),
        coordinator_claim=dict(
            directory_identity=[
                directories["coordinator"].stat().st_dev,
                directories["coordinator"].stat().st_ino,
            ],
            receipt=preparation,
        ),
        coordinator_receipt=preparation,
        coordinator_lock=b"",
        delivery_lock=b"",
        delivery=dict(
            binding=binding,
            scope=dict(source=scope["source_commit"]),
            nonce="old-delivery-nonce",
            steps=dict(
                secret=dict(state="checked"),
                dispatch=dict(state="checked", response=dict(workflow_run_id=123)),
            ),
        ),
        cache_review=dict(scope=cache_scope, scope_sha256=checksum(cache_scope)),
        cache_execution=dict(
            scope_sha256=checksum(cache_scope),
            stages=dict(
                apply=dict(result="verified", generation=26), restore=dict(result="verified", generation=27)
            ),
        ),
        startup_profile=dict(secret_body_sha256="b" * 64),
        diagnostics=dict(outcome="stopped"),
        observed_outcome=dict(
            approved_entry_publication="2" * 40,
            scope_sha256=scope_hash,
            verification_complete=False,
            holding_job=dict(
                conclusion="failure", run_id=123, job_id=456, attempt=1, source=scope["source_commit"]
            ),
        ),
    )
    rev, exe, coord, delivery = (directories[k] for k in ("review", "execution", "coordinator", "delivery"))
    paths = dict(
        review=rev / "window-review.json",
        approval=rev / "window-approval.json",
        entry=rev / "bounded-entry.json",
        launch=rev / "launch-entry.json",
        execution=exe / "window-execution.json",
        assembled=ledger / "assembled.json",
        creation=directories["creation"] / "creation.json",
        pod=exe / "helper/successor-pod.json",
        selection=exe / "helper/successor-selection.json",
        coordinator_claim=coord.with_name(coord.name + ".claim.json"),
        coordinator_receipt=coord / "preparation.json",
        coordinator_lock=coord / "operator.lock",
        delivery=delivery / "delivery.json",
        delivery_lock=delivery / "delivery.lock",
        cache_review=ledger / "cache-review.json",
        cache_execution=ledger / "cache-execution.json",
        startup_profile=exe / "startup-profile-review.json",
        diagnostics=exe / "startup-diagnostics.json",
        observed_outcome=ledger / "outcome.json",
    )
    manifest = ledger / "manifest.json"

    def freeze():
        value = dict(
            schema=1,
            purpose="stopped-writer-preparation-custody",
            runtime=str(runtime),
            ledger=str(ledger),
            files={k: dict(path=str(p), pin=file_pin(p.stat(), p.read_bytes())) for k, p in paths.items()},
            directories={
                k: dict(
                    path=str(p),
                    identity=[p.stat().st_dev, p.stat().st_ino],
                    names=sorted(v.name for v in p.iterdir()),
                )
                for k, p in directories.items()
            },
        )
        manifest.write_text(json.dumps(value))
        manifest.chmod(0o600)
        return StoppedPreparationReview(manifest, hashlib.sha256(manifest.read_bytes()).hexdigest())

    def write(name, value):
        paths[name].write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        paths[name].chmod(0o600)

    for name, value in values.items():
        write(name, value)
    return dict(
        freeze=freeze,
        write=write,
        values=values,
        paths=paths,
        manifest=manifest,
        directories=directories,
        namespace=namespace,
        service_account=service_account,
    )


def test_review_retains_files_and_returns_no_sender_reservation_or_live_authority(stopped):
    s = stopped
    before = {k: p.read_bytes() for k, p in s["paths"].items()}
    with s["freeze"]() as review:
        plan = review.plan()
        assert plan["reuse_retained_helper"] and plan["original_configuration_claim_consumed"]
        assert not plan["sender_restored"] and not plan["execution_ready"] and not plan["resend_authorized"]
        assert (
            not plan["live_retry_authorized"]
            and not plan["helper_replacement_authorized"]
            and not plan["teardown"]
        )
        assert not any(Path(p).exists() for p in plan["paths"].values())
        assert not hasattr(review, "execute") and not hasattr(review, "reserve")
        assert plan == review.plan()
    assert all(p.read_bytes() == before[k] for k, p in s["paths"].items())
    with pytest.raises(Rejected, match="closed_or_changed"):
        review.plan()


@pytest.mark.parametrize(
    "fault",
    [
        "acknowledged",
        "unclaimed",
        "wrong_pod",
        "started",
        "restart",
        "wrong_image",
        "new_job",
        "unrestored",
        "partial_restore",
        "wrong_binding",
        "progress",
        "new_files",
        "receipt",
        "copied_claim",
    ],
)
def test_even_rehashed_incompatible_history_cannot_prepare_recovery(stopped, fault):
    s = stopped
    v = deepcopy(s["values"])
    if fault == "acknowledged":
        v["creation"]["slots"]["secret"]["acknowledged"] = {"uid": "late"}
    elif fault == "unclaimed":
        v["creation"]["slots"]["secret"]["send_claimed"] = False
    elif fault == "wrong_pod":
        v["pod"]["metadata"]["uid"] = "replacement"
    elif fault == "started":
        v["pod"]["status"]["phase"] = "Running"
    elif fault == "restart":
        v["pod"]["status"]["containerStatuses"] = [dict(name="holder", restartCount=1)]
    elif fault == "wrong_image":
        v["selection"]["image"] = "foreign"
    elif fault == "new_job":
        v["delivery"]["steps"]["dispatch"]["response"]["workflow_run_id"] = 124
    elif fault == "unrestored":
        v["cache_execution"]["stages"]["restore"]["result"] = "unknown"
    elif fault == "partial_restore":
        v["execution"]["cache_restoration"] = "requires_review"
    elif fault == "wrong_binding":
        v["creation"]["binding"] = {"action_id": "foreign"}
    elif fault == "progress":
        v["execution"]["state"] = "completed"
    elif fault == "new_files":
        (s["directories"]["coordinator"] / "acquisitions.json").write_text("{}")
    elif fault == "receipt":
        v["coordinator_receipt"]["scope_sha256"] = "foreign"
    else:
        v["coordinator_claim"]["directory_identity"] = [0, 0]
    for name, value in v.items():
        s["write"](name, value)
    with pytest.raises((Rejected, KeyError)):
        with s["freeze"]():
            pass


@pytest.mark.parametrize("fault", ["bytes", "replace", "symlink", "permissions", "directory"])
def test_changed_original_input_while_review_is_held_is_rejected(stopped, fault):
    s = stopped
    with pytest.raises((Rejected, OSError)):
        with s["freeze"]() as review:
            path = s["paths"]["creation"]
            if fault == "bytes":
                path.write_bytes(path.read_bytes() + b" ")
            elif fault == "replace":
                copy = path.with_suffix(".next")
                copy.write_bytes(path.read_bytes())
                copy.chmod(0o600)
                copy.replace(path)
            elif fault == "symlink":
                copy = path.with_suffix(".original")
                path.rename(copy)
                path.symlink_to(copy)
            elif fault == "permissions":
                path.chmod(0o644)
            else:
                (s["directories"]["delivery"] / "unexpected.json").write_text("{}")
            review.current()


def test_new_review_metadata_cannot_change_parent_derived_recovery_location(stopped):
    s = stopped
    with s["freeze"]() as review:
        first = review.plan()
    original = json.loads(s["manifest"].read_bytes())
    original["documentation_revision"] = "another review"
    s["manifest"].write_text(json.dumps(original))
    with StoppedPreparationReview(
        s["manifest"], hashlib.sha256(s["manifest"].read_bytes()).hexdigest()
    ) as review:
        assert review.plan()["paths"] == first["paths"]
    Path(first["paths"]["coordinator"]).mkdir(parents=True, mode=0o700)
    with s["freeze"]() as review:
        with pytest.raises(Rejected, match="already_started"):
            review.plan()


def test_existing_exclusive_operator_lock_blocks_offline_review(stopped):
    import fcntl

    s = stopped
    with s["paths"]["coordinator_lock"].open("rb") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            with s["freeze"]():
                pass


def test_claim_receipt_can_have_earlier_creation_time_without_changing_custody(stopped):
    s = stopped
    value = deepcopy(s["values"]["coordinator_claim"])
    value["receipt"]["created_at"] = "2026-11-21T17:59:00+00:00"
    s["write"]("coordinator_claim", value)
    with s["freeze"]() as review:
        assert review.plan()["original_configuration_claim_consumed"]
