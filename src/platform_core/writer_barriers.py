"""Connect existing policy controllers and read-only writer observations.

The result is not permission-effectiveness evidence, a Terraform lease or SQL
fencing proof. The caller owns authorization and serialized administration.
"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import (
    deployment_writer_preconditions,
    fresh,
    validate_binding,
    validate_snapshot,
)
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_action import ActionPublicationFence
from platform_core.publication_closure import PublicationRunReader, publication_work_preconditions
from platform_core.runner_drain import RunnerDrainReader, runner_work_preconditions
from platform_core.runner_fence import RunnerFence


def together(*calls):
    """Run independent reads at the same time and return their results in order.

    One policy read makes about twenty AWS calls. One after another, all of them outlast the 30 seconds
    in which an observation counts as fresh.
    """
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return [future.result() for future in [pool.submit(call) for call in calls]]


class WriterBarriers:
    """Keep child journals separate and original; add no parent takeover record.

    Both policy controllers must use the same trusted canonical-catalog guard.
    Collectors authenticate their fixed read paths. deployment_reader supplies
    current Git/Application objects, never booleans uploaded by a caller.
    After any failed advance, reload fresh child controllers from their original
    durable records and construct a new coordinator. Never clear their dispatch.
    """

    def __init__(
        self,
        binding,
        publisher,
        runner,
        publications,
        jobs,
        deployment_selection,
        deployment_reader,
        *,
        runner_holder=None,
        check_jobs=(),
    ):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
            "writer_barriers_live_action_required",
        )
        require(
            isinstance(publisher, ActionPublicationFence)
            and isinstance(runner, RunnerFence)
            and isinstance(publications, PublicationRunReader)
            and isinstance(jobs, RunnerDrainReader)
            and publisher.guard == runner.guard
            and callable(deployment_reader),
            "writer_barriers_trusted_components_required",
        )
        self.binding = deepcopy(binding)
        self.publisher, self.runner = publisher, runner
        self.publications, self.jobs = publications, jobs
        self.deployment_selection = deepcopy(deployment_selection)
        self.deployment_reader = deployment_reader
        self.runner_holder = self._original_runner_holder = runner_holder
        self.check_jobs = deepcopy(list(check_jobs))
        self.targets = checksum(self._targets())
        self.poisoned = False
        self._current()

    def _targets(self):
        return {
            "publisher": self.publisher.selected,
            "runner": self.runner.selected,
            **({"holder": self.runner_holder.selected} if self.runner_holder is not None else {}),
        }

    def _current(self):
        require(self.runner_holder is self._original_runner_holder, "writer_barriers_holder_changed")
        if self.runner_holder is not None:
            from platform_core.writer_attach import PodStdioHoldingReader

            require(
                isinstance(self.runner_holder, PodStdioHoldingReader)
                and self.runner_holder.binding == self.binding
                and self.runner_holder.guard == self.publisher.guard,
                "writer_barriers_original_holder",
            )
        require(
            self.publisher.binding == self.runner.binding == self.binding
            and self.publisher.guard == self.runner.guard
            and checksum(self._targets()) == self.targets
            and self.publisher.selected["service_id"]
            == self.runner.selected["service_id"]
            == self.binding["service_id"],
            "writer_barriers_original_components_changed",
        )
        account = self.runner.selected["backend"]["allowed_account_ids"][0]
        require(
            self.publisher.selected["role"]["arn"].split(":")[4] == account
            and self.publisher.selected["repository"]["arn"].split(":")[4] == account
            and self.publisher.selected["role"]["id"] != self.runner.selected["role"]["id"],
            "writer_barriers_account_or_roles_changed",
        )
        snapshot = self.publisher.guard(deepcopy(self.binding))
        validate_snapshot(self.binding, snapshot)
        return snapshot

    def _collect(self):
        started = datetime.now(UTC)
        snapshot = self._current()
        publications, jobs, deployment = together(
            lambda: self.publications.collect(self.binding, snapshot),
            lambda: self.jobs.collect(self.binding["service_id"]),
            self.deployment_reader,
        )
        # Read the barriers after the inventories, so nothing can start behind an inventory that is done.
        publisher, runner = together(self.publisher.read, self.runner.read)
        snapshot = self._current()
        now = datetime.now(UTC)
        result = {
            "publications": publication_work_preconditions(
                self.binding, snapshot, publications, self.publications.repository_id, now
            ),
            "runner_work": runner_work_preconditions(
                self.binding, snapshot, jobs, now, holder=self.runner_holder, checks=self.check_jobs
            ),
            "deployment_writers": deployment_writer_preconditions(
                self.binding, snapshot, self.deployment_selection, deployment, now
            ),
        }
        # A slow collector cannot stretch an earlier policy read into a fresh result.
        fresh(started.isoformat(), now)
        result.update(
            started_at=started.isoformat(),
            observed_at=now.isoformat(),
            publisher_policy_read_sha256=checksum(publisher),
            runner_policy_read_sha256=checksum(runner),
        )
        return result

    def _observed(self):
        require(
            all(
                self.publisher.journal["steps"].get(k, {}).get("state") == "observed"
                for k in ("identity", "repository")
            )
            and self.runner.journal["state"] == "observed",
            "writer_barriers_policy_observation_required",
        )
        observations = self._collect()
        return {
            "classification": "Current policy documents and original writer observations; not complete fencing proof",
            "binding": deepcopy(self.binding),
            "targets_sha256": self.targets,
            "observed_at": observations["observed_at"],
            "observations": observations,
            "checks": {
                "current_original_action_rechecked": True,
                "publisher_policy_documents_observed": True,
                "runner_policy_document_observed": True,
                "publication_attempts_observed_terminal": True,
                "original_runner_jobs_and_pods_observed_terminal": True,
                "old_deployment_conditions_invalidated": True,
            },
            "requires_permission_effectiveness_and_accepted_request_reconciliation": True,
            "requires_continuous_native_state_exclusion": True,
        }

    def observe(self):
        """Read original observed policies and all writers again, without a write."""
        require(not self.poisoned, "writer_barriers_restart_required")
        return self._observed()

    def advance(self):
        """One bounded pass; uncertain children stop later effects without retry."""
        require(not self.poisoned, "writer_barriers_restart_required")
        self.poisoned = True
        self._collect()
        for call in (
            lambda: self.publisher.install("identity"),
            lambda: self.publisher.install("repository"),
            self.runner.install,
        ):
            self._current()
            require(call() is True, "writer_barriers_policy_unresolved")
        result = self._observed()
        self.poisoned = False
        return result
