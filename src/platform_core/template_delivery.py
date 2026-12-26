"""Create or remove any service that comes from a Terraform template.

The developer asks in the portal. The operator reads the plan and applies exactly that plan. Afterwards
Terraform plans once more. If it finds nothing left to do, reality matches the request, whatever kind of
service it is. Only then does the catalog say that the request is done.
"""

import hashlib
import json
import subprocess
from datetime import UTC, datetime, timedelta

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, run, write_private
from platform_core.cloud_foundation import committed, serialized, state_snapshot
from platform_core.local_environment import select_profile
from platform_core.operator_process import no_unresolved_writer
from platform_core.operator_terraform import (
    admitted_apply,
    catalog_identity,
    environment,
    operator,
    operator_catalog,
    public,
    validate_selection,
)
from platform_core.portal_requests import needs_a_look
from platform_core.runner_contract import Rejected, digest
from platform_core.state_handoff import close_interrupted
from platform_core.templates import load_templates, shown_outputs, validate_template_plan

SOURCES = (
    "src/platform_core/templates.py",
    "src/platform_core/template_delivery.py",
    "src/platform_core/operator_terraform.py",
    "src/platform_core/operator_process.py",
    "src/platform_core/operator_admission.py",
    "src/platform_core/state_handoff.py",
    "src/platform_core/cloud_bootstrap.py",
    "src/platform_core/cloud_foundation.py",
    "src/platform_core/runner_contract.py",
    "src/platform_core/config.py",
    "migrations/versions/catalog_service_templates.py",
    "scripts/template_service.py",
)
RECOVERY = ROOT.parent / ".private-recovery"
# AWS keeps a list of everything that carries a tag. It is slow to forget these.
SLOW = (":instance/", ":volume/", ":security-group-rule/")
REQUEST = """
    SELECT o.id::text AS operation_id, o.service_id::text, o.kind, o.state, o.generation, o.accepted_at,
           t.slug AS team, s.name, s.template,
           (SELECT c.request->'inputs' FROM catalog.operations c
            WHERE c.service_id = s.id AND c.kind = 'create') AS inputs
    FROM catalog.operations o
    JOIN catalog.services s ON s.id = o.service_id AND s.generation = o.generation
    JOIN catalog.teams t ON t.id = o.team_id
    JOIN catalog.outbox b ON b.operation_id = o.id AND b.workflow_type = 'TerraformServiceV1'
"""


class StillFull(Rejected):
    """The owner has files in there. Nothing was removed, and the same request goes on when it is empty."""


def owner_pool():
    settings = operator_catalog()
    return settings, ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1, open=True)


def waiting(pool):
    """Every request that needs an operator, oldest first."""
    with pool.connection() as c, c.cursor(row_factory=dict_row) as rows:
        return rows.execute(
            REQUEST + "WHERE o.state IN ('accepted','running') ORDER BY o.accepted_at"
        ).fetchall()


def request_for(pool, service_id):
    with pool.connection() as c, c.cursor(row_factory=dict_row) as rows:
        request = rows.execute(REQUEST + "WHERE s.id = %s", (service_id,)).fetchone()
    if request is None:
        raise Rejected("this_service_has_no_terraform_request")
    return request


class Work:
    """Everything that belongs to one request: its template, its settings and its private folder."""

    def __init__(self, request):
        self.request = request
        self.service_id = request["service_id"]
        self.mode = request["kind"]
        self.template = load_templates(ROOT).get(request["template"])
        if self.template is None:
            raise Rejected("this_version_has_no_such_template")
        self.folder = str(self.template.folder.relative_to(ROOT))
        foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
        self.variables = {
            "account_id": foundation["account_id"],
            "service_id": self.service_id,
            **(request["inputs"] or {}),
        }
        self.backend = {
            "bucket": foundation["state_bucket_name"],
            "key": f"services/{self.service_id}/terraform.tfstate",
            "region": "us-east-1",
            "encrypt": True,
            "use_lockfile": True,
            "workspace_key_prefix": f"workspace-discovery/services/{self.service_id}",
            "allowed_account_ids": [foundation["account_id"]],
        }
        self.directory = PRIVATE / "operator/template" / self.service_id
        self.recovery = RECOVERY / "operator/template" / self.service_id
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.prefix = ["terraform", "-chdir=" + self.folder]
        self.env = environment(self.directory)

    def checksums(self):
        files = [ROOT / name for name in SOURCES]
        files += [self.template.folder / name for name in ("template.json", "main.tf", ".terraform.lock.hcl")]
        return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}

    def selection(self):
        return digest({"variables": self.variables, "backend": self.backend})

    def terraform(self, arguments, name, allowed=(0,)):
        return run(self.prefix + arguments, env=self.env, name=name, allowed=allowed)

    def shown(self):
        """What the saved plan would do."""
        saved = str(self.directory / "selected.tfplan")
        return json.loads(self.terraform(["show", "-json", saved], "template-plan-inspection"))

    def prepare(self):
        write_private(self.directory / "variables.json", self.variables)
        write_private(self.directory / "backend.json", self.backend)
        self.terraform(
            [
                "init",
                "-reconfigure",
                "-input=false",
                "-lockfile=readonly",
                "-no-color",
                "-backend-config=" + str(self.directory / "backend.json"),
            ],
            "template-init",
        )
        actual = json.loads((self.directory / "data/terraform.tfstate").read_text())["backend"]["config"]
        if any(actual.get(key) != value for key, value in self.backend.items()):
            raise Rejected("template_backend_mismatch")


def full(removal):
    """Whether a bucket in this plan still holds a file, or an earlier version of one.

    Terraform would find out as well, but last. By then the rules that protect the files are gone.
    """
    for row in removal["resource_changes"]:
        if row["address"].startswith("aws_s3_bucket.") and row["change"]["actions"] == ["delete"]:
            bucket = row["change"]["before"]["bucket"]
            query = ["s3api", "list-object-versions", "--bucket", bucket, "--max-items", "1"]
            found = aws(query, name="template-files")
            if found.get("Versions") or found.get("DeleteMarkers"):
                return True
    return False


def ask_if_empty(work, removal):
    """Before anything is removed. The portal shows why a removal waits, and forgets it when it goes on."""
    waits = full(removal)
    _, pool = owner_pool()
    with pool, pool.connection() as c:
        c.execute(
            "UPDATE catalog.outbox SET last_error_code=%s WHERE operation_id=%s",
            ("STILL_HOLDS_FILES" if waits else None, work.request["operation_id"]),
        )
        if waits:
            # A removal that had begun before is not at work any more. One that had not just goes on waiting.
            c.execute(
                "UPDATE catalog.operations SET execution_step='reconciliation_required' "
                "WHERE id=%s AND state='running'",
                (work.request["operation_id"],),
            )
    if waits:
        raise StillFull("the_bucket_still_holds_files_empty_it_first")


@serialized
def plan(service_id):
    """Write a plan for the open request and show what it would do. Nothing is created or removed."""
    select_profile(ROOT)
    settings, pool = owner_pool()
    with pool:
        catalog = catalog_identity(pool, settings)
        work = Work(request_for(pool, service_id))
        if work.request["state"] not in {"accepted", "running"}:
            raise Rejected("this_request_is_already_finished")
        # An earlier run that nobody watched to its end is closed here, unless it is still working.
        close_interrupted(pool, work.backend, None, lambda profile: work.directory)
    no_unresolved_writer(work.directory)
    snapshot = work.checksums()
    revision = committed(snapshot)
    actor = operator(work.variables["account_id"])
    work.prepare()
    started = datetime.now(UTC)
    saved = work.directory / "selected.tfplan"
    work.terraform(
        [
            "plan",
            "-input=false",
            "-no-color",
            "-lock-timeout=5s",
            "-var-file=" + str(work.directory / "variables.json"),
            "-out=" + str(saved),
        ]
        + (["-destroy"] if work.mode == "delete" else []),
        "template-plan",
    )
    saved.chmod(0o600)
    raw = work.shown()
    changes = validate_template_plan(raw, work.template, work.variables, work.mode)
    if work.mode == "delete":
        ask_if_empty(work, raw)
    if snapshot != work.checksums():
        raise Rejected("template_source_changed_during_plan")
    record = {
        "profile": "template",
        "service_id": service_id,
        "operation_id": work.request["operation_id"],
        "mode": work.mode,
        "planned_at": started.isoformat(),
        "review_before": (started + timedelta(minutes=30)).isoformat(),
        "source_commit": revision,
        "admission_catalog": catalog,
        "input_checksums": snapshot,
        "selection_sha256": work.selection(),
        "plan_sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
        "account_id": actor["Account"],
        "operator_arn": actor["Arn"],
        "operator_id": actor["UserId"],
        "changes": changes,
    }
    write_private(work.directory / "review.json", record)
    return {
        "service": f"{work.request['team']}/{work.request['name']}",
        "template": work.template.title,
        "settings": work.request["inputs"] or {},
        "cost": work.template.cost,
        "dollars_a_month": work.template.price(work.request["inputs"] or {}),
        **({"removal": work.template.removal} if work.mode == "delete" else {}),
        **public(record),
    }


@serialized
def apply(service_id, checksum):
    """Apply exactly the plan that was read, check the result and tell the catalog.

    Running it again after it has finished is safe. What is already done is only checked again.
    """
    select_profile(ROOT)
    settings, pool = owner_pool()
    with pool:
        work = Work(request_for(pool, service_id))
        record = json.loads((work.directory / "review.json").read_text())
        raw = (work.directory / "selected.tfplan").read_bytes()
        if (
            record["service_id"] != service_id
            or record["operation_id"] != work.request["operation_id"]
            or record["admission_catalog"] != catalog_identity(pool, settings)
        ):
            raise Rejected("this_plan_belongs_to_another_request")
        if checksum != record["plan_sha256"]:
            raise Rejected("use_the_checksum_of_the_plan_you_read")
        try:
            no_unresolved_writer(work.directory)
        except Rejected:
            raise Rejected("an_earlier_run_was_interrupted_plan_again") from None
        last = work.directory / "last-result.json"
        done = json.loads(last.read_text()) if last.exists() else {}
        if not (done.get("success") and done.get("plan_sha256") == checksum):
            snapshot = work.checksums()
            committed(snapshot)
            validate_selection(
                record,
                checksum=hashlib.sha256(raw).hexdigest(),
                selection_hash=work.selection(),
                snapshot=snapshot,
                actor=operator(work.variables["account_id"]),
                mode=work.mode,
                now=datetime.now(UTC),
            )
            if work.mode == "delete":
                # Something may have been put in since the plan was read.
                ask_if_empty(work, work.shown())
            with pool.connection() as c:
                c.execute(
                    "SELECT catalog.begin_terraform(%s,%s,%s,%s)",
                    (record["operation_id"], work.template.digest(), checksum, record["source_commit"]),
                )
            report = admitted_apply(
                "template",
                service_id,
                work.directory,
                work.recovery,
                record,
                work.backend,
                pool,
                folder=work.folder,
            )
            if not report["success"]:
                needs_a_look(pool, record["operation_id"])
                raise Rejected("terraform_stopped_read_its_private_log_and_plan_again")
        result = observe(work)
        with pool.connection() as c:
            saved = c.execute(
                "SELECT catalog.finish_terraform(%s,%s,%s)",
                (record["operation_id"], checksum, Jsonb(result)),
            ).fetchone()[0]
    return {"service": f"{work.request['team']}/{work.request['name']}", **result, "recorded": bool(saved)}


def observe(work):
    """Look at what is really there. The answer does not come from the apply itself."""
    state = state_snapshot(work.backend, work.directory, "observed")
    count = state["tracked_resource_count"]
    if work.mode == "delete":
        if count:
            raise Rejected("resources_are_still_in_the_state")
        if leftovers := still_listed(work.service_id):
            raise Rejected("aws_still_lists_" + "_".join(sorted(leftovers)))
        return {"status": "absent", "resources": 0, "outputs": []}
    if count != len(work.template.creates):
        raise Rejected("some_resources_are_missing")
    differences = subprocess.run(
        work.prefix
        + [
            "plan",
            "-detailed-exitcode",
            "-input=false",
            "-no-color",
            "-lock-timeout=5s",
            "-var-file=" + str(work.directory / "variables.json"),
        ],
        cwd=ROOT,
        env=work.env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    write_private(work.directory / "comparison.log", differences.stdout + differences.stderr)
    if differences.returncode == 2:
        raise Rejected("reality_differs_from_the_request")
    if differences.returncode:
        raise RuntimeError("The comparison did not finish. Read comparison.log in the private folder.")
    outputs = json.loads(work.terraform(["output", "-json"], "template-outputs"))
    return {"status": "verified", "resources": count, "outputs": shown_outputs(work.template, outputs)}


def still_listed(service_id):
    """Ask AWS for everything that carries this service's tag, in one call for all kinds of services."""
    found = aws(
        ["resourcegroupstaggingapi", "get-resources", "--tag-filters", f"Key=ServiceId,Values={service_id}"],
        name="template-leftovers",
    )["ResourceTagMappingList"]
    arns = {row["ResourceARN"] for row in found}
    slow = {arn for arn in arns if any(kind in arn for kind in SLOW)}
    if slow:
        # EC2 itself knows which of them still exist.
        mine = ["--filters", f"Name=tag:ServiceId,Values={service_id}"]
        machines = aws(["ec2", "describe-instances", *mine], name="template-machines")["Reservations"]
        disks = aws(["ec2", "describe-volumes", *mine], name="template-disks")["Volumes"]
        rules = aws(["ec2", "describe-security-group-rules", *mine], name="template-rules")
        existing = {
            *(disk["VolumeId"] for disk in disks),
            *(rule["SecurityGroupRuleId"] for rule in rules["SecurityGroupRules"]),
            *(
                machine["InstanceId"]
                for reservation in machines
                for machine in reservation["Instances"]
                if machine["State"]["Name"] != "terminated"
            ),
        }
        arns -= {arn for arn in slow if arn.rsplit("/", 1)[1] not in existing}
    # The last database snapshot stays on purpose.
    return {arn.split(":")[2] for arn in arns if ":snapshot:" not in arn}


def refuse(service_id, reason):
    """Close a request that nobody will carry out. Only possible while nothing was started."""
    _, pool = owner_pool()
    with pool:
        request = request_for(pool, service_id)
        with pool.connection() as c:
            return c.execute(
                "SELECT catalog.refuse_terraform(%s,%s)", (request["operation_id"], reason)
            ).fetchone()[0]
