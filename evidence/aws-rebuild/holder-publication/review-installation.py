"""Review the published holder against its original action; persist no API object.

Run with the verified execution checkout's src/scripts on PYTHONPATH. All raw
objects and private image references belong in the private output directory.
"""

import argparse
import hashlib
import json
import os
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import aws_delete_prepare
import httpx
import psycopg
import publish_holder_image as publisher
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT, write_private
from platform_core.config import Settings
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.holder_admission import holder_access_reviews, holder_admission_revision
from platform_core.holder_registry import MEDIA, manifest_identity, repository_identity
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_installation import RetainedHolderInstallation, inspect_installation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_operator import RetainedWriterSelection, _private_json
from platform_core.writer_pod import RunnerHolderPod


class ReviewRoutes:
    """Only fixed GETs, authorization queries and exact server dry-runs."""

    def __init__(self, installation, plan):
        self.paths = installation.paths()
        self.pods = f"/api/v1/namespaces/{plan.namespace}/pods"
        self.secrets = f"/api/v1/namespaces/{plan.namespace}/secrets"
        self.gets = set(self.paths.values()) | {
            self.pods + "/" + plan.name,
            self.secrets + "/" + plan.secret_name,
        }
        self.reviews = holder_access_reviews(plan, installation.policy_name, installation.policy_name)
        self.manifest = plan.manifest()
        self.policy = None

    def allowed(self, method, path, body):
        if method == "GET":
            return path in self.gets and body is None
        if method == "POST" and path == "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews":
            return body in self.reviews
        if method == "PUT" and path == self.paths["policy"] + "?dryRun=All":
            return self.policy is not None and body == self.policy
        return method == "POST" and path == self.pods + "?dryRun=All" and body == self.manifest


def exact_policy_denial(status, value, policy_name, pod_name):
    marker = f"ValidatingAdmissionPolicy '{policy_name}' with binding '{policy_name}' denied request:"
    details = value.get("details", {})
    return (
        (status, value.get("reason")) in {(403, "Forbidden"), (422, "Invalid")}
        and value.get("kind") == "Status"
        and value.get("apiVersion") == "v1"
        and value.get("status") == "Failure"
        and value.get("code") == status
        and details.get("name") == pod_name
        and details.get("kind") == "pods"
        and marker in value.get("message", "")
        and any(marker in cause.get("message", "") for cause in details.get("causes", []))
    )


def review(ledger, out):
    assert ledger.is_absolute() and ledger.resolve() == ledger
    assert out.is_absolute() and out.resolve() == out and not out.exists()
    os.umask(0o077)
    out.mkdir(mode=0o700)
    publication, publication_sha = _private_json(ledger / "holder-publication-proposal/proposal.json")
    receipt, receipt_sha = _private_json(ledger / "holder-publication-audit/result.json")
    assert receipt["success"] and receipt["approval_consumed"]
    directory = Path(publication["canonical_directory"])
    result, result_sha = _private_json(directory / "result.json")
    attempt, attempt_sha = _private_json(directory / "attempt.json")
    assert result["manifest_digest"] == receipt["manifest_digest"]
    selection = RetainedWriterSelection(ROOT, preparation="initial")
    assert selection.scope == publication["selection_scope_sha256"]
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])
    assert settings.host == "127.0.0.1"

    def snapshot():
        with psycopg.connect(settings.conninfo("owner")) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return aws_delete_prepare.catalog_rows(connection)

    before = snapshot()
    write_private(out / "catalog-before.json", before)
    assert before == json.loads((ledger / "holder-publication-audit/catalog-after.json").read_text())
    aws = Path(shutil.which("aws")).resolve()
    aws_sha = hashlib.sha256(aws.read_bytes()).hexdigest()
    kube = ROOT / ".local/cloud/kubeconfig"
    kube_sha = hashlib.sha256(kube.read_bytes()).hexdigest()
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, timeout=5) as pool:
        catalog = selection.catalog(pool, settings)
        observed = catalog.inspect()
        assert observed["current_action_observed"] and observed["reserved_actions"] == 1
        assert catalog.binding == publication["target"]["binding"]
        plan = RunnerHolderPod(catalog, result["image"])
        creation_directory = ROOT / ".local/cloud/holder-creations" / checksum(plan.binding)
        assert not creation_directory.exists()
        identity = RetainedAwsIdentity(selection)
        installation = RetainedHolderInstallation(selection)
        reads = OriginalAwsReads(identity, services=("sts", "eks"))
        registry = publisher.ecr_client(identity)
        try:
            target = publication["target"]
            repositories = registry.describe_repositories(
                registryId=target["account"], repositoryNames=[target["repository"]]
            )["repositories"]
            assert len(repositories) == 1
            assert (
                repository_identity(target, repositories[0]) == attempt["steps"]["repository"]["acknowledged"]
            )
            image = registry.batch_get_image(
                registryId=target["account"],
                repositoryName=target["repository"],
                imageIds=[{"imageTag": target["tag"]}],
                acceptedMediaTypes=list(MEDIA),
            )
            assert manifest_identity(target, image) == attempt["steps"]["push"]["acknowledged"]
            with OriginalKubernetesClient(
                reads, aws, aws_sha, kube_sha, catalog=catalog, installation=installation
            ) as original:
                baseline = inspect_installation(original)
                assert baseline["all_recorded_objects_match"]
                assert baseline["observed_configuration_checks_passed"]
                assert baseline["all_reviewed_access_allowed"]
                routes = ReviewRoutes(installation, plan)
                calls = []
                with httpx.Client(
                    base_url=original.selected_base_url,
                    transport=httpx.HTTPTransport(verify=original.tls, retries=0, trust_env=False),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(8, connect=3),
                ) as client:

                    def request(method, path, body=None):
                        assert routes.allowed(method, path, body), "unreviewed_route"
                        catalog.guard(plan.binding)
                        identity.current()
                        response = client.request(
                            method,
                            path,
                            json=body,
                            headers={"Authorization": "Bearer " + original._token()},
                        )
                        assert len(response.content) <= 4 * 1024 * 1024
                        value = response.json()
                        calls.append({"method": method, "path": path, "status": response.status_code})
                        write_private(out / f"response-{len(calls):02d}.json", value)
                        catalog.guard(plan.binding)
                        identity.current()
                        return response.status_code, value

                    def get(path):
                        status, value = request("GET", path)
                        assert status == 200
                        return value

                    def absent(path):
                        status, value = request("GET", path)
                        assert status == 404 and value.get("kind") == "Status"
                        assert value.get("code") == 404 and value.get("reason") == "NotFound"

                    objects = {key: get(path) for key, path in routes.paths.items()}
                    pins = {
                        key: object_pin(value, *installation.definitions()[key])
                        for key, value in objects.items()
                    }
                    assert all(pins[key] == pin for key, pin in installation.pins.items())
                    absent(routes.pods + "/" + plan.name)
                    absent(routes.secrets + "/" + plan.secret_name)
                    creator = identity.context["principal_arn"]
                    revision = holder_admission_revision(
                        plan,
                        objects["policy"],
                        objects["binding"],
                        creator=creator,
                        reviewed_pins={key: pins[key] for key in ("policy", "binding")},
                    )
                    permissions = []
                    for body in routes.reviews:
                        status, value = request(
                            "POST", "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews", body
                        )
                        assert status == 201 and value.get("kind") == "SelfSubjectAccessReview"
                        assert value.get("status", {}).get("allowed") is True
                        permissions.append(body["spec"]["resourceAttributes"])
                    routes.policy = revision["policy"]
                    status, validated = request("PUT", routes.paths["policy"] + "?dryRun=All", routes.policy)
                    assert status == 200 and validated["spec"] == routes.policy["spec"]
                    status, denied = request("POST", routes.pods + "?dryRun=All", routes.manifest)
                    assert exact_policy_denial(status, denied, installation.policy_name, plan.name)
                    after_objects = {key: get(path) for key, path in routes.paths.items()}
                    assert {
                        key: object_pin(value, *installation.definitions()[key])
                        for key, value in after_objects.items()
                    } == pins
                    assert (
                        after_objects["policy"]["metadata"]["generation"]
                        == objects["policy"]["metadata"]["generation"]
                    )
                    absent(routes.pods + "/" + plan.name)
                    absent(routes.secrets + "/" + plan.secret_name)
                    assert not creation_directory.exists()
                    proposal = {
                        "schema": 1,
                        "observed_at": datetime.now(UTC).isoformat(),
                        "binding": plan.binding,
                        "image": plan.image,
                        "selection_scope_sha256": selection.scope,
                        "publication_proposal_sha256": publication_sha,
                        "publication_result_sha256": result_sha,
                        "publication_attempt_sha256": attempt_sha,
                        "publication_readback_sha256": receipt_sha,
                        "original_installation": baseline,
                        "current_objects": objects,
                        "reviewed_current_pins": pins,
                        "historical_service_account_pin_recorded": "service_account" in installation.pins,
                        "current_service_account_pin_observed_now": pins["service_account"],
                        "creator": creator,
                        "revision": revision,
                        "holder_manifest": routes.manifest,
                        "policy_spec_sha256": checksum(revision["policy"]["spec"]),
                        "pod_manifest_sha256": checksum(routes.manifest),
                        "aws_executable_sha256": aws_sha,
                        "kubeconfig_sha256": kube_sha,
                        "creation_directory": str(creation_directory),
                        "access_reviews": permissions,
                        "policy_server_schema_dry_run_passed": True,
                        "original_policy_denies_holder_dry_run": True,
                        "new_generation_typechecking_or_positive_admission_proven": False,
                        "installation_approved": False,
                        "stored_changes": 0,
                    }
                    write_private(out / "proposal.json", proposal)
                    write_private(out / "calls.json", calls)
        finally:
            registry.close()
            reads.close()
    after = snapshot()
    write_private(out / "catalog-after.json", after)
    assert before == after
    for path, digest in [
        (ledger / "holder-publication-proposal/proposal.json", publication_sha),
        (directory / "result.json", result_sha),
        (directory / "attempt.json", attempt_sha),
        (ledger / "holder-publication-audit/result.json", receipt_sha),
    ]:
        assert _private_json(path)[1] == digest
    report = {
        "observed_at": datetime.now(UTC).isoformat(),
        "classification": "Actual original installation review and non-persistent server probes; no holder installed",
        "published_manifest_verified_again": True,
        "same_original_reserved_action": True,
        "reserved_actions": 1,
        "proofs_admitted": 0,
        "all_historical_recorded_pins_match": True,
        "historical_service_account_pin_recorded": "service_account" in installation.pins,
        "fresh_service_account_pin_observed_twice": True,
        "fresh_pin_is_historical_proof": False,
        "namespace_policy_binding_and_service_account_unchanged": True,
        "pod_and_required_secret_absent_before_and_after": True,
        "creation_journal_not_initialized": True,
        "operator_access_reviews_allowed": len(permissions),
        "policy_server_schema_dry_run_passed": True,
        "original_policy_denies_exact_holder_dry_run": True,
        "new_generation_typechecking_or_positive_admission_proven": False,
        "policy_spec_sha256": proposal["policy_spec_sha256"],
        "pod_manifest_sha256": proposal["pod_manifest_sha256"],
        "catalog_tables_unchanged": len(before),
        "adapter_requests": len(calls),
        "stored_api_changes": 0,
        "holder_installations": 0,
        "secrets_created": 0,
        "iam_or_rbac_changes": 0,
        "resource_deletions": 0,
        "installation_approved": False,
        "shared_teardown": False,
        "success": True,
    }
    write_private(out / "result.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(review(args.ledger, args.output)))
