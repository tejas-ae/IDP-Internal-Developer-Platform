"""Prepare a fresh matching plan, then publish once only after owner approval."""

import argparse
import json
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import aws_delete_prepare
import psycopg
import publish_holder_image as publisher
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT
from platform_core.config import Settings
from platform_core.deletion_inventory import checksum, require
from platform_core.holder_registry import publication_target
from platform_core.publication_fence import durable_save
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_operator import RetainedWriterSelection, _private_json


def match_plan(proposal, plan):
    require(
        plan["target"] == proposal["target"]
        and plan["publisher_source"] == proposal["publisher_source"]
        and plan["image_report_sha256"] == proposal["image_report_sha256"]
        and plan["preparation"] == proposal["preparation"]
        and plan["selection_scope_sha256"] == proposal["selection_scope_sha256"],
        "holder_window_fresh_plan_changed",
    )


def preflight(path, expected_sha256, ci_path):
    proposal, digest = _private_json(path)
    require(
        digest == expected_sha256 and proposal["schema"] == 1 and proposal["preparation"] == "initial",
        "holder_window_original_proposal",
    )
    proof, _ = _private_json(ci_path)
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(
        proof["success"]
        and proof["run_id"] == 41458350081
        and proof["source_input_count"] == 415
        and proof["python_counts"]["tests"] == 4031
        and proof["terraform_mock_passed"] == 49
        and proof["application_container_checks"] == 6
        and proof["holder_container_checks"] == 22
        and proof["source_commit"] == proposal["publisher_source"] == source
        and proof["python_counts"]["failures"]
        == proof["python_counts"]["errors"]
        == proof["python_counts"]["skipped"]
        == 0,
        "holder_window_verified_source",
    )
    # Verify the complete archived runtime tree, not only the edited publisher.
    inputs, _ = _private_json(ci_path.parent / "input-hashes.json")
    require(len(inputs) == proof["source_input_count"], "holder_window_source_inventory")
    import hashlib

    require(
        all(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
            for name, digest in inputs.items()
        ),
        "holder_window_source_bytes_changed",
    )
    selection = RetainedWriterSelection(ROOT, preparation="initial")
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])
    require(selection.scope == proposal["selection_scope_sha256"], "holder_window_selection_changed")

    def rows():
        with psycopg.connect(settings.conninfo("owner")) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return aws_delete_prepare.catalog_rows(connection)

    before = rows()
    image, image_sha = publisher.image_report(Path(proposal["image_report"]))
    require(image_sha == proposal["image_report_sha256"], "holder_window_image_report_changed")
    version = json.loads(publisher.docker(["version", "--format", "{{json .}}"]))
    require(
        tuple(int(v) for v in version["Server"]["ApiVersion"].split(".")) >= (1, 46)
        and b"--platform" in publisher.docker(["push", "--help"]),
        "holder_window_single_platform_push",
    )
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        catalog = selection.catalog(pool, settings)
        require(catalog.inspect()["current_action_observed"], "holder_window_current_action")
        identity = RetainedAwsIdentity(selection)
        target = publication_target(catalog.binding, identity.context["account_id"], image)
        require(
            target == proposal["target"] and checksum(target) == proposal["target_sha256"],
            "holder_window_target_changed",
        )
        reads = OriginalAwsReads(identity, services=("sts",))
        try:
            actor = reads._call("sts", "get_caller_identity")
            require(
                actor["Account"] == target["account"] and actor["Arn"] == identity.context["principal_arn"],
                "holder_window_original_actor",
            )
        finally:
            reads.close()
        client = publisher.ecr_client(identity)
        try:
            publisher.repository_absent(client, target)
        finally:
            client.close()
        catalog.guard(target["binding"])
    canonical = ROOT / ".local/cloud/holder-images" / checksum(target["binding"])
    require(
        str(canonical) == proposal["canonical_directory"] and not canonical.exists(),
        "holder_window_preserve_canonical_history",
    )
    require(rows() == before, "holder_window_readonly_catalog")
    require(_private_json(path)[1] == expected_sha256, "holder_window_proposal_changed")
    return SimpleNamespace(proposal=proposal, canonical=canonical, path=path, catalog_tables=len(before))


def execute(path, expected_sha256, ci_path):
    checked = preflight(path, expected_sha256, ci_path)
    require(not checked.canonical.exists(), "holder_window_preserve_canonical_history")
    directory = path.parent / "approved-window"
    # Exclusive creation is the one-use claim. Never clear or resume an uncertain window.
    directory.mkdir(mode=0o700, exist_ok=False)
    state = {
        "started_at": datetime.now(UTC).isoformat(),
        "stage": "approved_window_claimed",
        "proposal_sha256": expected_sha256,
        "holders_installed": 0,
        "proofs_admitted": 0,
        "resource_deletions": 0,
        "shared_teardown": False,
    }

    def save():
        durable_save(directory / "state.json", state)

    save()
    proposal = checked.proposal
    try:
        state["stage"] = "fresh_canonical_prepare_dispatched"
        save()
        publisher.execute(
            SimpleNamespace(
                prepare=True, publish=None, preparation="initial", image_report=Path(proposal["image_report"])
            )
        )
        plan, plan_file_sha = _private_json(checked.canonical / "plan.json")
        match_plan(proposal, plan)
        state.update(
            stage="fresh_canonical_plan_matched", plan_sha256=checksum(plan), plan_file_sha256=plan_file_sha
        )
        save()
        state["stage"] = "publication_dispatched"
        save()
        publisher.execute(
            SimpleNamespace(
                prepare=False,
                publish=checksum(plan),
                preparation="initial",
                image_report=Path(proposal["image_report"]),
            )
        )
        result, result_sha = _private_json(checked.canonical / "result.json")
        require(
            result["publisher_source"] == proposal["publisher_source"]
            and result["image_source"] == proposal["target"]["image_source"]
            and result["image_report_sha256"] == proposal["image_report_sha256"]
            and result["target_sha256"] == proposal["target_sha256"],
            "holder_window_result_changed",
        )
        state.update(
            stage="published_pending_independent_readback",
            result_file_sha256=result_sha,
            manifest_digest=result["manifest_digest"],
            finished_at=datetime.now(UTC).isoformat(),
        )
        save()
        return state
    except BaseException as error:
        state.update(
            stage="stopped_for_review_no_replay",
            exception_type=type(error).__name__,
            stopped_at=datetime.now(UTC).isoformat(),
        )
        save()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proposal", required=True, type=Path)
    parser.add_argument("--proposal-sha256", required=True)
    parser.add_argument("--ci", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply-approved-window", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        checked = preflight(args.proposal, args.proposal_sha256, args.ci)
        print(
            json.dumps(
                {
                    "checked": True,
                    "proposal_sha256": args.proposal_sha256,
                    "catalog_tables_unchanged": checked.catalog_tables,
                    "repository_created": False,
                    "registry_uploads": 0,
                    "holders_installed": 0,
                    "shared_teardown": False,
                }
            )
        )
    else:
        result = execute(args.proposal, args.proposal_sha256, args.ci)
        print(
            json.dumps(
                {
                    "stage": result["stage"],
                    "manifest_digest": result["manifest_digest"],
                    "holders_installed": 0,
                    "proofs_admitted": 0,
                    "shared_teardown": False,
                }
            )
        )


if __name__ == "__main__":
    main()
