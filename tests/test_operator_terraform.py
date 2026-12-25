import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from platform_core import operator_terraform
from platform_core.operator_terraform import no_unresolved_writer, paths, validate_plan, validate_selection
from platform_core.runner_contract import Rejected

SERVICE = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
NOW = datetime(2026, 10, 15, 2, tzinfo=UTC)
ACTOR = {"Account": "111122223333", "Arn": "test-operator", "UserId": "original-principal"}


def selection():
    return {
        "planned_at": NOW.isoformat(),
        "plan_sha256": "a" * 64,
        "selection_sha256": "b" * 64,
        "input_checksums": {"main.tf": "c" * 64},
        "account_id": ACTOR["Account"],
        "operator_arn": ACTOR["Arn"],
        "operator_id": ACTOR["UserId"],
        "mode": "create",
    }


def validate(**changed):
    values = {
        "checksum": "a" * 64,
        "selection_hash": "b" * 64,
        "snapshot": {"main.tf": "c" * 64},
        "actor": ACTOR,
        "mode": "create",
        "now": NOW,
    }
    values.update(changed)
    validate_selection(selection(), **values)


def test_exact_operator_selection():
    validate()


@pytest.mark.parametrize(
    "changed",
    [
        {"checksum": "d" * 64},
        {"selection_hash": "d" * 64},
        {"snapshot": {}},
        {"actor": dict(ACTOR, UserId="recreated-principal")},
        {"actor": dict(ACTOR, Account="444455556666")},
        {"actor": dict(ACTOR, Arn="another-operator")},
        {"mode": "delete"},
        {"now": NOW + timedelta(minutes=31)},
        {"now": NOW - timedelta(minutes=1)},
    ],
)
def test_operator_rejects_changed_selection(changed):
    with pytest.raises(Rejected):
        validate(**changed)


def recovery_plan():
    variables = {"account_id": ACTOR["Account"], "service_id": SERVICE, "inject_failure": True}
    row = {
        "address": "aws_ecr_repository.probe",
        "type": "aws_ecr_repository",
        "change": {
            "actions": ["create"],
            "after": {
                "name": "idp-recovery/" + SERVICE,
                "image_tag_mutability": "IMMUTABLE",
                "force_delete": False,
                "encryption_configuration": [{"encryption_type": "AES256"}],
                "tags": {"Project": "idp-check", "ServiceId": SERVICE, "ManagedBy": "terraform"},
            },
        },
    }
    return {
        "terraform_version": "1.15.8",
        "variables": {k: {"value": v} for k, v in variables.items()},
        "resource_changes": [row],
    }, variables


def test_recovery_plan_is_its_own_scope():
    plan, variables = recovery_plan()
    assert validate_plan(plan, "recovery", variables, "create")[0]["actions"] == ["create"]
    changed = deepcopy(plan)
    changed["resource_changes"][0]["change"]["actions"] = ["no-op"]
    assert validate_plan(changed, "recovery", variables, "create")[0]["actions"] == ["no-op"]


@pytest.mark.parametrize(
    "mutation", ["foreign_name", "forced_delete", "extra_resource", "replace", "unexpected_variable"]
)
def test_recovery_cannot_expand_scope(mutation):
    plan, variables = recovery_plan()
    row = plan["resource_changes"][0]
    if mutation == "foreign_name":
        row["change"]["after"]["name"] = "idp/services/" + SERVICE
    if mutation == "forced_delete":
        row["change"]["after"]["force_delete"] = True
    if mutation == "extra_resource":
        plan["resource_changes"].append(deepcopy(row))
    if mutation == "replace":
        row["change"]["actions"] = ["delete", "create"]
    if mutation == "unexpected_variable":
        plan["variables"]["extra"] = {"value": True}
    with pytest.raises(Rejected):
        validate_plan(plan, "recovery", variables, "create")


def service_destroy(*addresses):
    variables = {"account_id": ACTOR["Account"], "service_id": SERVICE}
    repository = {
        "name": "idp/services/" + SERVICE,
        "image_tag_mutability": "IMMUTABLE",
        "force_delete": False,
        "encryption_configuration": [{"encryption_type": "AES256"}],
        "tags": {"Project": "idp", "ServiceId": SERVICE, "ManagedBy": "terraform"},
    }
    return {
        "terraform_version": "1.15.8",
        "variables": {k: {"value": v} for k, v in variables.items()},
        "resource_changes": [
            {
                "address": address,
                "type": address.split(".")[0],
                "change": {"actions": ["delete"], "before": deepcopy(repository)},
            }
            for address in addresses
        ],
    }, variables


def test_a_removal_may_plan_a_root_whose_resources_are_already_gone():
    whole, variables = service_destroy("aws_ecr_repository.service")
    assert len(validate_plan(whole, "service", variables, "delete")) == 1
    empty, _ = service_destroy()
    with pytest.raises(Rejected, match="operator_plan_addresses"):
        validate_plan(empty, "service", variables, "delete")
    assert validate_plan(empty, "service", variables, "delete", partial=True) == []
    for addresses in [
        ("aws_ecr_repository.other",),
        ("aws_ecr_repository.service", "aws_ecr_repository.other"),
        ("aws_ecr_repository.service", "aws_ecr_repository.service"),
    ]:
        with pytest.raises(Rejected, match="operator_plan_addresses"):
            validate_plan(service_destroy(*addresses)[0], "service", variables, "delete", partial=True)


def test_an_ordinary_run_cannot_apply_a_partial_destroy(monkeypatch, tmp_path):
    monkeypatch.setattr(operator_terraform, "paths", lambda *_: (tmp_path, tmp_path))
    (tmp_path / "review.json").write_text(json.dumps({"mode": "delete", "partial": True}))
    with pytest.raises(Rejected, match="only_a_removal_may_apply_a_partial_destroy"):
        operator_terraform.apply("service", SERVICE, "a" * 64)


@pytest.mark.parametrize(
    "profile,service", [("foundation", SERVICE), ("identity", "../../state"), ("identity", SERVICE.upper())]
)
def test_operator_paths_cannot_escape(profile, service):
    with pytest.raises(Rejected):
        paths(profile, service)


def test_an_unresolved_writer_blocks_another_apply(tmp_path):
    no_unresolved_writer(tmp_path)
    (tmp_path / "process.json").write_text(json.dumps({"status": "running", "pid": 12345}))
    with pytest.raises(Rejected, match="original_operator_writer"):
        no_unresolved_writer(tmp_path)
    (tmp_path / "process.json").write_text(json.dumps({"status": "stopped", "returncode": 1}))
    no_unresolved_writer(tmp_path)


@pytest.mark.parametrize("blocker", ["namespace", "repository", "nonempty_state"])
def test_identity_deletion_requires_service_cleanup(monkeypatch, tmp_path, blocker):
    from types import SimpleNamespace

    import platform_core.operator_terraform as operator

    client = SimpleNamespace(get=lambda *args: {} if blocker == "namespace" else None)
    monkeypatch.setattr(operator, "KubeRunner", lambda *args: client)
    monkeypatch.setattr(operator, "optional_aws", lambda *args: {} if blocker == "repository" else None)
    # A nonempty API response is needed for the repository existence check.
    if blocker == "repository":
        monkeypatch.setattr(operator, "optional_aws", lambda *args: {"repositories": [{}]})
    monkeypatch.setattr(
        operator,
        "state_snapshot",
        lambda *args: {"state_present": True, "backup_verified": True, "tracked_resource_count": 1},
    )
    with pytest.raises(Rejected):
        operator.identity_delete_guard({"service_id": SERVICE}, {"key": "operator-state"}, tmp_path)


@pytest.mark.parametrize("name", [None, "", "../another", "DB", "with space"])
def test_operator_catalog_must_be_selected_explicitly(monkeypatch, name):
    from platform_core.operator_terraform import operator_catalog

    if name is None:
        monkeypatch.delenv("OPERATOR_CATALOG_DB", raising=False)
    else:
        monkeypatch.setenv("OPERATOR_CATALOG_DB", name)
    with pytest.raises(Rejected, match="explicit_operator_catalog_required"):
        operator_catalog()
