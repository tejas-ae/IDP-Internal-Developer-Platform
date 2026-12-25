"""Read-only observations of original runner Jobs and their terminated Pods.

This is not credential revocation, state exclusion or authority for removal.
The authenticated client and catalog collector are trusted operator dependencies.
"""

from copy import deepcopy
from datetime import UTC, datetime

from platform_core.cloud_runner import validate_selected
from platform_core.delete_guard import canonical_uuid, fresh, validate_snapshot
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.runner_jobs import verify_existing_job
from platform_core.workflow_models import ActivityRef, OperationRef


def complete_list(value, kind):
    require(
        isinstance(value, dict)
        and value.get("kind") == kind + "List"
        and value.get("apiVersion") == ("batch/v1" if kind == "Job" else "v1")
        and isinstance(value.get("items"), list)
        and isinstance(value.get("metadata"), dict),
        "runner_drain_list_shape",
    )
    metadata = value["metadata"]
    remaining = metadata.get("remainingItemCount")
    require(
        isinstance(metadata.get("resourceVersion"), str)
        and bool(metadata["resourceVersion"])
        and metadata.get("continue", "") == ""
        and (remaining is None or type(remaining) is int and remaining == 0),
        "runner_drain_incomplete_list",
    )
    # Native typed lists can omit TypeMeta on their nested items. The validated
    # envelope supplies only missing fields; explicit mismatches still refuse.
    items = []
    api_version = "batch/v1" if kind == "Job" else "v1"
    for item in value["items"]:
        require(isinstance(item, dict) and item.get("kind", kind) == kind, "runner_drain_object_kind")
        require(item.get("apiVersion", api_version) == api_version, "runner_drain_object_api")
        items.append({"kind": kind, "apiVersion": api_version, **deepcopy(item)})
    return items


class RunnerDrainReader:
    """Use a trusted authenticated Kubernetes client; only three unfiltered GETs.

    Bracket the Pod read with stable Job objects. This does not stop future
    submissions or replace a physical credential barrier and state-lock lease.
    """

    def __init__(self, client):
        self.client = client

    def collect(self, service_id):
        require(canonical_uuid(service_id), "runner_drain_service_identity")
        namespace = "idp-run-" + service_id.replace("-", "")
        started = datetime.now(UTC).isoformat()

        def read(path, kind):
            response = self.client.get(path, follow_redirects=False)
            require(response.status_code == 200, "runner_drain_read_unavailable")
            require(
                response.request.method == "GET"
                and response.request.url.path == path
                and not response.request.url.query,
                "runner_drain_filtered_or_redirected_read",
            )
            body = response.json()
            complete_list(body, kind)
            return body

        jobs_path = "/apis/batch/v1/namespaces/" + namespace + "/jobs"
        before = read(jobs_path, "Job")
        pods = read("/api/v1/namespaces/" + namespace + "/pods", "Pod")
        after = read(jobs_path, "Job")
        return {
            "service_id": service_id,
            "namespace": namespace,
            "started_at": started,
            "observed_at": datetime.now(UTC).isoformat(),
            "jobs_before": before,
            "pods": pods,
            "jobs_after": after,
        }


def object_map(items, kind, namespace):
    result = {}
    names = set()
    for item in items:
        require(isinstance(item, dict) and item.get("kind") == kind, "runner_drain_object_kind")
        meta = item.get("metadata", {})
        require(
            isinstance(meta, dict)
            and meta.get("namespace") == namespace
            and all(
                isinstance(meta.get(k), str) and bool(meta[k]) for k in ("uid", "name", "resourceVersion")
            )
            and not meta.get("deletionTimestamp")
            and meta["uid"] not in result
            and meta["name"] not in names,
            "runner_drain_object_identity",
        )
        require(item.get("apiVersion") == ("batch/v1" if kind == "Job" else "v1"), "runner_drain_object_api")
        result[meta["uid"]] = item
        names.add(meta["name"])
    return result


def terminated_pod(pod, now):
    status = pod.get("status", {})
    require(isinstance(status, dict), "runner_drain_pod_status_shape")
    require(status.get("phase") in {"Succeeded", "Failed"}, "runner_drain_pod_not_terminal")
    spec = pod.get("spec", {})
    require(isinstance(spec, dict), "runner_drain_pod_spec_shape")
    for definitions, statuses in (
        ("containers", "containerStatuses"),
        ("initContainers", "initContainerStatuses"),
        ("ephemeralContainers", "ephemeralContainerStatuses"),
    ):
        containers = spec.get(definitions, [])
        observations = status.get(statuses, [])
        require(
            isinstance(containers, list)
            and isinstance(observations, list)
            and (definitions != "containers" or bool(containers))
            and all(isinstance(c, dict) and isinstance(c.get("name"), str) and c["name"] for c in containers)
            and all(
                isinstance(c, dict) and isinstance(c.get("name"), str) and c["name"] for c in observations
            ),
            "runner_drain_container_shape",
        )
        expected = [c["name"] for c in containers]
        actual = [c["name"] for c in observations]
        require(
            len(set(expected)) == len(expected)
            and len(set(actual)) == len(actual)
            and set(expected) == set(actual),
            "runner_drain_container_inventory",
        )
        for container in observations:
            state = container.get("state", {})
            require(
                isinstance(state, dict)
                and set(state) == {"terminated"}
                and isinstance(state["terminated"], dict)
                and type(state["terminated"].get("exitCode")) is int,
                "runner_drain_container_not_terminated",
            )
            try:
                finished = datetime.fromisoformat(state["terminated"].get("finishedAt"))
                valid = finished.tzinfo is not None and (finished - now).total_seconds() <= 5
            except TypeError, ValueError:
                valid = False
            require(valid, "runner_drain_container_finish_time")


def finished_job(job, accepted):
    """A Job is finished when exactly one accepted end condition is true and nothing is still running."""
    status = job.get("status", {})
    require(isinstance(status, dict), "runner_drain_job_status_shape")
    conditions = status.get("conditions", [])
    require(
        isinstance(conditions, list) and all(isinstance(c, dict) for c in conditions),
        "runner_drain_job_status_shape",
    )
    ended = [c.get("type") for c in conditions if c.get("status") == "True"]
    return (
        sum(name in accepted for name in ended) == 1
        and ("Failed" in accepted or not {"Failed", "FailureTarget"} & set(ended))
        and all(type(status.get(k, 0)) is int and status.get(k, 0) == 0 for k in ("active", "terminating"))
        and all(not status.get("uncountedTerminatedPods", {}).get(k) for k in ("succeeded", "failed"))
    )


def runner_work_preconditions(binding, snapshot, physical, now=None, *, holder=None, checks=()):
    """Return narrower check names that cannot substitute for complete fencing proof.

    `checks` holds the exact Jobs that the writer check submitted. They are not catalog work, so each one
    is accepted only by its recorded UID and full definition, and only after it has ended.
    """
    now = now or datetime.now(UTC)
    validate_snapshot(binding, snapshot, now)
    require(binding["step"] == "writers_fenced", "runner_drain_wrong_step")
    fresh(physical.get("started_at"), now)
    fresh(physical.get("observed_at"), now)
    require(
        datetime.fromisoformat(physical["started_at"]) <= datetime.fromisoformat(physical["observed_at"]),
        "runner_drain_observation_order",
    )
    namespace = "idp-run-" + binding["service_id"].replace("-", "")
    require(
        physical.get("service_id") == binding["service_id"] and physical.get("namespace") == namespace,
        "runner_drain_selection_changed",
    )
    rows = snapshot.get("runner_selections")
    require(isinstance(rows, list) and bool(rows), "runner_drain_catalog_missing")
    selected, operations, generations = {}, set(), set()
    provision = snapshot["execution"]["provisioning_operation_id"]
    for row in rows:
        require(
            isinstance(row, dict)
            and canonical_uuid(row.get("operation_id"))
            and row.get("service_id") == binding["service_id"]
            and type(row.get("generation")) is int
            and 0 < row["generation"] < binding["generation"]
            and row.get("state") == "provisioned"
            and isinstance(row.get("job_uid"), str)
            and bool(row["job_uid"])
            and bool(row.get("observed_at")),
            "runner_drain_catalog_unresolved_or_foreign",
        )
        require(
            row["job_uid"] not in selected
            and row["operation_id"] not in operations
            and row["generation"] not in generations,
            "runner_drain_duplicate_selection",
        )
        ref = ActivityRef(OperationRef(row["operation_id"], row["generation"], "unused"), "unused", "unused")
        validate_selected(row, ref)
        selected[row["job_uid"]] = row
        operations.add(row["operation_id"])
        generations.add(row["generation"])
    require(provision in operations, "runner_drain_original_provision_missing")
    before = object_map(complete_list(physical["jobs_before"], "Job"), "Job", namespace)
    after = object_map(complete_list(physical["jobs_after"], "Job"), "Job", namespace)
    require(before == after, "runner_drain_jobs_changed_during_read")
    checked = {entry["uid"]: entry["job"] for entry in checks}
    require(
        len(checked) == len(checks) and not set(checked) & set(selected), "runner_drain_duplicate_check_job"
    )
    require(set(after) == set(selected) | set(checked), "runner_drain_job_inventory_changed")
    for uid, expected in checked.items():
        require(verify_existing_job(after[uid], expected) == uid, "runner_drain_check_job_replaced")
        require(finished_job(after[uid], {"Complete", "Failed"}), "runner_drain_check_job_not_finished")
    for uid, row in selected.items():
        job, expected = after[uid], row["job"]
        require(verify_existing_job(job, expected) == uid, "runner_drain_job_replaced")
        require(job["spec"].get("suspend", False) is False, "runner_drain_job_suspended")
        require(
            finished_job(job, {"Complete"})
            and type(job["status"].get("succeeded")) is int
            and job["status"]["succeeded"] == expected["spec"]["completions"],
            "runner_drain_job_not_complete",
        )
    pods = object_map(complete_list(physical["pods"], "Pod"), "Pod", namespace)
    holder_uid = retained_uid = None
    if holder is not None:
        # The original holder is deliberately alive while testing its held
        # credentials. Keep it in the raw inventory; never exempt by label/name.
        from platform_core.writer_attach import PodStdioHoldingReader

        require(
            isinstance(holder, PodStdioHoldingReader) and holder.binding == binding,
            "runner_drain_original_holder_required",
        )
        creation = getattr(holder.client, "creation", None)
        replacement = getattr(getattr(creation, "plan", None), "preserved_replacement", None)
        expected_name = "writer-holder-" + binding["action_id"]
        if replacement is not None:
            from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
            from platform_core.holder_creation import HolderCreationJournal
            from platform_core.writer_successor_secret_review import failed_holder_termination

            require(
                type(creation) is HolderCreationJournal
                and type(replacement) is AcknowledgedSuccessorReplacement
                and creation.binding == binding
                and creation.replacement is replacement,
                "runner_drain_preserved_replacement_required",
            )
            _, active_plan = creation.read_selected_plan()
            expected_name, _ = replacement.distinct_names()
            retained = replacement.review["pod"]
            retained_uid = retained["uid"]
            require(
                active_plan.selected == holder.selected
                and retained_uid != holder.selected["pod"]["uid"]
                and retained_uid in pods
                and object_pin(pods[retained_uid], "Pod", retained["name"], namespace) == retained
                and failed_holder_termination(pods[retained_uid], now) == replacement.review["termination"],
                "runner_drain_retained_holder_changed",
            )
        require(
            holder.selected["context"]["pod_name"] == expected_name,
            "runner_drain_original_holder_required",
        )
        holder.collect()
        pin = holder.selected["pod"]
        holder_uid = pin["uid"]
        require(
            holder_uid in pods and object_pin(pods[holder_uid], "Pod", pin["name"], namespace) == pin,
            "runner_drain_original_holder_inventory",
        )
    owned = {uid: 0 for uid in after}
    for pod_uid, pod in pods.items():
        if pod_uid in (holder_uid, retained_uid):
            continue
        owners = pod["metadata"].get("ownerReferences", [])
        require(
            isinstance(owners, list)
            and len(owners) == 1
            and isinstance(owners[0], dict)
            and owners[0].get("apiVersion") == "batch/v1"
            and owners[0].get("kind") == "Job"
            and owners[0].get("controller") is True
            and owners[0].get("uid") in after,
            "runner_drain_foreign_or_orphan_pod",
        )
        uid = owners[0]["uid"]
        require(owners[0].get("name") == after[uid]["metadata"]["name"], "runner_drain_pod_owner_changed")
        terminated_pod(pod, now)
        owned[uid] += 1
    require(all(owned.values()), "runner_drain_retained_pods_missing")
    if holder is not None:
        holder.collect()
    return {
        "binding": deepcopy(binding),
        "observed_at": now.isoformat(),
        "namespace": namespace,
        "original_jobs": len(selected),
        **({"writer_check_jobs": len(checked)} if checked else {}),
        "terminated_pods": len(pods) - int(holder_uid is not None),
        **({"original_live_holder_pods": 1} if holder_uid is not None else {}),
        **({"retained_failed_holder_pods": 1} if retained_uid is not None else {}),
        "observation_sha256": checksum(physical),
        "checks": {"original_runner_jobs_complete": True, "retained_runner_pods_terminated": True},
    }
