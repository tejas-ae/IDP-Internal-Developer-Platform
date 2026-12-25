"""The operator's way through a template request, with a real catalog and a simulated Terraform and AWS."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_templates import plan_for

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
        self.apply_works = True
        self.applies = 0
        self.listed = []
        self.machine_state = "terminated"
        self.disks = []
        self.service = None
        self.disk = 20

    def run(self, arguments, *, env, name, allowed=(0,)):
        step = arguments[2]
        assert arguments[:2] == ["terraform", "-chdir=templates/virtual-machine"]
        folder = self.private / "operator/template" / self.service
        if step == "init":
            (folder / "data").mkdir(exist_ok=True)
            backend = json.loads((folder / "backend.json").read_text())
            (folder / "data/terraform.tfstate").write_text(json.dumps({"backend": {"config": backend}}))
        elif step == "plan":
            assert ("-destroy" in arguments) == (self.mode == "delete")
            (folder / "selected.tfplan").write_text(uuid4().hex)
        elif step == "show":
            machine = load_templates(delivery.ROOT)["virtual-machine"]
            text = json.dumps(plan_for(machine, self.mode)[0])
            plan = json.loads(text.replace("f4f61d41-83c1-4a7f-a332-28bf685b0797", self.service))
            plan["variables"]["disk_gb"]["value"] = self.disk
            return json.dumps(plan)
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

    def apply(self, profile, service, directory, recovery, record, backend, pool, folder):
        assert (profile, folder) == ("template", "templates/virtual-machine")
        assert backend["key"] == f"services/{service}/terraform.tfstate" and backend["use_lockfile"] is True
        self.applies += 1
        report = {"success": self.apply_works, "plan_sha256": record["plan_sha256"]}
        (directory / "last-result.json").write_text(json.dumps(report))
        return report

    def aws(self, arguments, *, name):
        if arguments[0] == "ec2":
            assert arguments[-1] == f"Name=tag:ServiceId,Values={self.service}"
            if arguments[1] == "describe-volumes":
                return {"Volumes": [{"VolumeId": disk} for disk in self.disks]}
            machine = {"InstanceId": "i-0123456789abcdef0", "State": {"Name": self.machine_state}}
            return {"Reservations": [{"Instances": [machine]}]}
        assert arguments[-1] == f"Key=ServiceId,Values={self.service}"
        return {"ResourceTagMappingList": [{"ResourceARN": arn} for arn in self.listed]}


@pytest.fixture
def cloud(tmp_path, monkeypatch, catalog_settings):
    private = tmp_path / "cloud"
    private.mkdir()
    foundation = {"account_id": ACCOUNT, "state_bucket_name": "idp-state-abcdefghijkl"}
    (private / "foundation.tfvars.json").write_text(json.dumps(foundation))
    fake = Cloud(private)
    monkeypatch.setattr(delivery, "PRIVATE", private)
    monkeypatch.setattr(delivery, "run", fake.run)
    monkeypatch.setattr(delivery, "aws", fake.aws)
    monkeypatch.setattr(delivery, "admitted_apply", fake.apply)
    monkeypatch.setattr(delivery, "operator", lambda account: ACTOR)
    monkeypatch.setattr(delivery, "committed", lambda snapshot: "d" * 40)
    monkeypatch.setattr(delivery, "operator_catalog", lambda: catalog_settings)
    monkeypatch.setattr(delivery, "subprocess", SimpleNamespace(run=fake.compare))
    monkeypatch.setattr(delivery, "state_snapshot", lambda *_: {"tracked_resource_count": fake.tracked})
    return fake


@pytest.fixture
def ask(client, headers, cloud):
    def request(**inputs):
        body = {
            "team": "demo-team",
            "name": "machine-" + uuid4().hex[:12],
            "template": "virtual-machine",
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
    cloud.apply_works = False
    stops("terraform_stopped", delivery.apply, service, checksum)
    assert state(accepted)["state"] == "running"
    cloud.apply_works = True
    again = delivery.plan(service)["plan_sha256"]
    assert again != checksum
    stops("checksum", delivery.apply, service, checksum)
    assert delivery.apply(service, again)["status"] == "verified"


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
