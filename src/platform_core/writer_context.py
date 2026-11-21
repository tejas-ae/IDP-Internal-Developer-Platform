"""Fresh read-only identity observations for selected credential-holding contexts.

These readers do not authenticate bridge messages, install admission, issue
credentials or prove that a process will remain alive after the observation.
"""

import re
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from platform_core.delete_guard import canonical_uuid, fresh, validate_binding, validate_snapshot
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.publication_closure import decimal, positive, same_run_execution
from platform_core.writer_acquisition import WORKFLOW

REPOSITORY = "tejas-ae/IDP-Internal-Developer-Platform"
REPOSITORY_ID = 1417915690
OWNER_ID = 201814263
JOB = "Hold writer credentials"
STEP = "Hold the original writer session"


class _BoundReader:
    def __init__(self, binding, selected, guard, clock):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
            "writer_context_original_action_required",
        )
        require(callable(guard), "writer_context_catalog_guard_required")
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.guard, self.clock = guard, clock or (lambda: datetime.now(UTC))
        self.scope = checksum({"binding": self.binding, "selected": self.selected})
        self.last_observation = None
        self._current()

    def _now(self):
        now = self.clock()
        require(isinstance(now, datetime) and now.tzinfo is not None, "writer_context_clock")
        return now

    def _current(self):
        require(
            checksum({"binding": self.binding, "selected": self.selected}) == self.scope,
            "writer_context_selection_changed",
        )
        validate_snapshot(self.binding, self.guard(deepcopy(self.binding)), self._now())

    def _time(self, value):
        try:
            parsed = datetime.fromisoformat(value)
            valid = parsed.tzinfo is not None and parsed <= self._now() + timedelta(seconds=5)
        except TypeError, ValueError:
            valid = False
        require(valid, "writer_context_remote_time")
        return parsed

    def _finish(self, started, observations):
        self._current()
        now = self._now()
        require(now >= started, "writer_context_clock_reversed")
        fresh(started.isoformat(), now)
        result = {
            "started_at": started.isoformat(),
            "observed_at": now.isoformat(),
            "context": deepcopy(self.selected["context"]),
        }
        self.last_observation = {
            "classification": "Current selected holding context readback; no bridge authentication or issuer proof",
            "binding_sha256": checksum(self.binding),
            "selection_sha256": checksum(self.selected),
            "observation_sha256": checksum(observations),
            "started_at": result["started_at"],
            "observed_at": result["observed_at"],
            "permission_denial_verified": False,
            "bridge_message_authenticated": False,
        }
        return result


def github_holding_job(value, c, job_id, check_time):
    """Validate job metadata only; this supplies neither action nor bearer authority."""
    require(
        isinstance(value, dict)
        and value.get("total_count") == 1
        and type(value["total_count"]) is int
        and isinstance(value.get("jobs"), list)
        and len(value["jobs"]) == 1,
        "writer_context_job_inventory",
    )
    job = value["jobs"][0]
    require(
        isinstance(job, dict)
        and type(job.get("id")) is int
        and job["id"] == job_id
        and type(job.get("run_id")) is int
        and job["run_id"] == int(c["run_id"])
        and job.get("head_sha") == c["source"]
        and job.get("head_branch") == "main"
        and job.get("name") == JOB
        and job.get("status") == "in_progress"
        and job.get("conclusion") is None
        and job.get("completed_at") is None
        and job.get("labels") == ["ubuntu-24.04"]
        and (
            "run_attempt" not in job
            or type(job["run_attempt"]) is int
            and job["run_attempt"] == int(c["attempt"])
        ),
        "writer_context_job_changed",
    )
    check_time(job.get("started_at"))
    steps = job.get("steps")
    require(
        isinstance(steps, list)
        and 0 < len(steps) <= 30
        and all(isinstance(s, dict) and positive(s.get("number")) for s in steps),
        "writer_context_job_steps",
    )
    numbers = [s["number"] for s in steps]
    holds = [s for s in steps if s.get("name") == STEP]
    require(numbers == sorted(set(numbers)) and len(holds) == 1, "writer_context_holding_step_missing")
    hold = holds[0]
    for step in steps:
        if step["number"] < hold["number"]:
            require(
                step.get("status") == "completed" and step.get("conclusion") == "success",
                "writer_context_setup_incomplete",
            )
        elif step["number"] == hold["number"]:
            require(
                step.get("status") == "in_progress"
                and step.get("conclusion") is None
                and step.get("completed_at") is None,
                "writer_context_holding_step_not_running",
            )
            check_time(step.get("started_at"))
        else:
            require(
                step.get("status") in ("queued", "pending")
                and step.get("conclusion") is None
                and step.get("started_at") is None
                and step.get("completed_at") is None,
                "writer_context_later_step_started",
            )
    return {
        k: deepcopy(job[k])
        for k in (
            "id",
            "run_id",
            "head_sha",
            "head_branch",
            "name",
            "status",
            "conclusion",
            "started_at",
            "completed_at",
            "labels",
            "steps",
        )
    }


class GithubHoldingReader(_BoundReader):
    """Bracket the one selected job with latest-run, attempt and workflow reads.

    reader is the existing authenticated fixed-repository GithubReader. There is
    exactly one job in this dedicated holding profile, with the holding step
    running. The signed GitHub token is still verified separately by the issuer
    collector; metadata and runner labels do not authenticate a bridge message.
    """

    def __init__(self, binding, selected, reader, guard, *, clock=None):
        require(
            isinstance(selected, dict)
            and set(selected) == {"context", "workflow_id", "job_id"}
            and isinstance(selected["context"], dict)
            and set(selected["context"]) == {"source", "run_id", "attempt"}
            and isinstance(selected["context"]["source"], str)
            and re.fullmatch(r"[a-f0-9]{40}", selected["context"]["source"])
            and all(decimal(selected["context"][k]) for k in ("run_id", "attempt"))
            and all(positive(selected[k]) for k in ("workflow_id", "job_id"))
            and reader.repository == REPOSITORY,
            "writer_context_github_selection",
        )
        self.reader = reader
        self._bootstrap_deadline = self._original_bootstrap_deadline = None
        super().__init__(binding, selected, guard, clock)

    def _workflow(self, value):
        require(
            isinstance(value, dict)
            and type(value.get("id")) is int
            and value["id"] == self.selected["workflow_id"]
            and value.get("path") == WORKFLOW
            and value.get("state") == "active",
            "writer_context_workflow_changed",
        )
        return {k: value[k] for k in ("id", "path", "state")}

    def _run(self, value):
        c = self.selected["context"]
        require(isinstance(value, dict), "writer_context_run_shape")
        require(
            type(value.get("id")) is int
            and value["id"] == int(c["run_id"])
            and type(value.get("run_attempt")) is int
            and value["run_attempt"] == int(c["attempt"])
            and type(value.get("workflow_id")) is int
            and value["workflow_id"] == self.selected["workflow_id"]
            and value.get("path") == WORKFLOW
            and value.get("head_sha") == c["source"]
            and value.get("head_branch") == "main"
            and value.get("event") == "workflow_dispatch"
            and value.get("status") == "in_progress"
            and value.get("conclusion") is None,
            "writer_context_execution_changed",
        )
        for key in ("repository", "head_repository"):
            repo = value.get(key, {})
            require(
                isinstance(repo, dict)
                and type(repo.get("id")) is int
                and repo["id"] == REPOSITORY_ID
                and repo.get("full_name") == REPOSITORY
                and isinstance(repo.get("owner"), dict)
                and type(repo["owner"].get("id")) is int
                and repo["owner"]["id"] == OWNER_ID,
                "writer_context_repository_changed",
            )
        require(
            self._time(value.get("created_at")) <= self._time(value.get("updated_at")),
            "writer_context_run_time_order",
        )
        return {
            k: value[k]
            for k in (
                "id",
                "run_attempt",
                "workflow_id",
                "path",
                "head_sha",
                "head_branch",
                "event",
                "status",
                "conclusion",
                "created_at",
                "updated_at",
            )
        }

    def _job(self, value):
        return github_holding_job(value, self.selected["context"], self.selected["job_id"], self._time)

    def collect(self):
        self.last_observation = None
        started = self._now()
        self._current()
        c = self.selected["context"]
        workflow_path = "actions/workflows/writer-probes.yml"
        run_path = f"actions/runs/{c['run_id']}"
        attempt_path = run_path + f"/attempts/{c['attempt']}"
        jobs_path = attempt_path + "/jobs?per_page=100&page=1"
        before = self._workflow(self.reader.read(workflow_path))
        latest = self._run(self.reader.read(run_path))
        attempt = self._run(self.reader.read(attempt_path))
        job = self._job(self.reader.read(jobs_path))
        require(same_run_execution(latest, attempt), "writer_context_run_attempt_disagree")
        require(job == self._job(self.reader.read(jobs_path)), "writer_context_job_changed_during_read")
        require(
            attempt == self._run(self.reader.read(attempt_path))
            and latest == self._run(self.reader.read(run_path)),
            "writer_context_attempt_changed_during_read",
        )
        require(
            before == self._workflow(self.reader.read(workflow_path)),
            "writer_context_workflow_changed_during_read",
        )
        result = self._finish(started, {"workflow": before, "latest": latest, "attempt": attempt, "job": job})
        hold = next(s for s in job["steps"] if s["name"] == STEP)
        if not hasattr(self, "_bootstrap_started_at"):
            # Capture metadata only. Ordinary context reads do not gain a new expiry rule.
            self._bootstrap_started_at = hold["started_at"]
        else:
            require(
                hold["started_at"] == self._bootstrap_started_at, "writer_context_bootstrap_start_changed"
            )
        return result

    def bootstrap_budget(self):
        from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline

        if not hasattr(self, "_bootstrap_started_at"):
            self.collect()
        self._current()
        require(
            self._bootstrap_deadline is self._original_bootstrap_deadline,
            "writer_context_bootstrap_budget_changed",
        )
        if self._bootstrap_deadline is None:
            self._bootstrap_deadline = PublisherBootstrapDeadline(
                self.scope, self._bootstrap_started_at, self.clock
            )
            self._original_bootstrap_deadline = self._bootstrap_deadline
        self._bootstrap_deadline.remaining(self.scope)
        return self._bootstrap_deadline


class PodHoldingReader(_BoundReader):
    """Read the original namespace, service account and scheduled running Pod twice.

    client is authenticated to the reviewed EKS cluster. Pins come from the
    reviewed post-admission selection. Exact definition and
    process readback does not prove the creation-time admission decision, validate
    a presented JWT or establish current Pod Identity association authority.
    RunnerFence supplies separate current association/state checks.
    """

    def __init__(self, binding, selected, client, guard, *, clock=None):
        require(
            isinstance(selected, dict)
            and set(selected) == {"context", "namespace", "service_account", "pod"},
            "writer_context_pod_selection",
        )
        c = selected["context"]
        namespace = "idp-run-" + binding["service_id"].replace("-", "")
        require(
            isinstance(c, dict)
            and set(c) == {"issuer", "namespace", "service_account_uid", "pod_name", "pod_uid"}
            and c["namespace"] == namespace
            and canonical_uuid(c["pod_uid"])
            and canonical_uuid(c["service_account_uid"])
            and isinstance(c["pod_name"], str)
            and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]|[a-z0-9]", c["pod_name"])
            and isinstance(c["issuer"], str)
            and re.fullmatch(r"https://oidc\.eks\.us-east-1\.amazonaws\.com/id/[A-Za-z0-9]{32}", c["issuer"]),
            "writer_context_pod_identity",
        )
        for key, kind, name, ns, uid in [
            ("namespace", "Namespace", namespace, None, None),
            ("service_account", "ServiceAccount", "terraform", namespace, c["service_account_uid"]),
            ("pod", "Pod", c["pod_name"], namespace, c["pod_uid"]),
        ]:
            pin = selected[key]
            require(
                isinstance(pin, dict)
                and set(pin) == {"kind", "name", "namespace", "uid", "definition_sha256"}
                and pin["kind"] == kind
                and pin["name"] == name
                and pin["namespace"] == ns
                and canonical_uuid(pin["uid"])
                and (uid is None or pin["uid"] == uid)
                and isinstance(pin["definition_sha256"], str)
                and re.fullmatch(r"[a-f0-9]{64}", pin["definition_sha256"]),
                "writer_context_object_pin",
            )
        origin = urlsplit(str(client.base_url))
        require(
            origin.scheme == "https"
            and bool(origin.hostname)
            and not origin.username
            and not origin.password
            and not origin.query
            and not origin.fragment
            and origin.path in ("", "/"),
            "writer_context_kubernetes_origin",
        )
        self.client, self.origin = client, (origin.scheme, origin.netloc)
        super().__init__(binding, selected, guard, clock)

    def _read(self, key, path):
        response = self.client.get(path, follow_redirects=False)
        url = urlsplit(str(response.request.url))
        require(
            response.status_code == 200
            and response.request.method == "GET"
            and (url.scheme, url.netloc) == self.origin
            and url.path == path
            and not url.query
            and not url.fragment
            and len(response.content) <= 1000000,
            "writer_context_kubernetes_read",
        )
        value = response.json()
        pin = self.selected[key]
        require(
            object_pin(value, pin["kind"], pin["name"], pin["namespace"], pin["uid"]) == pin
            and value.get("apiVersion") == "v1",
            "writer_context_original_object_changed",
        )
        return value

    def _running(self, pod):
        spec, status = pod.get("spec", {}), pod.get("status", {})
        require(
            spec.get("serviceAccountName") == "terraform"
            and spec.get("automountServiceAccountToken") is False
            and spec.get("restartPolicy") == "Never"
            and all(
                not spec.get(k)
                for k in ("hostNetwork", "hostPID", "hostIPC", "initContainers", "ephemeralContainers")
            )
            and isinstance(spec.get("nodeName"), str)
            and bool(spec["nodeName"]),
            "writer_context_pod_authority",
        )
        containers = spec.get("containers")
        statuses = status.get("containerStatuses")
        require(
            status.get("phase") == "Running"
            and isinstance(containers, list)
            and len(containers) == 1
            and isinstance(statuses, list)
            and len(statuses) == 1
            and not status.get("initContainerStatuses")
            and not status.get("ephemeralContainerStatuses")
            and isinstance(containers[0], dict)
            and isinstance(statuses[0], dict),
            "writer_context_pod_not_running",
        )
        container, observed = containers[0], statuses[0]
        security = container.get("securityContext", {})
        p_security = spec.get("securityContext", {})
        require(
            security.get("allowPrivilegeEscalation") is False
            and security.get("readOnlyRootFilesystem") is True
            and not security.get("privileged", False)
            and security.get("capabilities") == {"drop": ["ALL"]}
            and security.get("runAsNonRoot", p_security.get("runAsNonRoot")) is True
            and type(security.get("runAsUser", p_security.get("runAsUser"))) is int
            and security.get("runAsUser", p_security.get("runAsUser")) > 0
            and security.get("seccompProfile", p_security.get("seccompProfile"))
            == {"type": "RuntimeDefault"},
            "writer_context_pod_security",
        )
        image = container.get("image")
        require(
            isinstance(image, str) and re.fullmatch(r"[^\s@]+@sha256:[a-f0-9]{64}", image),
            "writer_context_image_pin",
        )
        state = observed.get("state", {})
        require(
            observed.get("name") == container.get("name")
            and observed.get("ready") is True
            and observed.get("started") is True
            and type(observed.get("restartCount")) is int
            and observed["restartCount"] == 0
            and not observed.get("lastState")
            and isinstance(observed.get("containerID"), str)
            and re.fullmatch(r"containerd://[a-f0-9]{64}", observed["containerID"])
            and isinstance(observed.get("imageID"), str)
            and observed["imageID"].rsplit("@", 1)[-1] == image.rsplit("@", 1)[-1]
            and isinstance(state, dict)
            and set(state) == {"running"}
            and isinstance(state["running"], dict),
            "writer_context_container_changed",
        )
        require(
            self._time(pod.get("metadata", {}).get("creationTimestamp"))
            <= self._time(state["running"].get("startedAt")),
            "writer_context_container_time",
        )
        conditions = status.get("conditions", [])
        require(
            isinstance(conditions, list)
            and all(isinstance(v, dict) and isinstance(v.get("type"), str) for v in conditions)
            and len({v["type"] for v in conditions}) == len(conditions)
            and all(
                any(v["type"] == kind and v.get("status") == "True" for v in conditions)
                for kind in ("Ready", "Initialized", "ContainersReady")
            ),
            "writer_context_pod_readiness",
        )
        return {
            "container_id": observed["containerID"],
            "image_id": observed["imageID"],
            "started_at": state["running"]["startedAt"],
        }

    def collect(self):
        self.last_observation = None
        started = self._now()
        self._current()
        c = self.selected["context"]
        ns = c["namespace"]
        paths = {
            "namespace": "/api/v1/namespaces/" + ns,
            "service_account": f"/api/v1/namespaces/{ns}/serviceaccounts/terraform",
            "pod": f"/api/v1/namespaces/{ns}/pods/{c['pod_name']}",
        }
        before = {key: self._read(key, path) for key, path in paths.items()}
        require(
            before["namespace"].get("status", {}).get("phase") == "Active",
            "writer_context_namespace_not_active",
        )
        require(
            before["service_account"].get("automountServiceAccountToken") is False,
            "writer_context_service_account_automount",
        )
        process = self._running(before["pod"])
        after = {key: self._read(key, paths[key]) for key in reversed(paths)}
        require(
            after["namespace"].get("status", {}).get("phase") == "Active"
            and after["service_account"].get("automountServiceAccountToken") is False
            and self._running(after["pod"]) == process,
            "writer_context_process_changed_during_read",
        )
        return self._finish(started, {"pins": {k: self.selected[k] for k in paths}, "process": process})


class WriterHoldingContexts:
    """Supply the concrete readers to the existing acquisition coordinator."""

    def __init__(self, publisher, runner):
        require(
            isinstance(publisher, GithubHoldingReader)
            and isinstance(runner, PodHoldingReader)
            and publisher.binding == runner.binding
            and publisher.guard == runner.guard,
            "writer_context_readers_must_share_original_action",
        )
        self.publisher, self.runner = publisher, runner
        self.binding = deepcopy(publisher.binding)
        self.contexts = {k: deepcopy(getattr(self, k).selected["context"]) for k in ("publisher", "runner")}

    def __call__(self, kind):
        require(kind in {"publisher", "runner"}, "writer_context_kind")
        require(
            self.publisher.binding == self.runner.binding == self.binding
            and self.publisher.guard == self.runner.guard
            and all(getattr(self, k).selected["context"] == self.contexts[k] for k in self.contexts),
            "writer_context_original_readers_changed",
        )
        return getattr(self, kind).collect()
