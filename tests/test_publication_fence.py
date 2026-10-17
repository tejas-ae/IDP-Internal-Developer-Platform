"""Exercise uncertain dispatch and resource drift, rather than AWS policy simulation."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import (
    PUSH_ACTIONS,
    PublicationFence,
    durable_save,
    policies,
    target,
)
from platform_core.runner_contract import Rejected


@pytest.fixture
def setup():
    sid, account = str(uuid4()), "111122223333"
    name = "idp-publish-" + sid.replace("-", "")
    repo = "idp/services/" + sid
    snapshot = {
        "role": {
            "name": name,
            "arn": f"arn:aws:iam::{account}:role/{name}",
            "id": "AROA" + "A" * 17,
            "tags": {"ServiceId": sid},
            "trust": {"expected": True},
            "inline": {},
            "attached": [],
        },
        "repository": {
            "name": repo,
            "arn": f"arn:aws:ecr:us-east-1:{account}:repository/{repo}",
            "created_at": "2026-10-16T00:00:00Z",
            "mutability": "IMMUTABLE",
            "encryption": {"encryptionType": "AES256"},
            "tags": {"ServiceId": sid},
        },
        "identity_fence": None,
        "repository_fence": None,
    }

    class Api:
        def __init__(self):
            self.value, self.writes, self.lost, self.visible = deepcopy(snapshot), [], False, True
            self.before_put = lambda: None

        def snapshot(self):
            return deepcopy(self.value)

        def put(self, kind, policy):
            self.before_put()
            self.writes.append(kind)
            if self.visible:
                self.value[kind + "_fence"] = policy
            if self.lost:
                raise TimeoutError("acknowledgement lost")

    api, saved = Api(), []
    selected = target(snapshot, sid, account)
    controller = PublicationFence(selected, api, lambda r: saved.append(deepcopy(r)))
    return controller, api, saved, selected


def test_lost_acknowledgement_recovers_after_restart_without_second_write(setup):
    c, api, saved, selected = setup
    api.lost = True
    api.before_put = lambda: saved[-1]["steps"]["identity"]["state"] == "dispatched" or pytest.fail()
    with pytest.raises(TimeoutError):
        c.install("identity")
    assert saved[-1]["steps"]["identity"]["state"] == "dispatched"
    restarted = PublicationFence(selected, api, lambda r: saved.append(r), saved[-1])
    assert restarted.install("identity") is True
    assert api.writes == ["identity"]
    assert saved[-1]["steps"]["identity"]["state"] == "observed"


def test_uncertain_absent_readback_never_repeats_write(setup):
    c, api, saved, selected = setup
    api.visible = False
    assert c.install("identity") is False
    restarted = PublicationFence(selected, api, lambda r: saved.append(r), saved[-1])
    assert restarted.install("identity") is False
    assert api.writes == ["identity"]
    api.value["identity_fence"] = policies(selected["repository"]["arn"])["identity"]
    assert restarted.reconcile("identity")
    assert api.writes == ["identity"]


def test_repository_never_precedes_identity_and_repeated_install_only_reads(setup):
    c, api, saved, _ = setup
    with pytest.raises(Rejected, match="order"):
        c.install("repository")
    assert not api.writes
    assert c.install("identity") and c.install("repository") and c.install("repository")
    assert api.writes == ["identity", "repository"]
    assert all(s["state"] == "observed" for s in saved[-1]["steps"].values())


@pytest.mark.parametrize(
    "part,field",
    [
        ("role", "id"),
        ("role", "trust"),
        ("role", "inline"),
        ("role", "attached"),
        ("role", "tags"),
        ("repository", "created_at"),
        ("repository", "arn"),
        ("repository", "tags"),
        ("repository", "mutability"),
    ],
)
def test_replacement_or_authority_drift_refuses_any_write(setup, part, field):
    c, api, _, _ = setup
    api.value[part][field] = "changed"
    with pytest.raises(Rejected, match="incarnation_or_authority"):
        c.install("identity")
    assert not api.writes


@pytest.mark.parametrize("kind", ["identity", "repository"])
def test_even_exact_preexisting_policy_without_intent_is_not_adopted(setup, kind):
    c, api, _, selected = setup
    api.value[kind + "_fence"] = policies(selected["repository"]["arn"])[kind]
    with pytest.raises(Rejected, match="unowned"):
        c.install("identity")
    assert not api.writes


def test_observed_barrier_loss_or_alteration_is_drift_not_repaired(setup):
    c, api, _, _ = setup
    c.install("identity")
    api.value["identity_fence"] = None
    with pytest.raises(Rejected, match="disappeared"):
        c.install("identity")
    api.value["identity_fence"] = {"Statement": []}
    with pytest.raises(Rejected, match="changed_policy"):
        c.install("identity")
    assert api.writes == ["identity"]


def test_changed_journal_binding_refused(setup):
    _, api, saved, selected = setup
    saved[-1]["target_sha256"] = "0" * 64
    with pytest.raises(Rejected, match="journal_target"):
        PublicationFence(selected, api, lambda r: None, saved[-1])


def test_save_failure_before_dispatch_prevents_cloud_write(setup):
    c, api, _, _ = setup

    def fail(_):
        raise OSError("disk full")

    c.save = fail
    with pytest.raises(OSError):
        c.install("identity")
    assert not api.writes


def test_readback_rechecks_drift_between_intent_and_dispatch(setup):
    c, api, saved, _ = setup

    def save(record):
        saved.append(record)
        if record["steps"]:
            api.value["role"]["id"] = "recreated"

    c.save = save
    with pytest.raises(Rejected, match="incarnation"):
        c.install("identity")
    assert not api.writes


def test_policies_stop_current_and_future_sessions_but_keep_repository_reads_and_admin_recovery():
    p = policies("selected")
    assert p["identity"]["Statement"] == [
        {"Sid": "StopPublisher", "Effect": "Deny", "Action": "*", "Resource": "*"}
    ]
    statement = p["repository"]["Statement"][0]
    assert statement["Principal"] == "*" and statement["Action"] == PUSH_ACTIONS
    assert "ecr:PutImage" in PUSH_ACTIONS
    assert not any(
        action in PUSH_ACTIONS
        for action in (
            "ecr:BatchGetImage",
            "ecr:GetDownloadUrlForLayer",
            "ecr:SetRepositoryPolicy",
            "ecr:DeleteRepository",
        )
    )


def test_durable_private_journal_replacement(tmp_path):
    path = tmp_path / "journal.json"
    durable_save(path, {"a": 1})
    durable_save(path, {"a": 2})
    assert json.loads(path.read_text()) == {"a": 2}
    assert path.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("marker", ["IsTruncated", "Marker", "NextToken", "nextToken"])
def test_incomplete_aws_policy_lists_are_uncertainty(marker):
    from platform_core.publication_fence import AwsFenceApi
    from platform_core.web_identity import AwsFailure

    api = AwsFenceApi(lambda _: {"items": [], marker: True}, "selected", "selected", AwsFailure)
    with pytest.raises(Rejected, match="incomplete_list"):
        api._list(["iam", "list-role-policies"], "items")


def test_journal_policy_fingerprint_and_step_order_are_bound(setup):
    c, api, saved, selected = setup
    c.install("identity")
    changed = deepcopy(saved[-1])
    changed["steps"]["identity"]["policy_sha256"] = "0" * 64
    with pytest.raises(Rejected, match="step_changed"):
        PublicationFence(selected, api, lambda _: None, changed)
    changed = deepcopy(saved[-1])
    changed["steps"]["identity"]["state"] = "dispatched"
    changed["steps"]["repository"] = {
        "state": "intent",
        "policy_sha256": checksum(policies(selected["repository"]["arn"])["repository"]),
    }
    with pytest.raises(Rejected, match="order"):
        PublicationFence(selected, api, lambda _: None, changed)


@pytest.mark.parametrize("kind", ["identity", "repository"])
def test_target_selection_cannot_adopt_an_existing_barrier(setup, kind):
    c, api, _, selected = setup
    api.value[kind + "_fence"] = policies(selected["repository"]["arn"])[kind]
    with pytest.raises(Rejected, match="preexisting"):
        target(api.value, selected["service_id"], "111122223333")


def test_repository_fence_preserves_layer_availability_read():
    assert "ecr:BatchCheckLayerAvailability" not in PUSH_ACTIONS


@pytest.fixture
def fence_script(monkeypatch):
    import importlib
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("publication_fence_check")


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "effects",
        "advanced",
        "failed_check",
        "completed",
        "actions",
        "cleanup",
        "trace",
        "missing_role",
        "failure_type",
    ],
)
def test_setup_timeout_continuation_refuses_unrelated_or_advanced_attempt(fence_script, change):
    failed = {
        "success": False,
        "failure_type": "TimeoutExpired",
        "checks": {"selected_operator_address_and_retained_catalog_guard": True},
        "source_commit": "a" * 40,
        "service_id": "service",
        "fixture_id": "fixture",
        "retained_service_fenced": False,
        "deletion_request_created": False,
        "shared_project_removed": False,
    }
    journal = {
        "source_commit": "a" * 40,
        "service_id": "service",
        "fixture_id": "fixture",
        "completed": False,
        "creation_intent": True,
        "role_created": {"id": "original"},
        "repository_created": {"created_at": "original"},
    }
    trace = "TimeoutExpired: ['aws', 'iam', 'put-role-policy', '--policy-name', 'PublishOwnImages']"
    fence_script.recovery_checkpoint(failed, journal, trace, False)
    if change == "source":
        failed["source_commit"] = "b" * 40
    elif change == "effects":
        failed["retained_service_fenced"] = True
    elif change == "advanced":
        failed["checks"]["another"] = True
    elif change == "failed_check":
        failed["checks"]["selected_operator_address_and_retained_catalog_guard"] = False
    elif change == "completed":
        journal["completed"] = True
    elif change == "actions":
        pass
    elif change == "cleanup":
        journal["cleanup_intent"] = {"steps": []}
    elif change == "trace":
        trace = "TimeoutExpired: different API"
    elif change == "missing_role":
        journal["role_created"] = {}
    elif change == "failure_type":
        failed["failure_type"] = "Rejected"
    with pytest.raises(Rejected, match="original_setup_timeout"):
        fence_script.recovery_checkpoint(failed, journal, trace, change == "actions")


def test_repository_policy_uses_attachment_scope_and_api_keeps_exact_repository():
    from platform_core.publication_fence import AwsFenceApi
    from platform_core.web_identity import AwsFailure

    calls = []
    api = AwsFenceApi(lambda args: calls.append(args), "owned-role", "idp/services/owned", AwsFailure)
    expected = policies("private-arn")["repository"]
    assert "Resource" not in expected["Statement"][0]
    api.put("repository", expected)
    assert calls[0][calls[0].index("--repository-name") + 1] == "idp/services/owned"
    assert json.loads(calls[0][calls[0].index("--policy-text") + 1]) == expected
    assert "--force" not in calls[0]


def test_generated_repository_policy_matches_the_actual_accepted_request():
    from pathlib import Path

    evidence = Path(__file__).resolve().parents[1] / "evidence/service-deletions"
    proposal = json.loads((evidence / "repository-policy-diagnostic-proposal.json").read_text())
    assert policies("selected")["repository"] == proposal["proposed_policy"]


@pytest.mark.parametrize("state", ["intent", "dispatched", "observed"])
@pytest.mark.parametrize("resource", ["*", "arn:aws:ecr:us-east-1:111122223333:repository/old"])
def test_format_change_never_rebinds_legacy_action_even_when_current_policy_is_present(
    setup, state, resource
):
    c, api, saved, selected = setup
    c.install("identity")
    api.value["repository_fence"] = policies("selected")["repository"]
    legacy = deepcopy(saved[-1])
    rejected_policy = policies("selected")["repository"]
    rejected_policy["Statement"][0]["Resource"] = resource
    legacy["steps"]["repository"] = {"state": state, "policy_sha256": checksum(rejected_policy)}
    original = deepcopy(legacy)
    with pytest.raises(Rejected, match="step_changed"):
        PublicationFence(selected, api, lambda _: pytest.fail("legacy action was rewritten"), legacy)
    assert legacy == original
    assert api.writes == ["identity"]


def test_accepted_repository_format_recovers_lost_reply_without_second_write(setup):
    c, api, saved, selected = setup
    c.install("identity")
    api.lost = True
    with pytest.raises(TimeoutError):
        c.install("repository")
    assert saved[-1]["steps"]["repository"]["state"] == "dispatched"
    restarted = PublicationFence(selected, api, lambda r: saved.append(r), saved[-1])
    assert restarted.install("repository") is True
    assert saved[-1]["steps"]["repository"]["state"] == "observed"
    assert api.writes == ["identity", "repository"]
    assert "Resource" not in api.value["repository_fence"]["Statement"][0]


def test_accepted_repository_format_with_uncertain_absent_readback_is_never_resent(setup):
    c, api, saved, selected = setup
    c.install("identity")
    api.visible = False
    assert c.install("repository") is False
    restarted = PublicationFence(selected, api, lambda r: saved.append(r), saved[-1])
    assert restarted.install("repository") is False
    assert api.writes == ["identity", "repository"]
    assert saved[-1]["steps"]["repository"]["state"] == "dispatched"


@pytest.mark.parametrize("change", ["success", "advanced", "source", "identity", "repository", "trace"])
def test_repository_correction_requires_definitive_rejection_and_exact_checkpoint(fence_script, change):
    import importlib

    recovery = importlib.import_module("publication_fence_repository_recovery")
    r = {
        "success": False,
        "failure_type": "AwsFailure",
        "checks": {
            "operator_upload_still_allowed_before_repository_policy": True,
            **{str(i): True for i in range(11)},
        },
        "source_commit": "a" * 40,
        "service_id": "owned",
        "observations": {"policy_write_calls": ["identity", "repository"]},
        "retained_service_fenced": False,
        "deletion_request_created": False,
        "shared_project_removed": False,
    }
    j = {"source_commit": "a" * 40, "service_id": "owned", "completed": False}
    a = {"steps": {"identity": {"state": "observed"}, "repository": {"state": "dispatched"}}}
    trace = "AwsFailure: aws_request_failed_InvalidParameterException"
    recovery.checkpoint(r, j, a, trace)
    if change == "success":
        r["success"] = True
    elif change == "advanced":
        r["checks"]["other"] = True
    elif change == "source":
        j["source_commit"] = "b" * 40
    elif change == "identity":
        a["steps"]["identity"]["state"] = "dispatched"
    elif change == "repository":
        a["steps"]["repository"]["state"] = "observed"
    else:
        trace = "AwsFailure: aws_request_failed_unclassified"
    with pytest.raises(Rejected, match="exact_rejected_action"):
        recovery.checkpoint(r, j, a, trace)


def test_aws_snapshot_retries_read_timeout_without_any_policy_dispatch(monkeypatch):
    from subprocess import TimeoutExpired

    from platform_core.publication_fence import AwsFenceApi
    from platform_core.web_identity import AwsFailure

    api = AwsFenceApi(lambda _: pytest.fail("no write"), "owned", "owned", AwsFailure)
    attempts = []

    def read():
        attempts.append(True)
        if len(attempts) == 1:
            raise TimeoutExpired(["aws", "iam", "list-role-policies"], 90)
        return {"reconciled": True}

    monkeypatch.setattr(api, "_snapshot", read)
    assert api.snapshot() == {"reconciled": True} and len(attempts) == 2


@pytest.mark.parametrize("change", ["advanced", "source", "actions", "write", "cleanup", "trace"])
def test_read_timeout_resume_cannot_repeat_an_advanced_or_written_attempt(fence_script, change):
    import importlib

    recovery = importlib.import_module("publication_fence_repository_recovery")
    r = {
        "success": False,
        "failure_type": "TimeoutExpired",
        "checks": {
            "selected_operator_network_and_unchanged_retained_catalog": True,
            "exact_definitive_rejection_and_original_action_fingerprints": True,
        },
        "source_commit": "a" * 40,
        "service_id": "owned",
        "policy_write_calls_this_continuation": [],
    }
    j = {"source_commit": "a" * 40, "service_id": "owned", "completed": False}
    trace = "TimeoutExpired: ['aws', 'iam', 'list-role-policies']"
    recovery.read_checkpoint(r, j, False, trace)
    if change == "advanced":
        r["checks"]["other"] = True
    elif change == "source":
        j["source_commit"] = "b" * 40
    elif change == "actions":
        pass
    elif change == "write":
        r["policy_write_calls_this_continuation"] = ["repository"]
    elif change == "cleanup":
        j["cleanup_intent"] = {"steps": []}
    else:
        trace = "TimeoutExpired: ['aws', 'ecr', 'set-repository-policy']"
    with pytest.raises(Rejected, match="read_only_timeout"):
        recovery.read_checkpoint(r, j, change == "actions", trace)
