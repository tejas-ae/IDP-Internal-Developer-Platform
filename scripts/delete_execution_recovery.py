"""Continue only the original local deletion's first unproven action after independent readback."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import time
import traceback
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import delete_execution_check as original
import delete_worker_image
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.worker import Replayer

from platform_core.config import Settings
from platform_core.delete_execution import CHECKS, STEPS, DeleteVerifier, notify_deletions
from platform_core.workflow_config import local_docker_network
from platform_worker.delete_workflow import AwsServiceDeleteWorkflowV1

ROOT = original.ROOT
REPORT = ROOT / "evidence/service-deletions/execution-recovery-check.json"
INPUTS = original.INPUTS + ["scripts/delete_execution_recovery.py", "tests/test_delete_recovery.py"]


def guard(failed, journal):
    if REPORT.exists():
        raise RuntimeError("preserve_original_deletion_recovery_report")
    if journal.get("completed") or journal.get("recovery_attempted"):
        raise RuntimeError("reconcile_original_deletion_recovery_first")
    if (
        failed.get("success") is not False
        or failed.get("failure_type") != "RaiseException"
        or failed.get("fixture_id") != journal.get("fixture_id")
        or failed.get("service_id") != journal.get("service_id")
        or failed.get("operation_id") != journal.get("operation_id")
        or failed.get("workflow_run_id") != journal.get("workflow_run_id")
        or not journal.get("dispatch_attempted")
        or len(journal.get("containers", [])) != 2
        or len(failed.get("checks", {})) != 11
        or not all(failed["checks"].values())
    ):
        raise RuntimeError("original_deletion_checkpoint_not_recoverable")


class Recovery:
    def __init__(self, failed, journal):
        self.failed, self.j = failed, journal
        self.d = Path(journal["directory"])
        self.settings = replace(Settings.load(ROOT), database=journal["database"])
        self.op, self.sid = journal["operation_id"], journal["service_id"]
        self.namespace = journal["namespace"]

    def query(self, statement, args=()):
        with psycopg.connect(self.settings.conninfo("owner"), row_factory=dict_row) as c:
            return c.execute(statement, args).fetchone()

    def save(self):
        original.write_private(original.JOURNAL, self.j)

    def docker(self, args, label):
        result = subprocess.run(["docker", *args], cwd=ROOT, capture_output=True, text=True, timeout=120)
        p = self.d / ("recovery-" + label + ".log")
        p.write_text(result.stdout + result.stderr)
        p.chmod(0o600)
        if result.returncode:
            raise RuntimeError("original_deletion_runtime_readback_failed")
        return result.stdout

    def inspect(self, name):
        return json.loads(self.docker(["inspect", name], "inspect-" + name))[0]

    def checkpoint(self, image):
        current = self.query("SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s", (self.op,))[
            "value"
        ]
        selected = self.query(
            "SELECT to_jsonb(d) AS value FROM catalog.delete_executions d WHERE operation_id=%s", (self.op,)
        )["value"]
        actions = self.query(
            "SELECT jsonb_agg(to_jsonb(a) ORDER BY ordinal) AS value FROM catalog.delete_actions a"
        )["value"]
        counters = self.query(
            "SELECT (SELECT count(*) FROM catalog.delete_observations) AS proofs,(SELECT count(*) FROM catalog.delete_notifications) AS notices,(SELECT count(*) FROM catalog.runner_selections) AS runners,(SELECT count(*) FROM catalog.operations) AS operations"
        )
        service = self.query(
            "SELECT generation,desired_state,observed_health FROM catalog.services WHERE id=%s", (self.sid,)
        )
        if (
            current["state"] != "running"
            or current["generation"] != 2
            or current["workflow_run_id"] != self.j["workflow_run_id"]
            or current["workflow_namespace"] != self.namespace
            or current["finished_at"] is not None
            or counters != {"proofs": 0, "notices": 0, "runners": 1, "operations": 2}
            or service != {"generation": 2, "desired_state": "absent", "observed_health": "unknown"}
            or len(actions or []) != 1
            or actions[0]["ordinal"] != 1
            or actions[0]["step"] != "writers_fenced"
            or actions[0]["run_id"] != current["workflow_run_id"]
            or actions[0]["operation_id"] != self.op
            or selected != json.loads((self.d / "activated-plan.json").read_text())
        ):
            raise RuntimeError("original_deletion_live_checkpoint_changed")
        prior = json.loads((self.d / "synthetic-prior.json").read_text())
        if (
            self.query(
                "SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s",
                (self.j["prior_operation_id"],),
            )["value"]
            != prior["operation"]
            or self.query("SELECT to_jsonb(r) AS value FROM catalog.runner_selections r")["value"]
            != prior["runner"]
        ):
            raise RuntimeError("original_deletion_prior_records_changed")
        server_name = "idp-temporal-" + self.j["fixture_id"]
        fault_name = "idp-delete-fault-" + self.j["fixture_id"]
        if self.j["containers"] != [server_name, fault_name]:
            raise RuntimeError("original_deletion_container_set_changed")
        server, fault = self.inspect(server_name), self.inspect(fault_name)
        if (
            not server["State"]["Running"]
            or not fault["State"]["Running"]
            or fault["Image"] != image["image_id"]
            or any(
                x["Config"].get("Labels", {}).get("Fixture") != self.j["fixture_id"] for x in [server, fault]
            )
            or not any(
                m["Destination"] == "/state" and m["Source"] == str(self.d / "temporal")
                for m in server["Mounts"]
            )
            or len(fault["Mounts"]) != 1
            or fault["Mounts"][0]["Destination"] != "/app/.local/secrets/catalog-delete-worker-password"
            or fault["Mounts"][0]["RW"]
            or "DELETE_CHECK_EXIT_AFTER_RESULT=1" not in fault["Config"]["Env"]
        ):
            raise RuntimeError("original_deletion_owned_runtime_changed")
        trace = (self.d / "failure.log").read_text()
        if "psycopg.errors.RaiseException: STALE_DELETE_PROOF" not in trace:
            raise RuntimeError("original_deletion_failure_not_freshness_refusal")
        return current, selected, actions[0], prior, fault_name

    def start_replacement(self, image, queue):
        name = "idp-delete-recovered-" + self.j["fixture_id"]
        self.j["containers"].append(name)
        self.save()
        args = [
            "run",
            "-d",
            "--name",
            name,
            "--network",
            local_docker_network(),
            "--label",
            "Fixture=" + self.j["fixture_id"],
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=128",
            "--memory=1g",
            "--cpus=1",
            "--user",
            str(os.getuid()) + ":" + str(os.getgid()),
            "--tmpfs",
            "/tmp:rw,size=64m,uid=" + str(os.getuid()) + ",gid=" + str(os.getgid()),
            "--mount",
            "type=bind,source="
            + str(ROOT / ".local/secrets/catalog-delete-worker-password")
            + ",target=/app/.local/secrets/catalog-delete-worker-password,readonly",
        ]
        for key, value in {
            "CATALOG_HOST": "postgres",
            "CATALOG_PORT": "5432",
            "CATALOG_DB": self.settings.database,
            "DELETE_TEMPORAL_ADDRESS": "idp-temporal-" + self.j["fixture_id"] + ":7233",
            "DELETE_TEMPORAL_NAMESPACE": self.namespace,
            "DELETE_TASK_QUEUE": queue,
        }.items():
            args += ["-e", key + "=" + value]
        self.docker(args + [image["image_id"]], "start-replacement")
        return name


async def check():
    failed = json.loads(original.REPORT.read_text())
    journal = json.loads(original.JOURNAL.read_text())
    guard(failed, journal)
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    checksums = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in sorted(set(INPUTS))}
    for name, h in checksums.items():
        if (
            hashlib.sha256(
                subprocess.check_output(["git", "show", source + ":" + name], cwd=ROOT)
            ).hexdigest()
            != h
        ):
            raise RuntimeError("commit_deletion_recovery_inputs_first")
    image = json.loads((ROOT / ".local/cloud/delete-worker-image.json").read_text())
    relative = Path(image["receipt_file"])
    if (
        image["input_checksums"] != delete_worker_image.inputs()
        or not image["success"]
        or not all(image["checks"].values())
        or relative.is_absolute()
        or ".." in relative.parts
        or relative.parent != Path("evidence/service-deletions/worker-images")
        or json.loads((ROOT / relative).read_text())
        != {k: v for k, v in image.items() if k != "receipt_file"}
    ):
        raise RuntimeError("deletion_recovery_worker_image_mismatch")
    session = Recovery(failed, journal)
    row, activation, first, prior, fault = session.checkpoint(image)
    client = await Client.connect("127.0.0.1:" + str(journal["port"]), namespace=session.namespace)
    handle = client.get_workflow_handle(row["workflow_id"], run_id=row["workflow_run_id"])
    description = await handle.describe()
    expected = {
        "operation_id": session.op,
        "generation": 2,
        "catalog": session.settings.database,
        "protocol": "service-delete-aws-v1",
    }
    if (
        description.status != WorkflowExecutionStatus.RUNNING
        or description.workflow_type != "AwsServiceDeleteWorkflowV1"
        or description.run_id != row["workflow_run_id"]
        or await description.memo() != expected
    ):
        raise RuntimeError("original_deletion_workflow_binding_changed")
    clocks = []
    for _ in range(3):
        db = session.query("SELECT clock_timestamp() AS at")["at"]
        host = datetime.now(UTC)
        delta = (host - db).total_seconds()
        if abs(delta) > 2:
            raise RuntimeError("deletion_recovery_clock_readback_mismatch")
        clocks.append(
            {"host_at": host.isoformat(), "database_at": db.isoformat(), "host_minus_database_seconds": delta}
        )
    report = {
        "classification": "Actual original local deletion-run continuation and worker recovery; all external removal/absence remains synthetic",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": journal["fixture_id"],
        "service_id": session.sid,
        "operation_id": session.op,
        "prior_operation_id": journal["prior_operation_id"],
        "workflow_run_id": row["workflow_run_id"],
        "generation": 2,
        "started_at": datetime.now(UTC).isoformat(),
        "expected_checks": 15,
        "checks": {},
        "success": False,
        "original_failed_report_sha256": hashlib.sha256(original.REPORT.read_bytes()).hexdigest(),
        "original_failed_report_source": failed["source_commit"],
        "original_failure_trace_sha256": hashlib.sha256((session.d / "failure.log").read_bytes()).hexdigest(),
        "clock_readbacks_before_continuation": clocks,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "limits": failed["limits"],
        "historical_freshness_refusal_cause": "The initial admission returned STALE_DELETE_PROOF. Its database clock at admission was not independently recorded; later synchronized readbacks do not establish the historic cause.",
    }

    def require(k, v):
        report["checks"][k] = bool(v)
        if not v:
            raise RuntimeError(k)

    require("original_failure_and_same_running_checkpoint_verified", True)
    require("source_and_existing_worker_inputs_committed", True)
    require("original_owned_runtime_and_profile_verified", True)
    require("original_workflow_memo_run_verified", True)
    require("current_clock_samples_within_two_seconds", True)
    journal.update(recovery_attempted=True, recovery_source_commit=source)
    session.save()
    try:
        action = session.query(
            "SELECT catalog.reserve_delete_step(%s,%s,%s) AS value",
            (session.op, STEPS[0], activation["plan_sha256"]),
        )["value"]
        require("first_original_action_reused", action == first)
        timer = time.monotonic()
        report["fresh_proof_sequence_started_at"] = datetime.now(UTC).isoformat()
        observations = []
        with ConnectionPool(session.settings.conninfo("delete_verifier")) as pool:
            observer = DeleteVerifier(pool)
            for step in STEPS:
                action = session.query(
                    "SELECT catalog.reserve_delete_step(%s,%s,%s) AS value",
                    (session.op, step, activation["plan_sha256"]),
                )["value"]
                snapshot = {
                    "classification": "Fresh synthetic external postcondition; no resource removed",
                    "step": step,
                    "action_id": action["id"],
                    "plan_sha256": activation["plan_sha256"],
                    "checks": dict.fromkeys(CHECKS[step], True),
                }
                p = session.d / (step + "-recovery-synthetic.json")
                original.write_private(p, snapshot)
                proof = {
                    "evidence_mode": "synthetic",
                    "observed_at": datetime.now(UTC).isoformat(),
                    "snapshot_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "checks": snapshot["checks"],
                }
                observations.append(
                    observer.admit(session.op, action["id"], activation["plan_sha256"], proof)
                )
            notice = observer.notices(session.namespace)[0]
            p = session.d / "absence-refresh-recovery-synthetic.json"
            snapshot = {
                "classification": "New final synthetic inventory; no removal repeated",
                "action_id": action["id"],
                "plan_sha256": activation["plan_sha256"],
                "checks": dict.fromkeys(CHECKS[STEPS[-1]], True),
            }
            original.write_private(p, snapshot)
            refreshed = observer.admit(
                session.op,
                action["id"],
                activation["plan_sha256"],
                {
                    "evidence_mode": "synthetic",
                    "observed_at": datetime.now(UTC).isoformat(),
                    "snapshot_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "checks": snapshot["checks"],
                },
            )
            observations.append(refreshed)
            require(
                "seven_steps_two_final_inventories_without_repeated_actions",
                len(observations) == 8
                and session.query("SELECT count(*) AS n FROM catalog.delete_actions")["n"] == 7,
            )
            require(
                "old_notice_ack_cannot_hide_refreshed_inventory",
                observer.notices(session.namespace, notice["observation_id"]) == {"acknowledged": False}
                and observer.notices(session.namespace)[0]["observation_id"] == refreshed["id"],
            )

            async def lose_ack(_):
                raise InterruptedError("controlled_deletion_notification_ack_interruption")

            try:
                await notify_deletions(
                    observer, client, session.settings.database, session.namespace, lose_ack
                )
            except InterruptedError:
                require(
                    "notification_ack_fault_retains_original_notice",
                    len(observer.notices(session.namespace)) == 1,
                )
            else:
                raise RuntimeError("deletion_recovery_ack_fault_not_reached")
        success = await original.eventually(
            lambda: session.query(
                "SELECT * FROM catalog.operations WHERE id=%s AND state='succeeded'", (session.op,)
            )
        )
        await original.eventually(lambda: session.inspect(fault)["State"]["Status"] == "exited")
        inspected = session.inspect(fault)
        original.write_private(session.d / "fault-container.json", inspected)
        require(
            "actual_worker_exit_after_original_tombstone_commit",
            inspected["State"]["ExitCode"] == 47
            and (await handle.describe()).status == WorkflowExecutionStatus.RUNNING,
        )
        started = time.monotonic()
        replacement = session.start_replacement(image, activation["task_queue"])
        result = await asyncio.wait_for(handle.result(), timeout=80)
        report["replacement_launch_through_original_result_seconds"] = time.monotonic() - started
        report["fresh_proof_sequence_through_original_result_seconds"] = time.monotonic() - timer
        replaced = session.inspect(replacement)
        original.write_private(session.d / "replacement-container.json", replaced)
        require(
            "same_image_original_run_and_committed_result_recovered",
            result == success["result"]
            and result["deletion_observation_id"] == refreshed["id"]
            and result["evidence_mode"] == "synthetic"
            and replaced["Image"] == inspected["Image"] == image["image_id"],
        )
        journal["workflow_result_observed"] = True
        session.save()
        before = await handle.fetch_history()
        signals = sum(e.HasField("workflow_execution_signaled_event_attributes") for e in before.events)
        with ConnectionPool(session.settings.conninfo("delete_verifier")) as pool:
            delivered = await notify_deletions(
                DeleteVerifier(pool), client, session.settings.database, session.namespace
            )
        history = await handle.fetch_history()
        require(
            "closed_original_run_ack_adds_no_signal",
            delivered == 1
            and signals
            == sum(e.HasField("workflow_execution_signaled_event_attributes") for e in history.events),
        )
        await Replayer(workflows=[AwsServiceDeleteWorkflowV1]).replay_workflow(history)
        p = session.d / "completed-history.json"
        p.write_text(history.to_json())
        p.chmod(0o600)
        names = [
            e.activity_task_scheduled_event_attributes.activity_type.name
            for e in history.events
            if e.HasField("activity_task_scheduled_event_attributes")
        ]
        require(
            "actual_history_replays_only_deletion_completion_activities",
            set(names) == {"begin_aws_deletion_v1", "wait_for_aws_deletion_v1", "complete_aws_deletion_v1"},
        )
        journal["history_exported_and_replayed"] = True
        session.save()
        require(
            "original_prior_and_runner_rows_unchanged",
            session.query(
                "SELECT to_jsonb(o) AS value FROM catalog.operations o WHERE id=%s",
                (journal["prior_operation_id"],),
            )["value"]
            == prior["operation"]
            and session.query("SELECT to_jsonb(r) AS value FROM catalog.runner_selections r")["value"]
            == prior["runner"],
        )
        original.write_private(
            session.d / "completed-catalog.json",
            {
                "operations": session.query(
                    "SELECT jsonb_agg(to_jsonb(o)) AS value FROM catalog.operations o"
                )["value"],
                "execution": activation,
                "actions": session.query(
                    "SELECT jsonb_agg(to_jsonb(a) ORDER BY ordinal) AS value FROM catalog.delete_actions a"
                )["value"],
                "observations": observations,
                "result": result,
                "runner": prior["runner"],
            },
        )
        report.update(
            result_summary=result,
            plan_sha256=activation["plan_sha256"],
            verified_steps=list(STEPS),
            final_inventory_observations=2,
            history_events=len(history.events),
            scheduled_activities=names,
            history_replays=True,
            same_worker_image=True,
            accepted_through_catalog_result_seconds=(
                success["finished_at"] - success["accepted_at"]
            ).total_seconds(),
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        p = session.d / "recovery-failure.log"
        p.write_text(traceback.format_exc())
        p.chmod(0o600)
    finally:
        if journal.get("history_exported_and_replayed"):
            try:
                for name in reversed(journal["containers"]):
                    actual = session.inspect(name)
                    if actual["Config"]["Labels"].get("Fixture") != journal["fixture_id"]:
                        raise RuntimeError("deletion_recovery_cleanup_owner_changed")
                    session.docker(["logs", name], "retained-logs-" + name)
                    session.docker(["rm", "-f", name], "remove-" + name)
                with psycopg.connect(Settings.load(ROOT).conninfo("admin"), autocommit=True) as c:
                    c.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                            sql.Identifier(session.settings.database)
                        )
                    )
                    absent = (
                        c.execute(
                            "SELECT 1 FROM pg_database WHERE datname=%s", (session.settings.database,)
                        ).fetchone()
                        is None
                    )
                journal["completed"] = absent
                require("owned_local_fixture_removed_after_reconciliation", absent)
            except Exception as error:
                report["cleanup_failure_type"] = type(error).__name__
                p = session.d / "recovery-cleanup-failure.log"
                p.write_text(traceback.format_exc())
                p.chmod(0o600)
        else:
            report["retained_for_original_run_reconciliation"] = True
        session.save()
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            len(report["checks"]) == report["expected_checks"]
            and all(report["checks"].values())
            and "failure_type" not in report
            and "cleanup_failure_type" not in report
        )
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    show()
    return report["success"]


def show():
    report = json.loads(REPORT.read_text())
    summary = {k: v for k, v in report.items() if k not in {"input_checksums", "checks"}}
    summary["passing_checks"] = str(sum(report["checks"].values())) + "/" + str(report["expected_checks"])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "show"])
    args = parser.parse_args()
    if args.action == "show":
        show()
    else:
        raise SystemExit(0 if asyncio.run(check()) else 1)
