"""Check approval matching and consumed write slots without cloud requests."""

import ast
import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def module():
    tree = ast.parse(Path(__file__).with_name("install-pending.py").read_text())
    selected = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name in {"match_scope", "claim_window", "dispatch_once"}
    ]

    def save(path, value):
        path.write_text(json.dumps(value))

    namespace = {"datetime": datetime, "UTC": UTC, "durable_save": save}
    exec(compile(ast.Module(body=selected, type_ignores=[]), "pending-holder-boundary", "exec"), namespace)
    return SimpleNamespace(**namespace)


@pytest.fixture
def proposals():
    scope = {
        key: {"fixed": key}
        for key in (
            "binding",
            "image",
            "selection_scope_sha256",
            "reviewed_current_pins",
            "current_service_account_pin_observed_now",
            "policy_spec_sha256",
            "pod_manifest_sha256",
            "holder_manifest",
            "creation_directory",
            "aws_executable_sha256",
            "kubeconfig_sha256",
        )
    }
    scope.update(
        revision={"policy": {"spec": {"fixed": True}, "metadata": {"resourceVersion": "old"}}},
        historical_service_account_pin_recorded=False,
    )
    fresh = deepcopy(scope)
    fresh.update(stored_changes=0, installation_approved=False)
    fresh["revision"]["policy"]["metadata"]["resourceVersion"] = "fresh"
    return scope, fresh


def test_matching_scope_keeps_conditional_resource_version_fresh(module, proposals):
    module.match_scope(*proposals)


@pytest.mark.parametrize(
    "field",
    [
        "binding",
        "image",
        "selection_scope_sha256",
        "reviewed_current_pins",
        "current_service_account_pin_observed_now",
        "policy_spec_sha256",
        "pod_manifest_sha256",
        "holder_manifest",
        "creation_directory",
        "aws_executable_sha256",
        "kubeconfig_sha256",
        "revision",
        "historical_service_account_pin_recorded",
        "stored_changes",
        "installation_approved",
    ],
)
def test_changed_action_image_identity_or_permission_scope_refuses(module, proposals, field):
    scope, fresh = proposals
    fresh[field] = True if field.endswith("recorded") or field.endswith("approved") else {"changed": True}
    with pytest.raises((AssertionError, KeyError)):
        module.match_scope(scope, fresh)


def test_one_use_claim_cannot_be_cleared_by_reinvocation(module, tmp_path):
    directory = tmp_path / "window"
    original = module.claim_window(directory, "approved")
    with pytest.raises(FileExistsError):
        module.claim_window(directory, "replacement")
    assert json.loads((directory / "state.json").read_text()) == original


@pytest.mark.parametrize("slot", ["policy_updates_dispatched", "pod_creations_requested"])
def test_lost_reply_keeps_send_consumed_and_stops_replay(module, tmp_path, slot):
    directory = tmp_path / "window"
    state = module.claim_window(directory, "approved")
    effects = []

    def unknown():
        assert json.loads((directory / "state.json").read_text())[slot] == 1
        effects.append("sent")
        raise TimeoutError("unknown external reply")

    with pytest.raises(TimeoutError):
        module.dispatch_once(state, directory, slot, unknown)
    with pytest.raises(AssertionError):
        module.dispatch_once(state, directory, slot, unknown)
    assert effects == ["sent"]
    assert json.loads((directory / "state.json").read_text())[slot] == 1


def test_no_secret_or_deletion_send_slot_exists(module, tmp_path):
    directory = tmp_path / "window"
    state = module.claim_window(directory, "approved")
    for slot in ("secrets_created", "resource_deletions", "shared_teardown"):
        with pytest.raises(AssertionError):
            module.dispatch_once(state, directory, slot, lambda: pytest.fail("unapproved effect"))
