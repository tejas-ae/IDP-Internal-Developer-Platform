"""Check retained recovery inputs and rehearse the observation gates offline."""

import argparse
import json
import sys
from pathlib import Path

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.runner_contract import Rejected
from platform_core.writer_context import REPOSITORY_ID, WORKFLOW
from platform_core.writer_operator import _private_json
from platform_core.writer_pod import validate_pending_holder
from platform_core.writer_stopped_preparation import StoppedPreparationReview


def _expectations(review, plan):
    previously_selected = review._json("selection")["selected"]
    previous = review._json("review")["scope"]
    pod = plan["retained_helper_pin"]
    config_volumes = [
        volume["secret"]
        for volume in previous["native"]["helper"]["new_pod_manifest"]["spec"]["volumes"]
        if volume["name"] == "holder-config"
    ]
    require(
        len(config_volumes) == 1
        and config_volumes[0].get("optional") is False
        and isinstance(config_volumes[0].get("secretName"), str)
        and bool(config_volumes[0]["secretName"]),
        "recovery_driver_original_configuration",
    )
    job = review.failed_job()
    require(
        (review.continues_stopped_attempt or job["source"] == previous["source_commit"])
        and type(job["attempt"]) is int
        and job["attempt"] == 1
        and type(job["job_id"]) is int
        and job["job_id"] > 0,
        "recovery_driver_original_holding_job",
    )
    expected = {
        "namespace": previously_selected["namespace"],
        "service_account": previously_selected["service_account"],
        "pod": pod,
        "secret_name": config_volumes[0]["secretName"],
        "run": {
            "id": job["run_id"],
            "workflow_id": previous["native"]["workflow_id"],
            "run_attempt": job["attempt"],
            "head_sha": job["source"],
            "head_branch": "main",
            "event": "workflow_dispatch",
            "path": WORKFLOW,
            "status": "completed",
            "conclusion": "failure",
        },
        "job_id": job["job_id"],
        "cache_generation": review.default_cache_generation(),
    }
    if review.continues_stopped_attempt:
        expected["failed_holding_run_ids"] = [run for run, _ in review.failed_deliveries()]
    return expected


def _rehearse(observations, expected):
    require(
        type(observations) is dict and observations.get("kind") == "offline-rehearsal",
        "recovery_driver_rehearsal_shape",
    )
    _check_observations({key: value for key, value in observations.items() if key != "kind"}, expected)


def _check_observations(observations, expected):
    require(
        type(observations) is dict
        and set(observations)
        == {"namespace", "service_account", "pod", "configuration", "run", "job", "cache"}
        and all(type(value) is dict for value in observations.values()),
        "recovery_driver_observation_shape",
    )
    for key in ("namespace", "service_account", "pod"):
        pin = expected[key]
        observed = observations[key]
        require(
            object_pin(observed, pin["kind"], pin["name"], pin["namespace"], pin["uid"]) == pin,
            "recovery_driver_retained_object_changed",
        )
    validate_pending_holder(observations["pod"])
    configuration = observations["configuration"]
    body = configuration.get("body")
    require(
        type(body) is dict
        and type(body.get("details")) is dict
        and configuration.get("http_status") == 404
        and all(
            body.get(k) == value
            for k, value in {"apiVersion": "v1", "kind": "Status", "reason": "NotFound", "code": 404}.items()
        )
        and body["details"].get("name") == expected["secret_name"]
        and body["details"].get("kind") == "secrets"
        and configuration.get("namespace") == expected["pod"]["namespace"],
        "recovery_driver_configuration_absence_not_proven",
    )
    run, job = observations["run"], observations["job"]
    require(
        all(type(run.get(k)) is type(v) and run[k] == v for k, v in expected["run"].items())
        and type(run.get("repository")) is dict
        and run.get("repository", {}).get("id") == REPOSITORY_ID
        and type(job.get("id")) is int
        and job["id"] == expected["job_id"]
        and job.get("run_id") == run["id"]
        and job.get("head_sha") == run["head_sha"]
        and job.get("status") == "completed"
        and job.get("conclusion") == "failure",
        "recovery_driver_holding_job_changed",
    )
    cache = observations["cache"]
    require(
        cache.get("addon_status") == "ACTIVE"
        and cache.get("configuration") == expected.get("cache_configuration", {})
        and type(cache.get("generation")) is int
        and cache["generation"] == cache.get("observed_generation") == expected["cache_generation"]
        and cache.get("ready") is True,
        "recovery_driver_cache_not_restored",
    )


def prepare_recovery(manifest, manifest_sha256, *, rehearsal=None):
    """Return a review receipt. Inputs from disk cannot establish live provenance."""
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        plan = review.plan()
        expected = _expectations(review, plan)
        if rehearsal is not None:
            _rehearse(rehearsal, expected)
        require(review.plan() == plan, "recovery_driver_plan_changed")
        return {
            "schema": 1,
            "kind": "offline-retained-helper-recovery",
            "manifest_sha256": manifest_sha256,
            "plan_sha256": checksum(plan),
            "recovery_paths_absent": True,
            "retained_configuration_claim_consumed": True,
            "rehearsal_passed": rehearsal is not None,
            "fresh_account_observation": False,
            "execution_authorized": False,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument(
        "--rehearsal", type=Path, help="Private JSON fixture containing offline observations."
    )
    args = parser.parse_args(argv)
    try:
        rehearsal = _private_json(args.rehearsal)[0] if args.rehearsal is not None else None
        receipt = prepare_recovery(args.manifest, args.manifest_sha256, rehearsal=rehearsal)
    except Rejected, OSError, KeyError, TypeError, ValueError:
        print("Offline recovery review refused. Preserve the retained records.", file=sys.stderr)
        return 1
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
