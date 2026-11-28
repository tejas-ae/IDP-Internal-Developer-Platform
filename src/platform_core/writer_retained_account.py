"""Bind retained-helper recovery observations to the original account readers."""

from copy import deepcopy
from pathlib import Path

from platform_core.delete_guard import fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
from platform_core.writer_acknowledged_native import VerifiedWorkingCode
from platform_core.writer_bootstrap import WriterBootstrapSources
from platform_core.writer_connections import CLUSTER, POD_IDENTITY_ADDON, OriginalAwsReads
from platform_core.writer_context import REPOSITORY, GithubHoldingReader
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_kubernetes import AGENT, OriginalKubernetesClient
from platform_core.writer_messages import _json
from platform_core.writer_operator import _private_json
from platform_core.writer_recovery_driver import _check_observations, _expectations
from platform_core.writer_retained_cache import (
    DISABLED,
    RetainedCredentialCache,
    cache_observation,
)
from platform_core.writer_retained_recovery_execution import _check_record, _scope, claim_retained_stage
from platform_core.writer_stopped_preparation import StoppedPreparationReview

ACCOUNT_INPUTS = (
    "writer_retained_account.py",
    "writer_retained_cache.py",
    "credential_cache_update.py",
    "writer_retained_native.py",
    "writer_retained_verification.py",
    "writer_retained_recovery_execution.py",
    "writer_stopped_preparation.py",
    "writer_retained_stop.py",
    "writer_custody_walk.py",
    "writer_acknowledged_recovery.py",
    "writer_unsent_recovery.py",
    "holder_creation.py",
    "holder_acknowledged_replacement.py",
    "writer_successor_secret_review.py",
    "writer_recovery_driver.py",
    "writer_connections.py",
    "writer_context.py",
    "writer_delivery.py",
    "writer_kubernetes.py",
    "writer_bootstrap.py",
    "writer_bootstrap_deadline.py",
    "writer_acknowledged_successor.py",
    "writer_preparation_continuation.py",
    "writer_secret_release.py",
    "writer_prepared_stream.py",
    "writer_startup_connection.py",
    "writer_runtime.py",
    "writer_mailbox.py",
    "writer_mailbox_signing.py",
    "publisher_probe_handoff.py",
    "runner_state_probe.py",
    "runner_state_sources.py",
    "unstarted_pod_custody.py",
    "unstarted_secret_reservation.py",
    "writer_pod.py",
)


class RetainedAccountObservations:
    """Read through a fixed-origin, read-only Kubernetes client and original AWS/GitHub owners."""

    def __init__(
        self, review, code, kube, github, *, verify_writers=False, cache_aware=False, delivery_tls=None
    ):
        require(
            type(review) is StoppedPreparationReview
            and type(code) is VerifiedWorkingCode
            and type(kube) is OriginalKubernetesClient
            and isinstance(kube.reads, OriginalAwsReads)
            and type(github) is PrivateGithubDelivery
            and kube.retained_review is review
            and kube.catalog.binding == review.binding
            and kube.identity is kube.reads.identity
            and kube.identity.selection.root == review.runtime
            and kube.authenticated is True
            and not kube.is_closed
            and not kube.poisoned,
            "retained_account_original_readers",
        )
        self._review, self._code, self._kube, self._github = review, code, kube, github
        self._components = review, code, kube, github, kube.reads, kube.identity, kube.catalog
        plan = review.plan()
        self._scope = _scope(
            review,
            plan,
            code.source_commit,
            verify_writers=verify_writers,
            cache_aware=cache_aware,
            delivery_tls=delivery_tls,
        )
        self._expected = _expectations(review, plan)
        self._cache = review._json("cache_review")["scope"]
        self._pin = checksum([self._scope, self._expected, self._cache])
        self._cache_window = RetainedCredentialCache(self) if cache_aware else None
        self._prepared = None
        self._configuration = None
        self._current(self._scope)

    def _current(self, scope):
        review, code, kube, github = self._review, self._code, self._kube, self._github
        require(
            all(
                current is original
                for current, original in zip(
                    (review, code, kube, github, kube.reads, kube.identity, kube.catalog),
                    self._components,
                    strict=True,
                )
            )
            and scope == self._scope
            and checksum([self._scope, self._expected, self._cache]) == self._pin
            and self._scope["source_commit"] == code.source_commit
            and kube.authenticated is True
            and not kube.is_closed
            and not kube.poisoned
            and kube.retained_review is review,
            "retained_account_original_scope_changed",
        )
        review.current()
        require(
            code.current()["source_commit"] == self._scope["source_commit"], "retained_account_source_changed"
        )
        root = Path(__file__).resolve().parent
        for name in ACCOUNT_INPUTS:
            require(
                code.file("src/platform_core/" + name) == root / name,
                "retained_account_foreign_source",
            )

    def _github_get(self, suffix):
        return _json(
            self._github._run(
                [
                    "api",
                    "--method",
                    "GET",
                    f"repos/{REPOSITORY}/{suffix}",
                    "--hostname",
                    "github.com",
                    "--header",
                    "X-GitHub-Api-Version: 2026-03-10",
                ]
            )
        )

    def _agent(self):
        kube = self._kube
        addon = kube.reads._call("eks", "describe_addon", clusterName=CLUSTER, addonName=POD_IDENTITY_ADDON)[
            "addon"
        ]
        response = kube.get(AGENT, follow_redirects=False)
        require(response.status_code == 200, "retained_account_kubernetes_read_unavailable")
        return addon, _json(response.content)

    def observe(self, scope):
        """Provide the existing execution driver's observation shape from fixed reads."""
        self._current(scope)
        prepared = self._prepared
        if prepared is not None:
            budget, publisher = prepared
            budget.remaining(publisher.scope)
        kube, reads = self._kube, self._kube.reads
        identity = kube.identity.context
        caller = reads._call("sts", "get_caller_identity")
        require(
            caller.get("Account") == identity["account_id"]
            and caller.get("Arn") == identity["principal_arn"],
            "retained_account_operator_changed",
        )
        expected = self._expected
        run = self._github_get(f"actions/runs/{expected['run']['id']}")
        job = self._github_get(f"actions/jobs/{expected['job_id']}")
        started = kube.clock()
        if self._cache_window is None:
            addon, daemon = self._agent()
            cache = cache_observation(addon, daemon, self._cache, identity["account_id"])
        else:
            cache = self._cache_window.observation(scope)
            if cache["configuration"] == DISABLED:
                expected = {
                    **expected,
                    "cache_generation": scope["credential_cache"]["default_generation"] + 1,
                    "cache_configuration": DISABLED,
                }

        def get(path, status=200):
            response = kube.get(path, follow_redirects=False)
            require(response.status_code == status, "retained_account_kubernetes_read_unavailable")
            return _json(response.content)

        namespace = expected["pod"]["namespace"]
        prefix = f"/api/v1/namespaces/{namespace}"
        observations = {
            "run": run,
            "job": job,
            "cache": cache,
            "namespace": get(prefix),
            "service_account": get(prefix + "/serviceaccounts/terraform"),
            "pod": get(prefix + "/pods/" + expected["pod"]["name"]),
            "configuration": {
                "http_status": 404,
                "namespace": namespace,
                "body": get(prefix + "/secrets/" + expected["secret_name"], 404),
            },
        }
        _check_observations(observations, expected)
        self._current(scope)
        fresh(started.isoformat(), kube.clock())
        require(self._prepared is prepared, "retained_account_configuration_changed_during_read")
        if prepared is not None:
            budget.remaining(publisher.scope)
        return deepcopy(observations)

    def reserve_configuration(self, scope, receipts, *, custody, sources, endpoint, ca):
        """Render from the checked successor delivery and reserve a separate journal."""
        review = self._review
        claim_retained_stage(review, scope, "reserve_configuration", receipts)
        self._current(scope)
        require(
            self._prepared is None
            and type(custody) is UnstartedPodCustody
            and type(sources) is WriterBootstrapSources
            and type(sources.publisher_holder) is GithubHoldingReader
            and custody.creation.directory == Path(review.manifest["directories"]["creation"]["path"])
            and custody.creation.plan.catalog is self._kube.catalog
            and custody.creation.binding == scope["binding"]
            and custody.expected_record_hash == scope["parent_digests"]["creation"]
            and custody.selected["pod"] == scope["retained_helper_pin"],
            "retained_account_configuration_custody_changed",
        )
        custody.current()
        coordinator, delivery = receipts["prepare_coordinator"], receipts["prepare_delivery"]
        for stage in ("prepare_coordinator", "prepare_delivery"):
            _check_record(scope, stage, receipts[stage]["record_sha256"])
        row, digest = _private_json(Path(scope["paths"]["delivery"]) / "delivery.json")
        require(
            digest == delivery["record_sha256"]
            and row["binding"] == scope["binding"]
            and row["scope"]["source"] == scope["source_commit"]
            and (delivery["run_id"] not in {run for run, _ in review.failed_deliveries()})
            and (row["nonce"] not in {nonce for _, nonce in review.failed_deliveries()})
            and row["scope"]["owner"] == self._kube.identity.context["account_id"]
            and row["scope"]["bucket"] == self._kube.identity.foundation["state_bucket_name"]
            and set(row["steps"]) == {"secret", "dispatch"}
            and all(step["state"] == "checked" for step in row["steps"].values())
            and row["steps"]["dispatch"]["response"]["workflow_run_id"] == delivery["run_id"]
            and sources.publisher_holder.selected["context"]
            == {"source": scope["source_commit"], "run_id": str(delivery["run_id"]), "attempt": "1"}
            and sources.publisher_holder.selected["workflow_id"] == self._expected["run"]["workflow_id"],
            "retained_account_configuration_delivery_changed",
        )
        publisher = sources.publisher_holder
        plan = custody.creation.active_plan()
        require(
            plan.secret_name == self._expected["secret_name"],
            "retained_account_configuration_name_changed",
        )
        # Rendering verifies the publisher through its normal before/after
        # metadata reads. Charge the original holding-step age before claiming.
        body = plan.configuration(sources, endpoint, ca)
        budget = publisher.bootstrap_budget()
        body_hash = checksum(body)
        require(
            body_hash not in review.consumed_body_hashes(),
            "retained_account_consumed_configuration",
        )
        pins = {
            "path": scope["paths"]["configuration"],
            "helper_uid": scope["retained_helper_pin"]["uid"],
            "configuration_name": plan.secret_name,
            "creation_sha256": custody.expected_record_hash,
            "coordinator_sha256": coordinator["record_sha256"],
            "delivery_sha256": delivery["record_sha256"],
        }
        reservation = _RetainedConfigurationReservation(custody, body_hash, pins, self._pin, sources, budget)
        budget.remaining(publisher.scope)
        reservation.reserve()
        self._current(scope)
        budget.remaining(publisher.scope)
        self._prepared = budget, publisher
        self._configuration = reservation, body
        return {**pins, "record_sha256": reservation.pinned.digest}


class _RetainedConfigurationReservation(UnstartedSecretReservation):
    """Reuse the journal protocol with the stopped attempt's canonical successor path."""

    def __init__(self, custody, body_hash, pins, account_pin, sources, budget):
        self._pins, self._account_pin = deepcopy(pins), account_pin
        self._render_inputs = sources, sources.scope(), budget
        super().__init__(custody, body_hash)
        self.directory = self._directory = Path(pins["path"])
        self.scope = self._scope = checksum(self._selection())

    def match_render_inputs(self, sources, budget):
        original, source_scope, deadline = self._render_inputs
        require(
            sources is original and sources.scope() == source_scope and budget is deadline,
            "retained_account_configuration_render_inputs_changed",
        )

    def _selection(self):
        return {
            **super()._selection(),
            "stopped_configuration": self._pins,
            "retained_account_sha256": self._account_pin,
        }
