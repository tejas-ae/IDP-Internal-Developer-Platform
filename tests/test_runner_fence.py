# ruff: noqa: F811
"""Mocked IAM faults; no test establishes AWS enforcement or a full writer drain."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from subprocess import TimeoutExpired
from threading import Barrier

import pytest
from test_delete_guard import case  # noqa: F401

from platform_core.deletion_inventory import checksum
from platform_core.publication import comparable_policy
from platform_core.publication_fence import AwsFenceApi
from platform_core.runner_association import runner_trust
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import (
    POLICY_NAME,
    AwsRunnerFenceApi,
    RunnerFence,
    runner_policy,
    runner_target,
)
from platform_core.web_identity import AwsFailure


@pytest.fixture
def setup(case):
    binding, catalog, *_ = deepcopy(case)
    # A new in-memory AWS-mode fixture, never an activated or historical plan.
    binding["evidence_mode"] = "aws"
    catalog["binding"] = deepcopy(binding)
    catalog["execution"]["plan"]["evidence_mode"] = "aws"
    return fence_case(binding, catalog)


def fence_case(binding, catalog):
    """Build mocked IAM/state for an already selected test-only catalog action."""
    sid, account = binding["service_id"], "111122223333"
    name = "idp-run-" + sid.replace("-", "")
    arn = f"arn:aws:iam::{account}:role/{name}"
    boundary = f"arn:aws:iam::{account}:policy/{name}-boundary"
    policy = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": "s3:GetObject", "Resource": "selected"}],
    }
    tags = {"Project": "idp", "ServiceId": sid, "ManagedBy": "terraform"}
    trust = runner_trust(sid, account)
    role = {
        "name": name,
        "arn": arn,
        "id": "AROA" + "A" * 17,
        "created_at": "2026-10-16T00:00:00Z",
        "path": "/",
        "trust": trust,
        "max_session": 3600,
        "boundary": {"PermissionsBoundaryType": "Policy", "PermissionsBoundaryArn": boundary},
        "tags": tags,
        "inline": {"ServiceAccess": policy},
        "attached": [],
        "managed_policies": {boundary: {"id": "ANPA" + "B" * 17, "version": "v1", "document": policy}},
    }
    attrs = {
        "aws_iam_role.runner": {
            "id": name,
            "name": name,
            "arn": arn,
            "unique_id": role["id"],
            "tags": tags,
            "assume_role_policy": json.dumps(trust),
            "max_session_duration": 3600,
            "path": "/",
            "permissions_boundary": boundary,
        },
        "aws_iam_policy.boundary": {
            "arn": boundary,
            "name": name + "-boundary",
            "policy_id": "ANPA" + "B" * 17,
            "policy": json.dumps(policy),
        },
        "aws_iam_role_policy.access": {"name": "ServiceAccess", "role": name, "policy": json.dumps(policy)},
        "aws_eks_pod_identity_association.runner": {
            "cluster_name": "idp-development",
            "namespace": name,
            "service_account": "terraform",
            "role_arn": arn,
            "disable_session_tags": False,
            "association_id": "a-" + "a" * 17,
            "association_arn": f"arn:aws:eks:us-east-1:{account}:podidentityassociation/idp-development/a-"
            + "a" * 17,
            "tags": deepcopy(tags),
        },
    }
    state = {
        "version": 4,
        "lineage": "original-lineage",
        "serial": 3,
        "resources": [
            {
                "mode": "managed",
                "type": k.split(".")[0],
                "name": k.split(".")[1],
                "instances": [{"attributes": deepcopy(v)}],
            }
            for k, v in attrs.items()
        ],
    }
    backend = {
        "bucket": "idp-state-" + "a" * 20,
        "key": f"operator/identity/services/{sid}/terraform.tfstate",
        "region": "us-east-1",
        "encrypt": True,
        "use_lockfile": True,
        "workspace_key_prefix": f"operator-discovery/identity/{sid}",
        "allowed_account_ids": [account],
    }
    stamp = datetime.now(UTC).isoformat()
    observation = {
        "backend_sha256": checksum(backend),
        "state_sha256": checksum(state),
        "version_id": "retained-version",
        "started_at": stamp,
        "observed_at": stamp,
    }

    class Api:
        def __init__(self):
            self.value = {
                "role": deepcopy(role),
                "runner_fence": None,
                "started_at": stamp,
                "observed_at": stamp,
            }
            self.writes, self.reads, self.visible, self.lost = [], 0, True, False
            self.before_put = lambda: None

        def snapshot(self):
            self.reads += 1
            return deepcopy(self.value)

        def put(self, value):
            self.before_put()
            self.writes.append(deepcopy(value))
            if self.visible:
                self.value["runner_fence"] = deepcopy(value)
            if self.lost:
                raise TimeoutError("reply lost")

    role["trust"] = comparable_policy(role["trust"])
    role["inline"] = {k: comparable_policy(v) for k, v in role["inline"].items()}
    role["managed_policies"][boundary]["document"] = comparable_policy(policy)
    api, saved = Api(), []
    a = attrs["aws_eks_pod_identity_association.runner"]
    detail = {
        "associationId": a["association_id"],
        "associationArn": a["association_arn"],
        "clusterName": "idp-development",
        "namespace": name,
        "serviceAccount": "terraform",
        "roleArn": arn,
        "disableSessionTags": False,
        "tags": deepcopy(tags),
        "createdAt": "2026-10-16T00:00:00+00:00",
        "modifiedAt": "2026-10-16T00:00:00+00:00",
    }
    summary = {
        k: detail[k]
        for k in ["associationId", "associationArn", "clusterName", "namespace", "serviceAccount"]
    }
    associations = {
        "account": account,
        "cluster": "idp-development",
        "region": "us-east-1",
        "started_at": stamp,
        "observed_at": stamp,
        "summaries_before": [deepcopy(summary)],
        "summaries_after": [deepcopy(summary)],
        "summaries_final": [deepcopy(summary)],
        "details_before": [deepcopy(detail)],
        "details_after": [deepcopy(detail)],
    }
    selected = runner_target(
        api.value, state, backend, observation, sid, account, association_observation=associations
    )

    def guard(_):
        return deepcopy(catalog)

    def save(record):
        saved.append(deepcopy(record))

    controller = RunnerFence(
        binding,
        selected,
        api,
        guard,
        save,
        state_reader=lambda: deepcopy(observation),
        association_reader=lambda: deepcopy(associations),
    )
    return controller, api, saved, catalog, state, backend, observation, account


def select(setup):
    c, api, _, _, state, backend, observation, account = setup
    return runner_target(
        api.value,
        state,
        backend,
        observation,
        c.binding["service_id"],
        account,
        association_observation=c.association_reader(),
    )


def restart(setup, journal=None, selected=None):
    c, api, saved, *_ = setup
    return RunnerFence(
        c.binding,
        selected or c.selected,
        api,
        c.guard,
        c.save,
        state_reader=c.state_reader,
        association_reader=c.association_reader,
        journal=journal or saved[-1],
    )


def test_role_state_and_links_are_read_at_the_same_time(setup):
    c, api, *_ = setup
    everyone = Barrier(3, timeout=5)

    def waiting(read):
        return lambda: everyone.wait() >= 0 and read()

    c.state_reader, c.association_reader = waiting(c.state_reader), waiting(c.association_reader)
    api.snapshot = waiting(api.snapshot)
    assert c.read()["runner_fence"] is None


def test_lost_reply_restarts_by_reading_without_second_policy_write(setup):
    c, api, saved, *_ = setup
    api.before_put = lambda: saved[-1]["state"] == "dispatched" or pytest.fail("missing durable intent")
    api.lost = True
    with pytest.raises(TimeoutError):
        c.install()
    assert [v["state"] for v in saved] == ["prepared", "intent", "dispatched"]
    assert restart(setup).install()
    assert api.writes == [runner_policy()] and saved[-1]["state"] == "observed"


def test_absent_uncertain_readback_never_resends_even_after_restart(setup):
    c, api, saved, *_ = setup
    api.visible = False
    assert c.install() is False
    again = restart(setup)
    assert again.install() is False
    api.value["runner_fence"] = runner_policy()
    assert again.reconcile() and again.install()
    assert api.writes == [runner_policy()] and saved[-1]["state"] == "observed"


@pytest.mark.parametrize("mode,step", [("synthetic", "writers_fenced"), ("aws", "runtime_removed")])
def test_wrong_mode_or_step_fails_before_guard_journal_or_api(setup, mode, step):
    c, api, *_ = setup
    binding = deepcopy(c.binding)
    binding.update(evidence_mode=mode, step=step)
    calls = []
    with pytest.raises(Rejected):
        RunnerFence(
            binding,
            c.selected,
            api,
            lambda _: calls.append("guard"),
            lambda _: calls.append("save"),
            state_reader=c.state_reader,
            association_reader=c.association_reader,
        )
    assert calls == [] and api.reads == 0 and not api.writes


@pytest.mark.parametrize(
    "part,field,value",
    [
        ("service", "generation", 4),
        ("service", "desired_state", "present"),
        ("action", "id", "replacement"),
        ("operation", "workflow_run_id", "replacement"),
        ("operation", "state", "succeeded"),
        ("execution", "plan_sha256", "b" * 64),
    ],
)
def test_changed_catalog_action_prevents_dispatch(setup, part, field, value):
    c, api, _, catalog, *_ = setup
    catalog[part][field] = value
    with pytest.raises(Rejected):
        c.install()
    assert not api.writes


@pytest.mark.parametrize(
    "field", ["id", "trust", "tags", "boundary", "inline", "attached", "managed_policies", "created_at"]
)
def test_role_incarnation_and_all_authority_are_pinned_on_each_read(setup, field):
    c, api, *_ = setup
    api.value["role"][field] = "changed"
    with pytest.raises(Rejected, match="authority_changed"):
        c.install()
    assert not api.writes


@pytest.mark.parametrize("policy", [runner_policy(), {"Statement": []}])
def test_unowned_policy_cannot_be_adopted_even_when_exact(setup, policy):
    c, api, *_ = setup
    api.value["runner_fence"] = policy
    with pytest.raises(Rejected, match="unowned"):
        c.install()
    with pytest.raises(Rejected, match="preexisting"):
        select(setup)
    assert not api.writes


@pytest.mark.parametrize("policy", [None, {"Statement": []}])
def test_observed_policy_loss_is_refused_without_repair(setup, policy):
    c, api, *_ = setup
    assert c.install()
    api.value["runner_fence"] = policy
    with pytest.raises(Rejected):
        restart(setup).install()
    assert len(api.writes) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema", True),
        ("state", "complete"),
        ("policy_sha256", "0" * 64),
        ("target_sha256", "0" * 64),
        ("binding", {}),
        ("target", {}),
    ],
)
def test_changed_journal_never_reaches_iam(setup, field, value):
    _, api, saved, *_ = setup
    journal = deepcopy(saved[-1])
    journal[field] = value
    with pytest.raises(Rejected, match="journal_changed"):
        restart(setup, journal=journal)
    assert api.reads == 0 and not api.writes


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "shared-runner"),
        ("arn", "foreign"),
        ("id", "replaced"),
        ("tags", {}),
        ("attached", ["extra"]),
    ],
)
def test_journal_cannot_select_a_foreign_or_shared_role(setup, field, value):
    c, api, saved, *_ = setup
    selected = deepcopy(c.selected)
    selected["role"][field] = value
    journal = deepcopy(saved[-1])
    journal.update(target=selected, target_sha256=checksum(selected))
    with pytest.raises(Rejected, match="selection_scope"):
        restart(setup, journal=journal, selected=selected)
    assert api.reads == 0 and not api.writes


@pytest.mark.parametrize(
    "fault",
    [
        "state_digest",
        "backend_digest",
        "null_version",
        "extra_receipt",
        "stale_state",
        "stale_iam",
        "reversed",
        "backend",
        "serial",
        "lineage",
        "tainted",
        "state_role",
        "role_id",
        "boundary_id",
        "boundary_document",
        "access",
        "association",
    ],
)
def test_target_selection_refuses_incomplete_stale_or_mismatched_state(setup, fault):
    c, api, _, _, state, backend, observation, _ = setup
    if fault == "state_digest":
        observation["state_sha256"] = "0" * 64
    elif fault == "backend_digest":
        observation["backend_sha256"] = "0" * 64
    elif fault == "null_version":
        observation["version_id"] = "null"
    elif fault == "extra_receipt":
        observation["ignored"] = True
    elif fault in {"stale_state", "stale_iam"}:
        target = observation if fault == "stale_state" else api.value
        target["started_at"] = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    elif fault == "reversed":
        observation["started_at"] = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    elif fault == "backend":
        backend["key"] = "shared/state"
    elif fault == "serial":
        state["serial"] = -1
    elif fault == "lineage":
        state["lineage"] = 1
    elif fault == "tainted":
        state["resources"][0]["instances"][0]["status"] = "tainted"
    elif fault == "state_role":
        state["resources"][0]["instances"][0]["attributes"]["name"] = "shared"
    elif fault == "role_id":
        api.value["role"]["id"] = "AROA" + "Z" * 17
    elif fault == "boundary_id":
        next(iter(api.value["role"]["managed_policies"].values()))["id"] = "replaced"
    elif fault == "boundary_document":
        next(iter(api.value["role"]["managed_policies"].values()))["document"] = {}
    elif fault == "access":
        api.value["role"]["inline"] = {}
    elif fault == "association":
        state["resources"][3]["instances"][0]["attributes"]["namespace"] = "other"
    with pytest.raises(Rejected):
        select(setup)
    assert not api.writes and c.journal["state"] == "prepared"


@pytest.mark.parametrize("point", ["intent", "dispatched", "observed"])
def test_persistence_failure_cannot_duplicate_a_policy_dispatch(setup, point):
    c, api, saved, *_ = setup
    save = c.save

    def failing(record):
        if record["state"] == point:
            raise OSError("disk full")
        save(record)

    c.save = failing
    with pytest.raises(OSError):
        c.install()
    assert len(api.writes) == (1 if point == "observed" else 0)
    # The same in-memory controller remains conservative even without a restart.
    c.save = save
    c.install()
    assert len(api.writes) <= 1


def test_guard_is_rechecked_after_durable_dispatch_before_iam(setup):
    c, api, saved, catalog, *_ = setup
    save = c.save

    def change_action(record):
        save(record)
        if record["state"] == "dispatched":
            catalog["service"]["desired_state"] = "present"

    c.save = change_action
    with pytest.raises(Rejected):
        c.install()
    assert saved[-1]["state"] == "dispatched" and not api.writes


def test_authority_changed_during_intent_is_rechecked_before_dispatch(setup):
    c, api, saved, *_ = setup
    save = c.save

    def change_role(record):
        save(record)
        if record["state"] == "intent":
            api.value["role"]["id"] = "replaced"

    c.save = change_role
    with pytest.raises(Rejected, match="authority_changed"):
        c.install()
    assert saved[-1]["state"] == "intent" and not api.writes


def test_old_target_can_only_resume_an_existing_journal_with_fresh_current_reads(setup):
    c, api, saved, *_ = setup
    selected = deepcopy(c.selected)
    selected["selected_at"] = selected["state_observation"]["started_at"] = (
        datetime.now(UTC) - timedelta(days=1)
    ).isoformat()
    with pytest.raises(Rejected):
        RunnerFence(
            c.binding,
            selected,
            api,
            c.guard,
            c.save,
            state_reader=c.state_reader,
            association_reader=c.association_reader,
        )
    journal = deepcopy(saved[-1])
    journal.update(target=selected, target_sha256=checksum(selected))
    resumed = restart(setup, journal=journal, selected=selected)
    assert resumed.install()


@pytest.fixture
def wire(setup):
    c, mock, *_ = setup
    role = c.selected["role"]
    boundary_arn, boundary = next(iter(role["managed_policies"].items()))
    calls = []
    faults = {}

    def call(args):
        calls.append(list(args))
        verb = args[1]
        if verb in faults:
            fault = faults[verb]
            if isinstance(fault, Exception):
                faults.pop(verb)
                raise fault
            return deepcopy(fault)
        if verb == "get-role":
            return {
                "Role": {
                    "RoleName": role["name"],
                    "Arn": role["arn"],
                    "RoleId": role["id"],
                    "CreateDate": role["created_at"],
                    "Path": role["path"],
                    "AssumeRolePolicyDocument": role["trust"],
                    "MaxSessionDuration": role["max_session"],
                    "PermissionsBoundary": role["boundary"],
                }
            }
        if verb == "list-role-policies":
            return {"PolicyNames": ["ServiceAccess"] + ([POLICY_NAME] if mock.value["runner_fence"] else [])}
        if verb == "get-role-policy":
            return {
                "PolicyDocument": mock.value["runner_fence"]
                if args[-1] == POLICY_NAME
                else role["inline"]["ServiceAccess"]
            }
        if verb == "list-role-tags":
            return {"Tags": [{"Key": k, "Value": v} for k, v in role["tags"].items()]}
        if verb == "list-attached-role-policies":
            return {"AttachedPolicies": []}
        if verb == "get-policy":
            assert args[-1] == boundary_arn
            return {"Policy": {"PolicyId": boundary["id"], "DefaultVersionId": "v1"}}
        if verb == "get-policy-version":
            return {
                "PolicyVersion": {
                    "IsDefaultVersion": True,
                    "VersionId": "v1",
                    "Document": boundary["document"],
                }
            }
        if verb == "put-role-policy":
            return {}
        pytest.fail(f"unexpected API: {verb}")

    return AwsRunnerFenceApi(call, role["name"], AwsFailure), calls, faults


def test_aws_adapter_reads_exact_role_authority_without_ecr_or_sts(setup, wire):
    c, *_ = setup
    api, calls, _ = wire
    current = api.snapshot()
    assert current["role"] == c.selected["role"] and current["runner_fence"] is None
    assert all(args[0] == "iam" and args[1].startswith(("get-", "list-")) for args in calls)
    assert all("--no-paginate" in args for args in calls if args[1].startswith("list-"))


def test_aws_adapter_writes_only_exact_policy_once_and_does_not_retry(wire):
    api, calls, faults = wire
    faults["put-role-policy"] = TimeoutExpired("mock IAM", 1)
    with pytest.raises(TimeoutExpired):
        api.put(runner_policy())
    assert len(calls) == 1
    assert calls[0][:-1] == [
        "iam",
        "put-role-policy",
        "--role-name",
        api.role_name,
        "--policy-name",
        POLICY_NAME,
        "--policy-document",
    ]
    assert json.loads(calls[0][-1]) == runner_policy()
    with pytest.raises(Rejected):
        api.put({"Statement": []})
    assert len(calls) == 1


@pytest.mark.parametrize(
    "verb,key,values,code",
    [
        ("list-role-policies", "PolicyNames", ["ServiceAccess", "ServiceAccess"], "duplicate_policy"),
        ("list-role-tags", "Tags", [{"Key": "ServiceId", "Value": "a"}] * 2, "duplicate_tag"),
        (
            "list-attached-role-policies",
            "AttachedPolicies",
            [{"PolicyArn": "same"}] * 2,
            "duplicate_attachment",
        ),
    ],
)
def test_aws_role_collector_refuses_duplicate_authority(wire, verb, key, values, code):
    api, _, faults = wire
    faults[verb] = {key: values}
    with pytest.raises(Rejected, match=code):
        api.snapshot()


@pytest.mark.parametrize(
    "verb,key",
    [
        ("list-role-policies", "PolicyNames"),
        ("list-role-tags", "Tags"),
        ("list-attached-role-policies", "AttachedPolicies"),
    ],
)
def test_aws_role_collector_refuses_incomplete_authority_lists(wire, verb, key):
    api, calls, faults = wire
    faults[verb] = {key: [], "IsTruncated": True}
    with pytest.raises(Rejected, match="incomplete_list"):
        api.snapshot()
    assert all(not args[1].startswith("put-") for args in calls)


def test_read_timeout_retries_reads_only_and_shared_publisher_collector_preserves_shape(setup, wire):
    c, *_ = setup
    api, calls, faults = wire
    faults["get-role"] = TimeoutExpired("mock IAM", 1)
    assert api.snapshot()["role"] == c.selected["role"]
    assert sum(args[1] == "get-role" for args in calls) == 2
    role, inline = AwsFenceApi(api.call, api.role_name, "unused", AwsFailure)._role_snapshot()
    assert role == c.selected["role"] and inline == role["inline"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("version_id", "replacement"),
        ("state_sha256", "0" * 64),
        ("backend_sha256", "0" * 64),
        ("started_at", "2020-01-01T00:00:00Z"),
    ],
)
def test_restart_requires_fresh_unchanged_latest_state_before_any_write(setup, field, value):
    c, api, *_ = setup
    state = c.state_reader()
    state[field] = value
    c.state_reader = lambda: deepcopy(state)
    with pytest.raises(Rejected):
        restart(setup).install()
    assert not api.writes


def test_adapter_refuses_shared_role_before_any_aws_call():
    calls = []
    with pytest.raises(Rejected, match="adapter_scope"):
        AwsRunnerFenceApi(lambda args: calls.append(args), "shared-operator", AwsFailure)
    assert calls == []
