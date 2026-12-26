import copy
import json
import re
import shutil
from pathlib import Path

import pytest

from platform_core.runner_contract import Rejected
from platform_core.templates import (
    check_inputs,
    load_template,
    load_templates,
    shown_outputs,
    validate_template_plan,
)

ROOT = Path(__file__).resolve().parents[1]
SERVICE = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
TEMPLATES = load_templates(ROOT)
TERRAFORM = [t for t in TEMPLATES.values() if t.delivery == "terraform"]
TAGS = {"Project": "idp", "ManagedBy": "terraform", "ServiceId": SERVICE}


def plan_for(template, mode="create"):
    """The smallest plan that this template may produce."""
    side = "before" if mode == "delete" else "after"
    rows = [
        {
            "address": address,
            "mode": "managed",
            "change": {"actions": [mode], "before": None, "after": None, side: {"tags_all": dict(TAGS)}},
        }
        for address in sorted(template.creates)
    ]
    rows += [
        {"address": "data." + address, "mode": "data", "change": {"actions": ["read"]}}
        for address in sorted(template.reads)
    ]
    variables = {"account_id": "111122223333", "service_id": SERVICE, **check_inputs(template, {})}
    return (
        {
            "terraform_version": "1.15.8",
            "variables": {k: {"value": v} for k, v in variables.items()},
            "configuration": {
                "provider_config": {"aws": {"name": "aws"}},
                "root_module": {"resources": [{"address": a} for a in template.creates]},
            },
            "resource_changes": rows,
        },
        variables,
    )


def test_only_a_half_made_resource_may_be_replaced():
    machine = TEMPLATES["virtual-machine"]
    for mode, accepted in (("create", True), ("delete", False)):
        plan, variables = plan_for(machine, mode)
        row = next(r for r in plan["resource_changes"] if r["address"] == "aws_instance.machine")
        row["change"]["actions"] = ["delete", "create"]
        with pytest.raises(Rejected, match="update_or_replacement"):
            validate_template_plan(plan, machine, variables, mode)
        row["action_reason"] = "replace_because_tainted"
        if accepted:
            assert len(validate_template_plan(plan, machine, variables, mode)) == len(machine.creates)
        else:
            with pytest.raises(Rejected, match="update_or_replacement"):
                validate_template_plan(plan, machine, variables, mode)


def test_the_web_service_comes_first_and_every_folder_is_offered():
    assert next(iter(TEMPLATES)) == "python-http"
    assert set(TEMPLATES) == {p.parent.name for p in (ROOT / "templates").glob("*/template.json")}
    assert {"virtual-machine", "storage-bucket", "message-queue", "postgres-database"} <= set(TEMPLATES)


@pytest.mark.parametrize("template", TERRAFORM, ids=lambda t: t.name)
def test_the_description_matches_the_terraform_file(template):
    source = (template.folder / "main.tf").read_text()
    declared = {
        f"{line.split('"')[1]}.{line.split('"')[3]}"
        for line in source.splitlines()
        if line.startswith("resource ")
    }
    read = {
        f"{line.split('"')[1]}.{line.split('"')[3]}"
        for line in source.splitlines()
        if line.startswith("data ")
    }
    outputs = {line.split('"')[1] for line in source.splitlines() if line.startswith("output ")}
    variables = {line.split('"')[1] for line in source.splitlines() if line.startswith("variable ")}
    assert declared == template.creates
    assert read == template.reads
    assert outputs == {o["name"] for o in template.outputs}
    assert variables == {"account_id", "service_id"} | {f["name"] for f in template.inputs}
    # Everything a developer sees is public. A template never hands out a password.
    assert "sensitive" not in source and not re.search(r"^\s*password\s*=", source, re.M)


def test_the_form_fills_in_what_was_left_out():
    machine = TEMPLATES["virtual-machine"]
    assert check_inputs(machine, {}) == {"size": "t4g.small", "disk_gb": 20}
    assert check_inputs(machine, {"disk_gb": 50}) == {"size": "t4g.small", "disk_gb": 50}
    assert check_inputs(TEMPLATES["python-http"], {}) == {}


@pytest.mark.parametrize(
    "values",
    [
        {"size": "p5.48xlarge"},
        {"disk_gb": 4000},
        {"disk_gb": 20.0},
        {"disk_gb": True},
        {"disk_gb": "20"},
        {"account_id": "999999999999"},
        {"ami": "ami-0123456789abcdef0"},
    ],
)
def test_nothing_outside_the_form_gets_through(values):
    with pytest.raises(Rejected):
        check_inputs(TEMPLATES["virtual-machine"], values)


OWN = {"repository": "tejas-ae/idp-example-app"}


def test_an_own_app_only_has_to_name_its_repository():
    own = TEMPLATES["own-app"]
    filled = {"branch": "main", "health_path": "/", "memory": "256", "internet": False}
    assert check_inputs(own, OWN) == OWN | filled and own.price(OWN) == 24
    # People copy the address from their browser.
    for copied in (
        "https://github.com/tejas-ae/idp-example-app/",
        " github.com/tejas-ae/idp-example-app.git ",
    ):
        assert check_inputs(own, {"repository": copied})["repository"] == OWN["repository"]
    assert check_inputs(own, OWN | {"branch": "feature/new-page", "health_path": "/healthz"})
    assert [f["name"] for f in own.public()["inputs"]][0] == "repository"


@pytest.mark.parametrize(
    "values,reason",
    [
        ({}, "please fill this in"),
        ({"repository": ""}, "use owner/name"),
        ({"repository": "somebody/app"}, "only repositories of tejas-ae"),
        ({"repository": "tejas-ae"}, "use owner/name"),
        ({"repository": "tejas-ae/../admin"}, "use owner/name"),
        ({"repository": "tejas-ae/app --help"}, "use owner/name"),
        ({"repository": ["tejas-ae/app"]}, "use owner/name"),
        (OWN | {"branch": "-x"}, "use letters"),
        (OWN | {"branch": "a..b"}, "use letters"),
        (OWN | {"branch": "main.lock"}, "use letters"),
        (OWN | {"branch": "$(id)"}, "use letters"),
        (OWN | {"health_path": "healthz"}, "with / in front"),
        (OWN | {"health_path": "/ready?x=1"}, "with / in front"),
        (OWN | {"health_path": "//evil.example"}, "with / in front"),
        (OWN | {"memory": "4096"}, "not offered"),
        (OWN | {"port": 9000}, "no setting called port"),
    ],
)
def test_text_is_taken_only_in_its_format(values, reason):
    with pytest.raises(Rejected, match=reason):
        check_inputs(TEMPLATES["own-app"], values)


def test_the_price_follows_the_settings():
    machine, database = TEMPLATES["virtual-machine"], TEMPLATES["postgres-database"]
    assert machine.price({"size": "t4g.small", "disk_gb": 20}) == 13.86
    assert machine.price({"size": "t4g.large", "disk_gb": 200}) == 65.06
    assert database.price({"size": "db.t4g.small", "storage_gb": 100, "backup_days": 35}) == 34.86
    assert TEMPLATES["python-http"].price({}) == 24
    # What is paid by use costs nothing while nobody uses it.
    assert TEMPLATES["storage-bucket"].price({}) == TEMPLATES["message-queue"].price({}) == 0
    # A size that left the form is never counted too low.
    assert machine.price({"size": "t4g.nano", "disk_gb": 20}) == machine.price({"size": "t4g.large"})


@pytest.mark.parametrize("template", TERRAFORM, ids=lambda t: t.name)
def test_the_sentence_about_the_cost_names_the_cheapest_choice(template):
    cheapest = template.price(check_inputs(template, {}))
    named = re.search(r"From about \$(\d+) a month", template.cost)
    assert (int(named.group(1)) == round(cheapest)) if named else cheapest == 0


@pytest.mark.parametrize("template", TERRAFORM, ids=lambda t: t.name)
@pytest.mark.parametrize("mode", ["create", "delete"])
def test_a_plan_with_exactly_the_listed_resources_is_accepted(template, mode):
    plan, variables = plan_for(template, mode)
    changes = validate_template_plan(plan, template, variables, mode)
    assert {c["address"] for c in changes} == template.creates


def test_a_stopped_apply_and_a_stopped_removal_can_continue():
    bucket = TEMPLATES["storage-bucket"]
    plan, variables = plan_for(bucket)
    plan["resource_changes"][0]["change"]["actions"] = ["no-op"]
    assert len(validate_template_plan(plan, bucket, variables, "create")) == len(bucket.creates)
    plan, variables = plan_for(bucket, "delete")
    del plan["resource_changes"][0]
    assert len(validate_template_plan(plan, bucket, variables, "delete")) == len(bucket.creates) - 1


def one_more(plan):
    plan["resource_changes"].append(
        {"address": "aws_iam_user.extra", "mode": "managed", "change": {"actions": ["create"], "after": {}}}
    )


def one_missing(plan):
    plan["resource_changes"] = [r for r in plan["resource_changes"] if r["address"] != "aws_instance.machine"]


def change(plan, actions):
    row = next(r for r in plan["resource_changes"] if r["address"] == "aws_instance.machine")
    row["change"]["actions"] = actions


def foreign(plan):
    row = next(r for r in plan["resource_changes"] if r["address"] == "aws_instance.machine")
    row["change"]["after"]["tags_all"]["ServiceId"] = "another"


def reads(plan):
    plan["resource_changes"].append(
        {
            "address": "data.aws_secretsmanager_secret_version.x",
            "mode": "data",
            "change": {"actions": ["read"]},
        }
    )


@pytest.mark.parametrize(
    "spoil",
    [
        one_more,
        one_missing,
        foreign,
        reads,
        lambda p: change(p, ["update"]),
        lambda p: change(p, ["delete", "create"]),
        lambda p: change(p, ["delete"]),
        lambda p: p.update(terraform_version="1.16.0"),
        lambda p: p.update(errored=True),
        lambda p: p["variables"]["disk_gb"].update(value=200),
        lambda p: p["configuration"]["provider_config"].update(http={"name": "http"}),
        lambda p: p["configuration"]["root_module"].update(module_calls={"x": {}}),
        lambda p: p["configuration"]["root_module"]["resources"][0].update(
            provisioners=[{"type": "local-exec"}]
        ),
    ],
    ids=[
        "one more resource",
        "one resource missing",
        "belongs to another service",
        "reads a secret",
        "changes a resource",
        "replaces a resource",
        "deletes in a create",
        "another Terraform",
        "a failed plan",
        "other settings",
        "another provider",
        "calls a module",
        "runs a program",
    ],
)
def test_any_other_plan_is_refused(spoil):
    machine = TEMPLATES["virtual-machine"]
    plan, variables = plan_for(machine)
    spoil(plan)
    with pytest.raises(Rejected):
        validate_template_plan(plan, machine, variables, "create")


def test_a_removal_never_removes_more_than_the_template_created():
    machine = TEMPLATES["virtual-machine"]
    plan, variables = plan_for(machine, "delete")
    plan["resource_changes"].append(copy.deepcopy(plan["resource_changes"][0]) | {"address": "aws_vpc.main"})
    with pytest.raises(Rejected):
        validate_template_plan(plan, machine, variables, "delete")


def test_a_secret_output_stops_the_result():
    queue = TEMPLATES["message-queue"]
    outputs = {
        "queue_url": {"value": "https://sqs/queue", "sensitive": False},
        "failed_queue_url": {"value": "https://sqs/failed", "sensitive": False},
    }
    assert [o["label"] for o in shown_outputs(queue, outputs)] == [
        "Queue address",
        "Address for failed messages",
    ]
    outputs["queue_url"]["sensitive"] = True
    with pytest.raises(Rejected):
        shown_outputs(queue, outputs)


@pytest.mark.parametrize(
    "spoil",
    [
        lambda d: d.update(name="another-name"),
        lambda d: d.update(extra=1),
        lambda d: d.pop("monthly"),
        lambda d: d.update(monthly=-1),
        lambda d: d["inputs"].append(
            {
                "name": "size",
                "label": "Size",
                "type": "choice",
                "default": "a",
                "options": [{"value": "a", "label": "A", "monthly": "12"}],
            }
        ),
        lambda d: d.update(creates=[]),
        lambda d: d.update(creates=["null_resource.x"]),
        lambda d: d.update(delivery="application"),
        lambda d: d["inputs"].append({"name": "service_id", "label": "x", "type": "switch", "default": True}),
        lambda d: d["inputs"].append({"name": "x", "label": "x", "type": "text", "default": ""}),
        lambda d: d["inputs"].append(
            {"name": "x", "label": "x", "type": "number", "min": 1, "max": 2, "default": 3}
        ),
        lambda d: d["inputs"].append(dict(d["inputs"][0])),
    ],
    ids=[
        "name differs from the folder",
        "unknown key",
        "no price",
        "negative price",
        "price that is text",
        "creates nothing",
        "not an AWS resource",
        "wrong path",
        "reserved setting",
        "free text setting",
        "default outside the range",
        "same setting twice",
    ],
)
def test_a_careless_description_is_not_loaded(tmp_path, spoil):
    folder = tmp_path / "storage-bucket"
    shutil.copytree(ROOT / "templates/storage-bucket", folder)
    assert load_template(folder).title == "Storage bucket"
    data = json.loads((folder / "template.json").read_text())
    spoil(data)
    (folder / "template.json").write_text(json.dumps(data))
    with pytest.raises(Rejected):
        load_template(folder)


@pytest.mark.parametrize(
    "spoil",
    [
        lambda f: f.pop("owners"),
        lambda f: f.update(owners=[]) or f.update(example="nobody/x"),
        lambda f: f.update(owners="tejas-ae"),
        lambda f: f.update(format="anything"),
        lambda f: f.update(example="not a repository"),
        lambda f: f.update(default="not a repository"),
        lambda f: f.update(pattern=".*"),
    ],
)
def test_a_text_field_needs_a_known_format_and_known_owners(tmp_path, spoil):
    folder = tmp_path / "own-app"
    shutil.copytree(ROOT / "templates/own-app", folder)
    data = json.loads((folder / "template.json").read_text())
    spoil(data["inputs"][0])
    (folder / "template.json").write_text(json.dumps(data))
    with pytest.raises(Rejected):
        load_template(folder)


def test_text_never_reaches_terraform(tmp_path):
    folder = tmp_path / "storage-bucket"
    shutil.copytree(ROOT / "templates/storage-bucket", folder)
    data = json.loads((folder / "template.json").read_text())
    data["inputs"].append({"name": "note", "label": "Note", "type": "text", "format": "path", "default": "/"})
    (folder / "template.json").write_text(json.dumps(data))
    with pytest.raises(Rejected, match="template_input_text"):
        load_template(folder)
