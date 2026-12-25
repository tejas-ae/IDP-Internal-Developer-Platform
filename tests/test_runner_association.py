# ruff: noqa: F811
"""Mocked AWS observations; no live cluster or credential enforcement is tested."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from test_delete_guard import case  # noqa: F401
from test_runner_fence import restart, select, setup  # noqa: F401

from platform_core.runner_association import CLUSTER, REGION, RunnerAssociationReader, association_read
from platform_core.runner_contract import Rejected


def summaries(details):
    return [
        {
            k: v
            for k, v in d.items()
            if k
            in {"associationId", "associationArn", "clusterName", "namespace", "serviceAccount", "ownerArn"}
        }
        for d in details
    ]


def replace_details(value, rows):
    for k in ("details_before", "details_after"):
        value[k] = deepcopy(rows)
    for k in ("summaries_before", "summaries_after", "summaries_final"):
        value[k] = summaries(rows)
    return value


def extra(value, *, same_role=False, target=False):
    row = deepcopy(value["details_before"][0])
    aid = "a-" + "b" * 17
    row.update(
        associationId=aid,
        associationArn=row["associationArn"].rsplit("/", 1)[0] + "/" + aid,
        namespace="other-work",
        serviceAccount="other-account",
    )
    original_role = row["roleArn"]
    if not same_role:
        row["roleArn"] = original_role.rsplit("/", 1)[0] + "/other-role"
    if target:
        row["targetRoleArn"] = original_role
    return row


@pytest.fixture
def wire(setup):
    c, *_ = setup
    value = c.association_reader()
    details = deepcopy(value["details_before"])
    calls = []
    faults = {}

    def call(args):
        calls.append(list(args))
        assert args[0] == "eks" and args[1] in {
            "list-pod-identity-associations",
            "describe-pod-identity-association",
        }
        assert args[args.index("--cluster-name") + 1] == CLUSTER
        assert args[args.index("--region") + 1] == REGION
        if args[1] in faults:
            result = faults[args[1]]
            if isinstance(result, Exception):
                raise result
            return result(args) if callable(result) else deepcopy(result)
        if args[1] == "list-pod-identity-associations":
            return {"associations": summaries(details)}
        return {
            "association": deepcopy(
                next(v for v in details if v["associationId"] == args[args.index("--association-id") + 1])
            )
        }

    return RunnerAssociationReader(call, value["account"]), details, calls, faults


def test_unfiltered_complete_details_are_read_twice_and_guard_the_single_deny(setup, wire):
    c, api, saved, *_ = setup
    reader, _, calls, _ = wire
    c.association_reader = reader.collect
    assert c.install() and c.install() and len(api.writes) == 1
    assert saved[-1]["schema"] == 2 and saved[-1]["target"]["association"] == c.selected["association"]
    assert sum(a[1] == "list-pod-identity-associations" for a in calls) % 3 == 0
    assert all("--namespace" not in a and "--service-account" not in a for a in calls)
    assert all("--no-paginate" in a for a in calls if a[1].startswith("list-"))


def test_a_further_service_does_not_make_the_proof_slower(setup, wire):
    """Every service adds a link. One after another, three services already took twenty seconds."""
    reader, details, _, faults = wire
    for letter in "bcdef":
        row = extra({"details_before": details})
        row["associationId"] = "a-" + letter * 17
        row["associationArn"] = row["associationArn"].rsplit("/", 1)[0] + "/" + row["associationId"]
        details.append(row | {"namespace": "work-" + letter})
    # Nobody gets an answer before every question is on its way.
    everyone = Barrier(len(details), timeout=5)

    def answer(args):
        everyone.wait()
        wanted = args[args.index("--association-id") + 1]
        return {"association": deepcopy(next(d for d in details if d["associationId"] == wanted))}

    faults["describe-pod-identity-association"] = answer
    found = reader.collect()
    assert found["details_before"] == found["details_after"] == details


@pytest.mark.parametrize(
    "fault",
    [
        "same_role",
        "target_role",
        "same_service_account",
        "different_tags",
        "missing_selected",
        "different_incarnation",
        "addon_owned",
        "session_tags_disabled",
        "policy",
        "external_id",
        "target",
        "unknown_field",
        "malformed_target",
        "future_modified",
    ],
)
def test_unowned_changed_or_reused_association_refuses_selection_and_dispatch(setup, fault):
    c, api, *_ = setup
    value = c.association_reader()
    rows = deepcopy(value["details_before"])
    if fault in {"same_role", "target_role", "same_service_account"}:
        row = extra(value, same_role=fault == "same_role", target=fault == "target_role")
        if fault == "same_service_account":
            row["namespace"], row["serviceAccount"] = rows[0]["namespace"], rows[0]["serviceAccount"]
        rows.append(row)
    elif fault == "different_tags":
        rows[0]["tags"]["ServiceId"] = "foreign"
    elif fault == "missing_selected":
        rows = []
    elif fault == "different_incarnation":
        rows = [extra(value, same_role=True)]
    elif fault == "addon_owned":
        rows[0]["ownerArn"] = "arn:aws:eks:us-east-1:111122223333:addon/foreign"
    elif fault == "session_tags_disabled":
        rows[0]["disableSessionTags"] = True
    elif fault == "policy":
        rows[0]["policy"] = "{}"
    elif fault == "external_id":
        rows[0]["externalId"] = "unexpected"
    elif fault == "target":
        rows[0]["targetRoleArn"] = rows[0]["roleArn"]
    elif fault == "unknown_field":
        rows[0]["unreviewedAuthority"] = True
    elif fault == "malformed_target":
        rows.append({**extra(value), "targetRoleArn": {"hidden": rows[0]["roleArn"]}})
    else:
        rows[0]["modifiedAt"] = (datetime.now(UTC) + timedelta(seconds=6)).isoformat()
    replace_details(value, rows)
    c.association_reader = lambda: deepcopy(value)
    with pytest.raises(Rejected):
        select(setup)
    with pytest.raises(Rejected):
        c.install()
    assert api.writes == []


@pytest.mark.parametrize(
    "fault",
    [
        "wrong_cluster",
        "wrong_region",
        "wrong_account",
        "stale",
        "future",
        "reversed",
        "list_changed",
        "detail_changed",
        "missing_detail",
        "duplicate_detail",
        "duplicate_summary",
    ],
)
def test_incomplete_or_changed_inventory_refuses_before_deny(setup, fault):
    c, api, *_ = setup
    value = c.association_reader()
    if fault == "wrong_cluster":
        value["cluster"] = "other"
    elif fault == "wrong_region":
        value["region"] = "us-west-2"
    elif fault == "wrong_account":
        value["account"] = "999999999999"
    elif fault == "stale":
        value["started_at"] = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    elif fault == "future":
        value["observed_at"] = (datetime.now(UTC) + timedelta(seconds=6)).isoformat()
    elif fault == "reversed":
        value["started_at"] = (datetime.now(UTC) + timedelta(seconds=2)).isoformat()
    elif fault == "list_changed":
        value["summaries_final"].append(summaries([extra(value)])[0])
    elif fault == "detail_changed":
        value["details_after"][0]["modifiedAt"] = datetime.now(UTC).isoformat()
    elif fault == "missing_detail":
        value["details_after"] = []
    elif fault == "duplicate_detail":
        value["details_after"] *= 2
    else:
        value["summaries_before"] *= 2
    c.association_reader = lambda: deepcopy(value)
    with pytest.raises(Rejected):
        c.install()
    assert api.writes == []


def test_added_reuse_during_durable_dispatch_is_rechecked_before_put(setup):
    c, api, saved, *_ = setup
    value = c.association_reader()
    save = c.save
    c.association_reader = lambda: deepcopy(value)

    def changed(record):
        save(record)
        if record["state"] == "dispatched":
            replace_details(value, [value["details_before"][0], extra(value, same_role=True)])

    c.save = changed
    with pytest.raises(Rejected, match="role_reused"):
        c.install()
    assert saved[-1]["state"] == "dispatched" and api.writes == []


def test_restart_after_uncertain_write_refuses_new_reuse_without_resending(setup):
    c, api, saved, *_ = setup
    api.lost = True
    with pytest.raises(TimeoutError):
        c.install()
    value = c.association_reader()
    replace_details(value, [value["details_before"][0], extra(value, target=True)])
    c.association_reader = lambda: deepcopy(value)
    with pytest.raises(Rejected, match="role_reused"):
        restart(setup).install()
    assert len(api.writes) == 1 and saved[-1]["state"] == "dispatched"


@pytest.mark.parametrize("state", ["prepared", "intent", "dispatched", "observed"])
def test_version_one_runner_journals_refuse_without_rewrite_or_api(setup, state):
    c, api, saved, *_ = setup
    record = deepcopy(saved[-1])
    record.update(schema=1, state=state)
    original = json.dumps(record, sort_keys=True)
    saved_before = deepcopy(saved)
    with pytest.raises(Rejected, match="journal_changed"):
        restart(setup, journal=record)
    assert (
        json.dumps(record, sort_keys=True) == original
        and saved == saved_before
        and api.reads == 0
        and api.writes == []
    )


@pytest.mark.parametrize("change", ["cluster", "namespace", "account", "extra_statement"])
def test_state_matching_broad_trust_cannot_substitute_for_exact_runner_scope(setup, change):
    c, api, _, _, state, _, _, _ = setup
    policy = deepcopy(api.value["role"]["trust"])
    condition = policy["Statement"][0]["Condition"]["StringEquals"]
    if change == "cluster":
        condition["aws:RequestTag/eks-cluster-arn"] = "*"
    elif change == "namespace":
        condition["aws:RequestTag/kubernetes-namespace"] = "*"
    elif change == "account":
        condition["aws:RequestTag/eks-cluster-arn"] = (
            "arn:aws:eks:us-east-1:999999999999:cluster/idp-development"
        )
    else:
        policy["Statement"].append(
            {"Effect": "Allow", "Principal": {"AWS": "*"}, "Action": ["sts:AssumeRole"]}
        )
    api.value["role"]["trust"] = policy
    state["resources"][0]["instances"][0]["attributes"]["assume_role_policy"] = json.dumps(policy)
    with pytest.raises(Rejected, match="trust_scope"):
        select(setup)
    assert not api.writes


def test_complete_pagination_includes_unrelated_associations_without_hiding_them(setup, wire):
    c, *_ = setup
    reader, details, calls, faults = wire
    details.append(extra(c.association_reader()))

    def paged(args):
        if "--next-token" in args:
            assert args[-1] == "opaque-page"
            return {"associations": summaries(details[1:])}
        return {"associations": summaries(details[:1]), "nextToken": "opaque-page"}

    faults["list-pod-identity-associations"] = paged
    value = reader.collect()
    assert len(association_read(value, reader.account)) == 2
    assert len(calls) == 10


@pytest.mark.parametrize(
    "fault",
    [
        "repeat_token",
        "page_limit",
        "duplicate_page",
        "incomplete",
        "empty_token",
        "invalid_detail",
        "unavailable",
    ],
)
def test_pagination_and_api_uncertainty_never_become_empty_success(wire, fault):
    reader, details, calls, faults = wire
    if fault == "repeat_token":
        faults["list-pod-identity-associations"] = {"associations": [], "nextToken": "repeat"}
    elif fault == "page_limit":
        faults["list-pod-identity-associations"] = lambda args: {
            "associations": [],
            "nextToken": "p" + str(len(calls)),
        }
    elif fault == "duplicate_page":
        faults["list-pod-identity-associations"] = {"associations": summaries(details), "nextToken": "repeat"}
    elif fault == "incomplete":
        faults["list-pod-identity-associations"] = {"associations": [], "IsTruncated": True}
    elif fault == "empty_token":
        faults["list-pod-identity-associations"] = {"associations": [], "nextToken": ""}
    elif fault == "invalid_detail":
        faults["describe-pod-identity-association"] = {"association": {}}
    else:
        faults["describe-pod-identity-association"] = TimeoutError("simulated response lost")
    with pytest.raises((Rejected, TimeoutError)):
        reader.collect()
    assert all(args[1].startswith(("list-", "describe-")) for args in calls)
