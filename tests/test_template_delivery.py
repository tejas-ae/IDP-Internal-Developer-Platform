"""The operator's way through a template request: real catalog and launcher, simulated Terraform and AWS."""

import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.errors import RaiseException
from test_templates import plan_for

from platform_core import cloud_foundation as foundation
from platform_core import operator_process as process
from platform_core import operator_terraform as launcher
from platform_core import template_delivery as delivery
from platform_core.runner_contract import Rejected
from platform_core.templates import load_templates

pytestmark = pytest.mark.integration
ACCOUNT = "111122223333"
ACTOR = {"Account": ACCOUNT, "Arn": f"arn:aws:iam::{ACCOUNT}:user/operator", "UserId": "AIDA"}


class Cloud:
    """What Terraform and AWS answer. Tests change it to see how the operator command reacts."""

    def __init__(self, private):
        self.private = private
        self.mode = "create"
        self.tracked = 5
        self.difference = 0
        self.exit_code = 0
        self.children = []
        self.listed = []
        self.machine_state = "terminated"
        self.disks, self.rules = [], []
        self.service = None
        self.disk = 20
        self.template = "virtual-machine"
        # What a bucket holds, in the words of S3, and how often somebody asked.
        self.files, self.looks = {}, 0

    @property
    def applies(self):
        return len(self.children)

    def run(self, arguments, *, env, name, allowed=(0,)):
        step = arguments[2]
        assert env["AWS_PROFILE"] == "idp-test"
        assert arguments[:2] == ["terraform", "-chdir=templates/" + self.template]
        folder = self.private / "operator/template" / self.service
        if step == "init":
            (folder / "data").mkdir(exist_ok=True)
            backend = json.loads((folder / "backend.json").read_text())
            (folder / "data/terraform.tfstate").write_text(json.dumps({"backend": {"config": backend}}))
        elif step == "plan":
            assert ("-destroy" in arguments) == (self.mode == "delete")
            (folder / "selected.tfplan").write_text(uuid4().hex)
        elif step == "show":
            kind = load_templates(delivery.ROOT)[self.template]
            text = json.dumps(plan_for(kind, self.mode)[0])
            plan = json.loads(text.replace("f4f61d41-83c1-4a7f-a332-28bf685b0797", self.service))
            if "disk_gb" in plan["variables"]:
                plan["variables"]["disk_gb"]["value"] = self.disk
            for row in plan["resource_changes"]:
                if row["address"] == "aws_s3_bucket.files" and self.mode == "delete":
                    row["change"]["before"]["bucket"] = "idp-files"
            return json.dumps(plan)
        elif step == "output" and self.template == "storage-bucket":
            return json.dumps({"bucket": {"value": "idp-files", "sensitive": False}})
        elif step == "output":
            return json.dumps(
                {
                    "instance_id": {"value": "i-0123456789abcdef0", "sensitive": False},
                    "private_address": {"value": "10.42.16.9", "sensitive": False},
                }
            )
        return ""

    def compare(self, arguments, **_):
        assert "-detailed-exitcode" in arguments and "-out" not in " ".join(arguments)
        return SimpleNamespace(returncode=self.difference, stdout="", stderr="")

    def spawn(self, command, *, real=subprocess.Popen, **options):
        """A small program in the place of Terraform. Without an exit code it works until it is stopped."""
        assert command[:3] == ["terraform", "-chdir=templates/" + self.template, "apply"]
        assert command[-1].endswith(f"template/{self.service}/selected.tfplan")
        assert options["env"]["AWS_PROFILE"] == "idp-test"
        work = (
            "import time;time.sleep(60)" if self.exit_code is None else f"raise SystemExit({self.exit_code})"
        )
        self.children.append(real([sys.executable, "-c", work], **options))
        return self.children[-1]

    def aws(self, arguments, *, name):
        if arguments[0] == "s3api":
            assert arguments[1:4] == ["list-object-versions", "--bucket", "idp-files"]
            self.looks += 1
            return self.files
        if arguments[0] == "ec2":
            assert arguments[-1] == f"Name=tag:ServiceId,Values={self.service}"
            if arguments[1] == "describe-volumes":
                return {"Volumes": [{"VolumeId": disk} for disk in self.disks]}
            if arguments[1] == "describe-security-group-rules":
                return {"SecurityGroupRules": [{"SecurityGroupRuleId": rule} for rule in self.rules]}
            machine = {"InstanceId": "i-0123456789abcdef0", "State": {"Name": self.machine_state}}
            return {"Reservations": [{"Instances": [machine]}]}
        assert arguments[-1] == f"Key=ServiceId,Values={self.service}"
        return {"ResourceTagMappingList": [{"ResourceARN": arn} for arn in self.listed]}


@pytest.fixture
def cloud(tmp_path, monkeypatch, catalog_settings):
    private = tmp_path / "cloud"
    private.mkdir()
    selected = {"account_id": ACCOUNT, "state_bucket_name": "idp-state-abcdefghijkl"}
    (private / "foundation.tfvars.json").write_text(json.dumps(selected))
    fake = Cloud(private)
    monkeypatch.setattr(delivery, "PRIVATE", private)
    monkeypatch.setattr(delivery, "RECOVERY", tmp_path / "recovery")
    monkeypatch.setattr(foundation, "PRIVATE", private)
    monkeypatch.setattr(
        delivery, "select_profile", lambda root: monkeypatch.setenv("AWS_PROFILE", "idp-test")
    )
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setattr(delivery, "run", fake.run)
    monkeypatch.setattr(delivery, "aws", fake.aws)
    monkeypatch.setattr(launcher, "state_snapshot", lambda *_: {"state_present": False})
    monkeypatch.setattr(delivery, "operator", lambda account: ACTOR)
    monkeypatch.setattr(delivery, "committed", lambda snapshot: "d" * 40)
    monkeypatch.setattr(delivery, "operator_catalog", lambda: catalog_settings)
    monkeypatch.setattr(delivery, "subprocess", SimpleNamespace(run=fake.compare))
    monkeypatch.setattr(delivery, "state_snapshot", lambda *_: {"tracked_resource_count": fake.tracked})
    monkeypatch.setattr(process, "subprocess", SimpleNamespace(Popen=fake.spawn))
    yield fake
    for child in fake.children:
        child.kill()
        child.wait()


@pytest.fixture
def ask(client, headers, cloud):
    def request(**inputs):
        body = {
            "team": "demo-team",
            "name": "asked-" + uuid4().hex[:12],
            "template": cloud.template,
            "inputs": inputs,
        }
        accepted = client.post(
            "/v1/services", json=body, headers=headers | {"Idempotency-Key": uuid4().hex}
        ).json()
        cloud.service = accepted["service_id"]
        cloud.disk = inputs.get("disk_gb", 20)
        return accepted

    return request


@pytest.fixture
def state(client, headers):
    return lambda accepted: client.get(f"/v1/operations/{accepted['operation_id']}", headers=headers).json()


def stops(reason, call, *arguments):
    with pytest.raises(Rejected, match=reason):
        call(*arguments)


def test_from_the_request_to_the_recorded_machine(ask, state, cloud, client, headers):
    accepted = ask(disk_gb=50)
    service = accepted["service_id"]
    _, pool = delivery.owner_pool()
    with pool:
        assert service in {row["service_id"] for row in delivery.waiting(pool)}

    review = delivery.plan(service)
    assert review["settings"] == {"size": "t4g.small", "disk_gb": 50} and "$14" in review["cost"]
    assert {c["actions"][0] for c in review["changes"]} == {"create"} and len(review["changes"]) == 5
    assert not {"account_id", "operator_arn"} & set(review)
    assert state(accepted)["state"] == "accepted" and cloud.applies == 0

    stops("checksum", delivery.apply, service, "0" * 64)
    assert state(accepted)["state"] == "accepted" and cloud.applies == 0

    done = delivery.apply(service, review["plan_sha256"])
    assert done["status"] == "verified" and done["recorded"] and cloud.applies == 1
    assert state(accepted)["state"] == "succeeded"
    records = client.get(f"/v1/operations/{accepted['operation_id']}/evidence", headers=headers).json()
    assert {"Machine ID", "Private address"} <= {r["label"] for r in records["records"]}
    stops("already_finished", delivery.plan, service)


def test_a_difference_keeps_the_request_open_and_a_second_look_is_enough(ask, state, cloud):
    accepted = ask()
    checksum = delivery.plan(accepted["service_id"])["plan_sha256"]
    cloud.difference = 2
    stops("reality_differs", delivery.apply, accepted["service_id"], checksum)
    assert state(accepted)["state"] == "running"
    cloud.difference = 0
    assert delivery.apply(accepted["service_id"], checksum)["status"] == "verified"
    assert cloud.applies == 1


def test_a_comparison_that_breaks_is_not_a_result(ask, state, cloud):
    accepted = ask()
    checksum = delivery.plan(accepted["service_id"])["plan_sha256"]
    cloud.difference = 1
    with pytest.raises(RuntimeError):
        delivery.apply(accepted["service_id"], checksum)
    assert state(accepted)["state"] == "running"


def test_a_stopped_apply_needs_a_new_plan(ask, state, cloud):
    accepted = ask()
    service = accepted["service_id"]
    checksum = delivery.plan(service)["plan_sha256"]
    cloud.exit_code = 1
    stops("terraform_stopped", delivery.apply, service, checksum)
    # The portal does not pretend that it is still at work.
    assert (state(accepted)["state"], state(accepted)["execution_step"]) == (
        "running",
        "reconciliation_required",
    )
    cloud.exit_code = 0
    again = delivery.plan(service)["plan_sha256"]
    assert again != checksum
    stops("checksum", delivery.apply, service, checksum)
    assert delivery.apply(service, again)["status"] == "verified"
    assert cloud.applies == 2


class ClosedTerminal(Exception):
    pass


def close_the_terminal(monkeypatch, service, checksum):
    def stop(self):
        raise ClosedTerminal

    with monkeypatch.context() as patch:
        patch.setattr(process.OperatorWriter, "wait", stop)
        with pytest.raises(ClosedTerminal):
            delivery.apply(service, checksum)


def test_a_closed_terminal_does_not_lose_the_request(ask, state, cloud, monkeypatch):
    accepted = ask()
    service = accepted["service_id"]
    checksum = delivery.plan(service)["plan_sha256"]
    cloud.exit_code = None
    close_the_terminal(monkeypatch, service, checksum)
    # Terraform is still working. Neither the old plan nor a new one may start next to it.
    stops("interrupted_plan_again", delivery.apply, service, checksum)
    stops("still_running", delivery.plan, service)
    assert cloud.applies == 1
    cloud.children[0].kill()
    cloud.children[0].wait()
    cloud.exit_code = 0
    again = delivery.plan(service)["plan_sha256"]
    assert delivery.apply(service, again)["status"] == "verified"
    assert state(accepted)["state"] == "succeeded" and cloud.applies == 2


def test_the_catalog_starts_only_what_was_approved(ask, cloud, monkeypatch):
    service = ask()["service_id"]
    checksum = delivery.plan(service)["plan_sha256"]
    real = delivery.admitted_apply

    def with_another_approval(profile, service_id, directory, recovery, record, backend, pool, folder):
        with pool.connection() as c:
            c.execute(
                "UPDATE catalog.terraform_executions SET plan_sha256=%s WHERE operation_id=%s",
                ("0" * 64, record["operation_id"]),
            )
        return real(profile, service_id, directory, recovery, record, backend, pool, folder=folder)

    monkeypatch.setattr(delivery, "admitted_apply", with_another_approval)
    with pytest.raises(RaiseException, match="PLAN_NOT_APPROVED"):
        delivery.apply(service, checksum)
    assert cloud.applies == 0


def test_a_template_that_left_this_version_is_named(ask, cloud, monkeypatch):
    service = ask()["service_id"]
    monkeypatch.setattr(delivery, "load_templates", lambda root: {})
    stops("no_such_template", delivery.plan, service)


def test_missing_resources_are_noticed(ask, cloud):
    accepted = ask()
    checksum = delivery.plan(accepted["service_id"])["plan_sha256"]
    cloud.tracked = 4
    stops("some_resources_are_missing", delivery.apply, accepted["service_id"], checksum)


def test_a_removal_is_done_when_aws_lists_nothing_any_more(ask, state, cloud, client, headers):
    accepted = ask()
    service = accepted["service_id"]
    delivery.apply(service, delivery.plan(service)["plan_sha256"])
    removal = client.delete(
        f"/v1/services/{service}?expected_generation=1", headers=headers | {"Idempotency-Key": uuid4().hex}
    ).json()
    cloud.mode, cloud.tracked = "delete", 0
    review = delivery.plan(service)
    assert "Copy what you want to keep" in review["removal"]
    prefix = f"arn:aws:ec2:us-east-1:{ACCOUNT}:"
    cloud.listed = [prefix + "instance/i-0123456789abcdef0", prefix + "security-group/sg-1"]
    stops("aws_still_lists_ec2", delivery.apply, service, review["plan_sha256"])
    assert state(removal)["state"] == "running"
    # A terminated machine stays in the list for a while. That is not a leftover.
    cloud.listed = [prefix + "instance/i-0123456789abcdef0"]
    done = delivery.apply(service, review["plan_sha256"])
    assert done["status"] == "absent" and cloud.applies == 2
    assert state(removal)["state"] == "succeeded"


@pytest.fixture
def bucket(ask, cloud, client, headers):
    """A bucket that exists and shall be deleted."""
    cloud.template, cloud.tracked = "storage-bucket", 6
    service = ask()["service_id"]
    delivery.apply(service, delivery.plan(service)["plan_sha256"])
    removal = client.delete(
        f"/v1/services/{service}?expected_generation=1", headers=headers | {"Idempotency-Key": uuid4().hex}
    ).json()
    cloud.mode, cloud.tracked = "delete", 0
    return removal


FILE, ONLY_EARLIER = {"Versions": [{"Key": "note.txt"}]}, {"DeleteMarkers": [{"Key": "note.txt"}]}


@pytest.mark.parametrize("files", [FILE, ONLY_EARLIER])
def test_a_full_bucket_keeps_its_files_and_its_protection(bucket, state, cloud, files):
    """Terraform removes the bucket last. What protects the files would be gone before it finds them."""
    service, cloud.files = bucket["service_id"], files
    stops("still_holds_files", delivery.plan, service)
    seen = state(bucket)
    assert (seen["state"], seen["execution_step"]) == ("accepted", "accepted")
    assert seen["delivery_error"] == "STILL_HOLDS_FILES"
    cloud.files = {}
    checksum = delivery.plan(service)["plan_sha256"]
    assert state(bucket)["delivery_error"] is None
    # Somebody puts a file in while the plan is read.
    cloud.files = files
    stops("still_holds_files", delivery.apply, service, checksum)
    assert state(bucket)["state"] == "accepted" and cloud.applies == 1
    cloud.files = {}
    assert delivery.apply(service, checksum)["status"] == "absent"
    assert state(bucket)["state"] == "succeeded" and cloud.applies == 2


def test_a_removal_that_had_begun_says_the_same(bucket, state, cloud):
    service, cloud.exit_code = bucket["service_id"], 1
    stops("terraform_stopped", delivery.apply, service, delivery.plan(service)["plan_sha256"])
    cloud.files, cloud.exit_code = FILE, 0
    stops("still_holds_files", delivery.plan, service)
    seen = state(bucket)
    assert (seen["execution_step"], seen["delivery_error"]) == (
        "reconciliation_required",
        "STILL_HOLDS_FILES",
    )
    cloud.files = {}
    assert delivery.apply(service, delivery.plan(service)["plan_sha256"])["status"] == "absent"


def test_only_what_still_exists_is_a_leftover(cloud):
    cloud.service = "s"
    machine = f"arn:aws:ec2:us-east-1:{ACCOUNT}:instance/i-0123456789abcdef0"
    disk = f"arn:aws:ec2:us-east-1:{ACCOUNT}:volume/vol-1"
    snapshot = f"arn:aws:rds:us-east-1:{ACCOUNT}:snapshot:idp-final"
    cloud.listed = [machine, disk, snapshot]
    assert delivery.still_listed("s") == set()
    cloud.disks = ["vol-1"]
    assert delivery.still_listed("s") == {"ec2"}
    cloud.disks, cloud.machine_state = [], "shutting-down"
    assert delivery.still_listed("s") == {"ec2"}
    # A database adds a rule to the firewall of the cluster. The rule has to be gone too.
    cloud.listed, cloud.rules = [f"arn:aws:ec2:us-east-1:{ACCOUNT}:security-group-rule/sgr-1"], ["sgr-1"]
    assert delivery.still_listed("s") == {"ec2"}
    cloud.rules = []
    assert delivery.still_listed("s") == set()
    cloud.listed = [f"arn:aws:sqs:us-east-1:{ACCOUNT}:idp-queue"]
    assert delivery.still_listed("s") == {"sqs"}


def test_a_plan_never_moves_to_another_request(ask, cloud):
    first = ask()["service_id"]
    checksum = delivery.plan(first)["plan_sha256"]
    second = ask()["service_id"]
    delivery.plan(second)
    folder = cloud.private / "operator/template"
    (folder / second / "review.json").write_text((folder / first / "review.json").read_text())
    (folder / second / "selected.tfplan").write_text((folder / first / "selected.tfplan").read_text())
    stops("belongs_to_another_request", delivery.apply, second, checksum)
    assert cloud.applies == 0


def test_saying_no_closes_the_request(ask, state):
    accepted = ask()
    answer = delivery.refuse(accepted["service_id"], "Use the shared machine instead")
    assert answer["status"] == "refused" and state(accepted)["state"] == "cancelled"


@pytest.fixture
def requests(monkeypatch, tmp_path, catalog_settings, cloud):
    """The command that carries out requests from the portal, with the real plan and apply behind it."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("service_requests")
    templates = load_templates(module.ROOT)
    monkeypatch.setattr(module, "load_templates", lambda root: templates)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "FOLDER", tmp_path / "services")
    monkeypatch.setattr(module, "catalog", lambda: (catalog_settings, {}))
    monkeypatch.setattr(module, "signed_in", lambda: None)
    return module


def test_a_request_from_the_portal_is_carried_out_without_a_person(ask, state, cloud, requests):
    accepted = ask(disk_gb=50)
    kinds = ["virtual-machine"]
    before = requests.look(requests.catalog()[0])[1]
    news = requests.next_step(1_000_000, kinds, accepted["service_id"])
    assert "finished after" in news and "Machine ID: i-0123456789abcdef0" in news
    assert state(accepted)["state"] == "succeeded" and cloud.applies == 1
    # From now on the machine counts: 12.26 for its size and 50 times 8 cents for its disk.
    assert round(requests.look(requests.catalog()[0])[1] - before, 2) == 16.26


def test_a_person_continues_where_the_command_stopped(ask, state, cloud, requests):
    accepted = ask()
    service, cloud.exit_code = accepted["service_id"], 1
    with pytest.raises(requests.Stopped, match="terraform stopped read its private log"):
        requests.next_step(1_000_000, ["virtual-machine"], service)
    seen = state(accepted)
    assert (seen["state"], seen["execution_step"]) == ("running", "reconciliation_required")
    cloud.exit_code = 0
    assert delivery.apply(service, delivery.plan(service)["plan_sha256"])["status"] == "verified"
    assert state(accepted)["state"] == "succeeded" and cloud.applies == 2


def test_the_watch_waits_for_an_empty_bucket_and_goes_on_with_others(
    bucket, ask, state, cloud, requests, monkeypatch
):
    monkeypatch.setattr(requests, "PRIVATE", cloud.private)
    monkeypatch.setattr(requests, "FULL", {})
    kinds, service, cloud.files = ["storage-bucket"], cloud.service, FILE
    for _ in range(3):
        with pytest.raises(requests.NotYet, match="still holds files. It is deleted when it is empty"):
            requests.next_step(1_000_000, kinds)
    # It is asked once a minute, and the portal shows that nobody works on it.
    assert cloud.looks == 1 and state(bucket)["execution_step"] == "accepted" and cloud.applies == 1
    # Another request does not wait for it.
    cloud.mode, cloud.tracked = "create", 6
    other = ask()
    assert "finished after" in requests.next_step(1_000_000, kinds)
    assert state(other)["state"] == "succeeded"
    requests.FULL.clear()
    cloud.mode, cloud.tracked, cloud.service, cloud.files = "delete", 0, service, {}
    assert "deleted after" in requests.next_step(1_000_000, kinds)
    assert state(bucket)["state"] == "succeeded"
