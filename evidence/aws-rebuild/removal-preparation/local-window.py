"""Execute only the separately approved local window; never change AWS resources."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aws_release_check as release_module
import psycopg
from delete_worker_image import inputs
from new_selection_reviewed import RetainedWriterSelection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from temporalio.client import Client, WorkflowExecutionStatus

from platform_core.cloud_bootstrap import ROOT
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.publication_fence import durable_save
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_config import WorkflowSettings
from platform_core.workflow_models import execution_protocol
from platform_core.writer_operator import WriterOperatorCatalog
from platform_dispatcher.main import Dispatcher

P = Path(os.environ["IDP_LOCAL_WRITER_PROPOSAL"])


def load(n):
    return json.loads((P / n).read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docker(args):
    r = subprocess.run(["docker", *args], capture_output=True, timeout=40)
    if r.returncode:
        raise RuntimeError("local_docker_action_unresolved")
    return r.stdout


def preflight():
    proposal, summary, profile = (
        load("activation-proposal.json"),
        load("preparation-result.json"),
        load("activation-window.json"),
    )
    assert digest(P / "activation-proposal.json") == summary["proposal_sha256"] == profile["proposal_sha256"]
    selection = RetainedWriterSelection(ROOT)
    assert (
        selection.scope == profile["selection_scope_sha256"] == proposal["selection_scope_sha256"]
        and selection.expected == proposal["expected"]
    )
    settings = release_module.retained_catalog_settings(
        Settings.load(ROOT),
        json.loads((ROOT / ".local/cloud/aws-release-fixture.json").read_text()),
        "platform_catalog",
    )
    assert settings.host == "127.0.0.1"
    with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
        c.execute("SET TRANSACTION READ ONLY")
        assert (
            c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()["version_num"]
            == CATALOG_REVISION
        )
        state = c.execute(
            "SELECT generation,desired_state FROM catalog.services WHERE id=%s",
            (selection.expected["service_id"],),
        ).fetchone()
        assert state == {"generation": 2, "desired_state": "present"}
        prior = c.execute(
            "SELECT id::text,workflow_id,workflow_run_id,workflow_namespace,state FROM catalog.operations WHERE id=%s",
            (selection.expected["previous_operation_id"],),
        ).fetchone()
        assert prior["state"] == "succeeded" and prior["workflow_namespace"] == profile["namespace"]
        for signature, expected in proposal["function_sha256"].items():
            assert (
                c.execute(
                    "SELECT encode(sha256(convert_to(pg_get_functiondef(%s::regprocedure),'UTF8')),'hex') digest",
                    (signature,),
                ).fetchone()["digest"]
                == expected
            )
        plan_hash = c.execute(
            "SELECT encode(sha256(convert_to(%s::jsonb::text,'UTF8')),'hex') digest",
            (json.dumps(proposal["plan"]),),
        ).fetchone()["digest"]
        assert plan_hash == profile["plan_sha256"]
        assert (
            c.execute(
                "SELECT count(*) n FROM catalog.delete_executions WHERE service_id=%s",
                (selection.expected["service_id"],),
            ).fetchone()["n"]
            == 0
        )
    assert (
        digest(Path(profile["catalog_backup_directory"]) / "catalog.dump")
        == profile["catalog_backup"]["sha256"]
    )
    assert digest(Path(profile["backup_directory"]) / "temporal.sqlite") == profile["temporal_backup_sha256"]
    image = json.loads((ROOT / ".local/cloud/delete-worker-image.json").read_text())
    assert (
        image["image_id"] == profile["worker_image"]
        and image["input_checksums"] == inputs()
        and all(image["checks"].values())
        and len(image["checks"]) == 8
    )
    actual = json.loads(docker(["image", "inspect", profile["worker_image"]]))[0]
    assert actual["Id"] == profile["worker_image"] and actual["Config"]["User"] == "10000:10000"
    original = load("original-runtime-inspect.json")["temporal"]
    server = json.loads(docker(["inspect", profile["temporal_id"]]))[0]
    assert (
        server["Id"] == original["Id"]
        and server["Image"] == profile["temporal_image"]
        and server["Mounts"] == original["Mounts"]
        and server["State"]["Status"] in {"exited", "running"}
    )
    assert (
        profile["worker_command_sha256"]
        == hashlib.sha256(
            json.dumps(profile["worker_command"], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    )
    name = "idp-delete-new-" + selection.expected["service_id"].replace("-", "")[:12]
    assert profile["worker_name"] == name and profile["queue"] == "delete-" + selection.expected[
        "service_id"
    ].replace("-", "")
    release = json.loads((ROOT / ".local/cloud/aws-release-fixture.json").read_text())
    expected_temporal = release["completion_runtime"]["containers"][0]
    assert server["Name"].lstrip("/") == expected_temporal
    secret = ROOT / ".local/secrets/catalog-delete-worker-password"
    info = secret.lstat()
    assert (
        secret.resolve() == secret
        and info.st_uid == os.getuid()
        and info.st_nlink == 1
        and info.st_mode & 0o777 == 0o600
    )
    expected_command = [
        "docker",
        "run",
        "-d",
        "--pull=never",
        "--name",
        name,
        "--network",
        profile["docker_network"],
        "--label",
        "idp.local/original-delete=" + profile["plan_sha256"],
        "--restart=no",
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
        + str(secret)
        + ",target=/app/.local/secrets/catalog-delete-worker-password,readonly",
    ]
    values = {
        "CATALOG_HOST": "postgres",
        "CATALOG_PORT": "5432",
        "CATALOG_DB": settings.database,
        "DELETE_TEMPORAL_ADDRESS": expected_temporal + ":7233",
        "DELETE_TEMPORAL_NAMESPACE": profile["namespace"],
        "DELETE_TASK_QUEUE": profile["queue"],
    }
    for key, value in values.items():
        expected_command += ["-e", key + "=" + value]
    expected_command += [profile["worker_image"]]
    command = profile["worker_command"]
    assert command == expected_command
    assert (
        command[command.index("--name") + 1] == profile["worker_name"]
        and command[command.index("--network") + 1] == profile["docker_network"]
    )
    assert (
        "--read-only" in command
        and "--cap-drop=ALL" in command
        and "--security-opt=no-new-privileges" in command
        and "--restart=no" in command
    )
    assert all(
        not value.startswith(
            (
                "AWS_ACCESS_KEY_ID=",
                "AWS_SECRET_ACCESS_KEY=",
                "AWS_SESSION_TOKEN=",
                "AWS_PROFILE=",
                "KUBECONFIG=",
            )
        )
        for value in command
    )
    probe = subprocess.run(["docker", "inspect", profile["worker_name"]], capture_output=True, timeout=10)
    assert probe.returncode != 0
    assert (
        profile["docker_network"]
        == json.loads((ROOT / ".local/cloud/local-runtime.json").read_text())["docker_network"]
    )
    assert server["State"]["Running"], (
        "Original workflow server must remain running; no restart is authorized"
    )
    assert not (P / "activation-run.json").exists() and not (P / "activation-claim.json").exists()
    return proposal, profile, selection, settings, prior, server


async def execute(approved):
    proposal, profile, selection, settings, prior, server = preflight()
    assert approved == profile["plan_sha256"]
    state = {
        "started_at": datetime.now(UTC).isoformat(),
        "stage": "approved_local_window",
        "plan_sha256": approved,
        "cloud_changes": 0,
        "aws_teardown": False,
    }

    def save():
        durable_save(P / "activation-run.json", state)

    descriptor = os.open(P / "activation-claim.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as claim:
        json.dump({"plan_sha256": approved, "claimed_at": datetime.now(UTC).isoformat()}, claim)
        claim.flush()
        os.fsync(claim.fileno())
    save()
    try:
        assert server["State"]["Running"]
        end = time.monotonic() + 30
        client = None
        while time.monotonic() < end:
            try:
                client = await asyncio.wait_for(
                    Client.connect(profile["temporal_address"], namespace=profile["namespace"]), timeout=4
                )
                break
            except Exception:
                await asyncio.sleep(0.5)
        assert client is not None
        description = await client.get_workflow_handle(
            prior["workflow_id"], run_id=prior["workflow_run_id"]
        ).describe(rpc_timeout=timedelta(seconds=3))
        memo = await description.memo()
        assert (
            description.run_id == prior["workflow_run_id"]
            and description.status == WorkflowExecutionStatus.COMPLETED
            and description.workflow_type == "AwsServiceReleaseWorkflowV1"
        )
        assert memo == {
            "operation_id": prior["id"],
            "generation": 2,
            "catalog": settings.database,
            "protocol": execution_protocol("AwsServiceReleaseWorkflowV1"),
        }
        state["original_release_history_verified"] = True
        state["stage"] = "local_intent_transaction_dispatched"
        save()
        with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
            accepted = c.execute(
                "SELECT catalog.accept_service_change(%s,%s,%s,%s,%s,%s,%s) value",
                (
                    proposal["service"]["issuer"],
                    proposal["service"]["subject"],
                    selection.expected["service_id"],
                    proposal["request_key"],
                    "delete",
                    2,
                    None,
                ),
            ).fetchone()["value"]
            assert (
                accepted["generation"] == 3
                and accepted["kind"] == "delete"
                and accepted["service_id"] == selection.expected["service_id"]
                and accepted["dispatch_state"] == "held"
                and not accepted["replayed"]
            )
            activated = c.execute(
                "SELECT catalog.activate_deletion(%s,%s::jsonb) value",
                (accepted["operation_id"], json.dumps(proposal["plan"])),
            ).fetchone()["value"]
            assert (
                activated["plan_sha256"] == approved
                and activated["workflow_namespace"] == profile["namespace"]
                and activated["task_queue"] == profile["queue"]
            )
        state["accepted"] = accepted
        state["stage"] = "local_intent_committed_worker_start_dispatched"
        save()
        result = subprocess.run(profile["worker_command"], capture_output=True, timeout=40)
        assert result.returncode == 0
        worker = result.stdout.decode().strip()
        assert len(worker) == 64 and set(worker) <= set("0123456789abcdef")
        observed = json.loads(docker(["inspect", worker]))[0]
        assert (
            observed["Image"] == profile["worker_image"]
            and observed["Config"]["Labels"]["idp.local/original-delete"] == approved
        )
        state["worker_id"] = worker
        state["stage"] = "scoped_workflow_dispatch"
        save()

        class ExactCatalog(WorkflowCatalog):
            def claim(self, *args):
                with self.pool.connection() as connection:
                    message = connection.execute(
                        "SELECT catalog.claim_delivery(%s, %s, %s, %s)", args
                    ).fetchone()[0]
                    assert (
                        message is None
                        or message["operation_id"] == accepted["operation_id"]
                        and message["service_id"] == selection.expected["service_id"]
                    )
                    return message

        with ConnectionPool(settings.conninfo("dispatcher"), min_size=1, max_size=1) as pool:
            catalog = ExactCatalog(pool)
            catalog.check_revision(CATALOG_REVISION)
            dispatcher = Dispatcher(
                catalog,
                client,
                WorkflowSettings(profile["temporal_address"], profile["namespace"], profile["queue"], 15),
                settings.database,
            )
            assert await dispatcher.deliver_once()
        with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
            catalog = WriterOperatorCatalog(pool, selection.expected, check_selection=selection.current)
            end = time.monotonic() + 30
            while True:
                answer = catalog.inspect()
                if answer["status"] == "writer_action_required":
                    state["stage"] = "first_reservation_dispatched"
                    save()
                    with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as connection:
                        action = connection.execute(
                            "SELECT catalog.reserve_delete_step(%s,%s,%s) value",
                            (accepted["operation_id"], "writers_fenced", approved),
                        ).fetchone()["value"]
                        assert (
                            action["step"] == "writers_fenced"
                            and action["ordinal"] == 1
                            and action["operation_id"] == accepted["operation_id"]
                        )
                    state["returned_action"] = action
                    state["stage"] = "first_reservation_returned"
                    save()
                    answer = catalog.inspect()
                if answer["current_action_observed"]:
                    break
                assert time.monotonic() < end
                await asyncio.sleep(0.3)
            assert (
                answer["service_generation"] == 3
                and answer["desired_state"] == "absent"
                and answer["deletion_executions"] == 1
                and answer["reserved_actions"] == 1
            )
        state["stage"] = "waiting_at_original_writers_fenced_action"
        state["catalog"] = answer
        state["finished_at"] = datetime.now(UTC).isoformat()
        save()
        print(
            json.dumps(
                {
                    "stage": state["stage"],
                    "generation": 3,
                    "cloud_changes": 0,
                    "proofs_admitted": 0,
                    "shared_teardown": False,
                }
            )
        )
    except BaseException as error:
        state["stage"] = "stopped_for_original_state_reconciliation"
        state["exception_type"] = type(error).__name__
        state["stopped_at"] = datetime.now(UTC).isoformat()
        save()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--apply-reviewed-local-window")
    args = parser.parse_args()
    if args.check:
        a, b, c, d, e, f = preflight()
        result = {
            "checked_at": datetime.now(UTC).isoformat(),
            "plan_sha256": b["plan_sha256"],
            "original_temporal_state": f["State"]["Status"],
            "worker_verified": True,
            "backup_verified": True,
            "generation": 2,
            "catalog_writes": 0,
            "cloud_changes": 0,
            "approval_required": True,
            "controller_sha256": digest(Path(__file__)),
        }
        durable_save(P / "activation-controller-check.json", result)
        print(json.dumps(result))
    else:
        assert args.apply_reviewed_local_window
        asyncio.run(execute(args.apply_reviewed_local_window))
