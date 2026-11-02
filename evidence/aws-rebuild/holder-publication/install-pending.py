"""Execute the approved policy/Pod window once, without creating its Secret."""

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import time
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import aws_delete_prepare
import httpx
import psycopg
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT, write_private
from platform_core.config import Settings
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.holder_admission import admitted_holder_spec
from platform_core.holder_creation import HolderCreationJournal
from platform_core.publication_fence import durable_save
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_operator import RetainedWriterSelection, _private_json
from platform_core.writer_pod import (
    TOPOLOGY_LABEL_KEYS,
    RunnerHolderPod,
    admitted_holder_labels,
    identity_projection_seconds,
    validate_pending_holder,
)

SCOPE_SHA = "8ba6cd8669063754397df5fcd96d614bf5d9bb9954dd684ddfcc86658af92823"
SCOPE_COMMIT = "e4b29db5038d1787330c30137c82c7e9c375796c"
REVIEW_SHA = "72187141df77fb00c570c1372506c44e8973b8f35a9d0696ad8d58a4173be60a"
SOURCE = "7b1f71011b5dd87acc318686576e6b7fb7cd3748"


def match_scope(scope, fresh):
    for key in (
        "binding",
        "image",
        "selection_scope_sha256",
        "reviewed_current_pins",
        "current_service_account_pin_observed_now",
        "policy_spec_sha256",
        "pod_manifest_sha256",
        "holder_manifest",
        "creation_directory",
        "aws_executable_sha256",
        "kubeconfig_sha256",
    ):
        assert scope[key] == fresh[key], "approved_installation_scope_changed: " + key
    assert scope["revision"]["policy"]["spec"] == fresh["revision"]["policy"]["spec"]
    assert scope["historical_service_account_pin_recorded"] is False
    assert fresh["historical_service_account_pin_recorded"] is False
    assert fresh["stored_changes"] == 0 and fresh["installation_approved"] is False


def admitted_definition(manifest, pod, topology=None):
    assert pod["apiVersion"] == "v1" and pod["kind"] == "Pod"
    meta = pod["metadata"]
    assert meta["name"] == manifest["metadata"]["name"]
    assert meta["namespace"] == manifest["metadata"]["namespace"]
    assert meta["labels"] == admitted_holder_labels(manifest, topology=topology)
    assert meta["annotations"] == manifest["metadata"]["annotations"]
    assert not meta.get("ownerReferences") and not meta.get("finalizers")
    expected = admitted_holder_spec(manifest, identity_token_seconds=identity_projection_seconds(pod["spec"]))
    if "tty" not in pod["spec"]["containers"][0]:
        expected["containers"][0].pop("tty")
    if topology is not None:
        expected["nodeName"] = pod["spec"]["nodeName"]
    assert pod["spec"] == expected, "unreviewed_admitted_definition"


def claim_window(directory, scope_sha):
    directory.mkdir(mode=0o700, exist_ok=False)
    state = {
        "started_at": datetime.now(UTC).isoformat(),
        "scope_sha256": scope_sha,
        "stage": "approved_window_claimed",
        "policy_updates_dispatched": 0,
        "pod_creations_requested": 0,
        "secrets_created": 0,
        "proofs_admitted": 0,
        "resource_deletions": 0,
        "shared_teardown": False,
    }
    durable_save(directory / "state.json", state)
    return state


def dispatch_once(state, directory, key, effect):
    assert key in {"policy_updates_dispatched", "pod_creations_requested"}
    assert state[key] == 0, "installation_send_slot_consumed"
    state[key] = 1
    state["stage"] = key
    durable_save(directory / "state.json", state)
    return effect()


def run(ledger, output, apply=False):
    os.umask(0o077)
    assert output.is_absolute() and output.resolve() == output and not output.exists()
    scope_path = ledger / "holder-installation-scope/proposal.json"
    scope, scope_sha = _private_json(scope_path)
    assert scope_sha == SCOPE_SHA and scope["approved"] is scope["executed"] is False
    assert scope["policy_updates_allowed"] == scope["pod_creations_allowed"] == 1
    assert (
        all(
            scope[k] == 0
            for k in (
                "secret_creations_allowed",
                "iam_or_rbac_changes_allowed",
                "writer_policy_changes_allowed",
                "proof_admissions_allowed",
                "resource_deletions_allowed",
            )
        )
        and scope["shared_teardown_allowed"] is False
    )
    ci, _ = _private_json(ledger / "holder-publisher-source/verification.json")
    inputs, _ = _private_json(ledger / "holder-publisher-source/input-hashes.json")
    assert ci["success"] and ci["source_commit"] == SOURCE
    assert ci["run_id"] == 41458350081 and len(inputs) == ci["source_input_count"] == 415
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() == SOURCE
    assert all(
        hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest for name, digest in inputs.items()
    )
    review_path = Path(__file__).with_name("review-installation.py")
    assert hashlib.sha256(review_path.read_bytes()).hexdigest() == REVIEW_SHA
    spec = importlib.util.spec_from_file_location("installation_review", review_path)
    review = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(review)
    output.mkdir(mode=0o700)
    reviewed = output / "fresh-review"
    review.review(ledger, reviewed)
    fresh, fresh_sha = _private_json(reviewed / "proposal.json")
    match_scope(scope, fresh)
    assert _private_json(scope_path)[1] == scope_sha
    if not apply:
        report = {
            "checked": True,
            "scope_sha256": scope_sha,
            "stored_api_changes": 0,
            "catalog_tables_unchanged": 25,
            "holders_installed": 0,
        }
        write_private(output / "result.json", report)
        return report
    approval, approval_sha = _private_json(ledger / "holder-installation-approval/owner-approval.json")
    assert approval["human_answer"] == "Approve this policy and unstarted Pod window"
    assert approval["scope_commit"] == SCOPE_COMMIT and approval["scope_sha256"] == SCOPE_SHA
    window = output / "approved-window"
    state = claim_window(window, scope_sha)
    state["fresh_proposal_sha256"] = fresh_sha
    state["approval_sha256"] = approval_sha

    def save():
        durable_save(window / "state.json", state)

    selection = RetainedWriterSelection(ROOT, preparation="initial")
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])

    def snapshot():
        with psycopg.connect(settings.conninfo("owner")) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return aws_delete_prepare.catalog_rows(connection)

    before = snapshot()
    assert before == json.loads((reviewed / "catalog-after.json").read_text())
    try:
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
            catalog = selection.catalog(pool, settings)
            assert catalog.inspect()["current_action_observed"] and catalog.binding == scope["binding"]
            plan = RunnerHolderPod(catalog, scope["image"])
            installation = RetainedHolderInstallation(selection)
            identity = RetainedAwsIdentity(selection)
            reads = OriginalAwsReads(identity, services=("sts", "eks"))
            try:
                aws = Path(shutil.which("aws")).resolve()
                with OriginalKubernetesClient(
                    reads,
                    aws,
                    scope["aws_executable_sha256"],
                    scope["kubeconfig_sha256"],
                    catalog=catalog,
                    installation=installation,
                ) as original:
                    paths = installation.paths()
                    pods = f"/api/v1/namespaces/{plan.namespace}/pods"
                    pod_path = pods + "/" + plan.name
                    secret_path = f"/api/v1/namespaces/{plan.namespace}/secrets/{plan.secret_name}"
                    gets = set(paths.values()) | {pod_path, secret_path}
                    policy_body = fresh["revision"]["policy"]
                    changed = deepcopy(plan.manifest())
                    changed["spec"]["containers"][0]["args"].append("--not-approved")
                    calls = []
                    with httpx.Client(
                        base_url=original.selected_base_url,
                        transport=httpx.HTTPTransport(verify=original.tls, retries=0, trust_env=False),
                        trust_env=False,
                        follow_redirects=False,
                        timeout=httpx.Timeout(8, connect=3),
                    ) as client:

                        def guard():
                            assert _private_json(scope_path)[1] == scope_sha
                            assert _private_json(reviewed / "proposal.json")[1] == fresh_sha
                            assert (
                                _private_json(ledger / "holder-installation-approval/owner-approval.json")[1]
                                == approval_sha
                            )
                            identity.current()
                            catalog.guard(plan.binding)

                        def request(method, path, body=None):
                            assert (
                                method == "GET"
                                and path in gets
                                and body is None
                                or method == "PUT"
                                and path == paths["policy"]
                                and body == policy_body
                                and state["policy_updates_dispatched"] == 1
                                and "policy_uid" not in state
                                or method == "POST"
                                and path == pods + "?dryRun=All"
                                and body in (plan.manifest(), changed)
                            ), "unapproved_installer_route"
                            guard()
                            response = client.request(
                                method,
                                path,
                                json=body,
                                headers={"Authorization": "Bearer " + original._token()},
                            )
                            value = response.json()
                            calls.append({"method": method, "path": path, "status": response.status_code})
                            write_private(window / f"response-{len(calls):03d}.json", value)
                            write_private(window / "calls.json", calls)
                            guard()
                            return response.status_code, value

                        def get(path):
                            status, value = request("GET", path)
                            assert status == 200
                            return value

                        def absent(path):
                            status, value = request("GET", path)
                            assert (
                                status == 404
                                and value.get("code") == 404
                                and value.get("reason") == "NotFound"
                            )

                        def unchanged(key):
                            value = get(paths[key])
                            assert (
                                object_pin(value, *installation.definitions()[key])
                                == scope["reviewed_current_pins"][key]
                            )
                            return value

                        for key in paths:
                            unchanged(key)
                        absent(pod_path)
                        absent(secret_path)
                        status, returned = dispatch_once(
                            state,
                            window,
                            "policy_updates_dispatched",
                            lambda: request("PUT", paths["policy"], policy_body),
                        )
                        assert status == 200 and returned["spec"] == policy_body["spec"]
                        assert (
                            returned["metadata"]["uid"]
                            == fresh["current_objects"]["policy"]["metadata"]["uid"]
                        )
                        assert (
                            returned["metadata"]["generation"]
                            == fresh["current_objects"]["policy"]["metadata"]["generation"] + 1
                        )
                        state.update(
                            stage="policy_update_acknowledged",
                            policy_uid=returned["metadata"]["uid"],
                            policy_generation=returned["metadata"]["generation"],
                        )
                        save()
                        deadline = time.monotonic() + 45
                        while True:
                            current = get(paths["policy"])
                            assert (
                                current["metadata"]["uid"] == state["policy_uid"]
                                and current["spec"] == policy_body["spec"]
                            )
                            assert current["metadata"]["generation"] == state["policy_generation"]
                            status = current.get("status", {})
                            if (
                                status.get("observedGeneration") == state["policy_generation"]
                                and status.get("typeChecking") is not None
                            ):
                                assert not status["typeChecking"].get("expressionWarnings")
                                break
                            assert time.monotonic() < deadline, "typecheck_deadline"
                            time.sleep(0.5)
                        deadline = time.monotonic() + 30
                        while True:
                            status, admitted = request("POST", pods + "?dryRun=All", plan.manifest())
                            if status == 201:
                                break
                            assert review.exact_policy_denial(
                                status, admitted, installation.policy_name, plan.name
                            )
                            assert time.monotonic() < deadline, "positive_admission_deadline"
                            time.sleep(0.5)
                        admitted_definition(plan.manifest(), admitted)
                        status, denied = request("POST", pods + "?dryRun=All", changed)
                        assert review.exact_policy_denial(status, denied, installation.policy_name, plan.name)
                        state.update(
                            stage="positive_negative_admission_verified", typechecking_current_and_clear=True
                        )
                        save()
                        ns, sa = unchanged("namespace"), unchanged("service_account")
                        unchanged("binding")
                        absent(pod_path)
                        absent(secret_path)
                        guard()
                        directory = Path(scope["creation_directory"])
                        assert directory == ROOT / ".local/cloud/holder-creations" / checksum(plan.binding)
                        assert directory.resolve() == directory and not directory.exists()
                        directory.mkdir(parents=True, mode=0o700, exist_ok=False)
                        with HolderCreationJournal(selection, plan, create=True) as journal:
                            body = journal.prepare_pod()
                            with OriginalKubernetesClient(
                                reads,
                                aws,
                                scope["aws_executable_sha256"],
                                scope["kubeconfig_sha256"],
                                catalog=catalog,
                                installation=installation,
                                creation=journal,
                            ) as creator:
                                response = dispatch_once(
                                    state,
                                    window,
                                    "pod_creations_requested",
                                    lambda: creator.create_holder("pod", body),
                                )
                                assert response.status_code == 201
                                created = response.json()
                                state.update(
                                    stage="pod_create_acknowledged", pod_uid=created["metadata"]["uid"]
                                )
                                save()
                                deadline = time.monotonic() + 45
                                while True:
                                    pod = get(pod_path)
                                    assert pod["metadata"]["uid"] == state["pod_uid"]
                                    if (
                                        pod.get("spec", {}).get("nodeName")
                                        and pod.get("status", {}).get("phase") == "Pending"
                                        and any(
                                            c.get("type") == "PodScheduled" and c.get("status") == "True"
                                            for c in pod.get("status", {}).get("conditions", [])
                                        )
                                    ):
                                        break
                                    assert time.monotonic() < deadline, "scheduling_deadline"
                                    time.sleep(0.5)
                                validate_pending_holder(pod)
                                node_path = "/api/v1/nodes/" + pod["spec"]["nodeName"]
                                gets.add(node_path)
                                node = get(node_path)
                                assert node["metadata"]["name"] == pod["spec"]["nodeName"]
                                assert (
                                    node["metadata"]["labels"]["eks.amazonaws.com/nodegroup"]
                                    == "idp-development-main"
                                )
                                assert any(
                                    c.get("type") == "Ready" and c.get("status") == "True"
                                    for c in node["status"]["conditions"]
                                )
                                topology = {k: node["metadata"]["labels"][k] for k in TOPOLOGY_LABEL_KEYS}
                                admitted_definition(plan.manifest(), pod, topology)
                                assert (
                                    unchanged("namespace")
                                    and unchanged("service_account")
                                    and unchanged("binding")
                                )
                                absent(secret_path)
                                cluster = reads._call("eks", "describe_cluster", name="idp-development")[
                                    "cluster"
                                ]
                                selected = plan.select(
                                    ns,
                                    sa,
                                    pod,
                                    cluster["identity"]["oidc"]["issuer"],
                                    reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
                                )
                                record = journal._read()
                                assert (
                                    record["slots"]["secret"] is None
                                    and record["slots"]["pod"]["acknowledged"]["uid"] == state["pod_uid"]
                                )
                                write_private(
                                    window / "selection.json",
                                    {"selected": selected, "binding": plan.binding, "image": plan.image},
                                )
                                state.update(
                                    stage="scheduled_pending_awaiting_independent_readback",
                                    selection_sha256=checksum(selected),
                                    holder_process_started=False,
                                    required_secret_absent=True,
                                    secret_slot_unprepared=True,
                                    finished_at=datetime.now(UTC).isoformat(),
                                )
                                save()
            finally:
                reads.close()
        after = snapshot()
        write_private(window / "catalog-after.json", after)
        assert before == after
        state["catalog_tables_unchanged"] = len(before)
        save()
        return {k: v for k, v in state.items() if k not in {"policy_uid", "pod_uid"}}
    except BaseException as error:
        state.update(
            stage="stopped_for_review_no_replay",
            exception_type=type(error).__name__,
            stopped_at=datetime.now(UTC).isoformat(),
        )
        save()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--apply-approved-window", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.ledger, args.output, args.apply_approved_window)))
