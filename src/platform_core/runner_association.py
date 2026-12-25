"""Trusted read-only EKS association inventory for a single-cluster runner role.

Stable inventory is not a lease, credential enforcement or global role-use proof.
"""

import re
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from functools import partial

from platform_core.delete_guard import canonical_uuid, fresh
from platform_core.deletion_inventory import require
from platform_core.parallel import together
from platform_core.publication import comparable_policy

CLUSTER = "idp-development"
REGION = "us-east-1"
SUMMARY = {"associationId", "associationArn", "clusterName", "namespace", "serviceAccount", "ownerArn"}
DETAIL = SUMMARY | {
    "roleArn",
    "targetRoleArn",
    "externalId",
    "policy",
    "disableSessionTags",
    "tags",
    "createdAt",
    "modifiedAt",
}


def runner_trust(service_id, account):
    require(
        canonical_uuid(service_id) and isinstance(account, str) and re.fullmatch(r"[0-9]{12}", account),
        "runner_association_scope",
    )
    return comparable_policy(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "pods.eks.amazonaws.com"},
                    "Action": ["sts:AssumeRole", "sts:TagSession"],
                    "Condition": {
                        "StringEquals": {
                            "aws:RequestTag/eks-cluster-arn": f"arn:aws:eks:{REGION}:{account}:cluster/{CLUSTER}",
                            "aws:RequestTag/kubernetes-namespace": "idp-run-" + service_id.replace("-", ""),
                            "aws:RequestTag/kubernetes-service-account": "terraform",
                        }
                    },
                }
            ],
        }
    )


def timestamp(value):
    try:
        if type(value) in (int, float):
            value = datetime.fromtimestamp(value, UTC)
        else:
            value = datetime.fromisoformat(value)
        require(value.tzinfo is not None, "runner_association_time")
        return value.astimezone(UTC).isoformat()
    except TypeError, ValueError, OverflowError, OSError:
        require(False, "runner_association_time")


def summary_pin(value, account):
    require(isinstance(value, dict) and set(value).issubset(SUMMARY), "runner_association_summary")
    aid = value.get("associationId")
    require(
        isinstance(aid, str)
        and re.fullmatch(r"a-[a-z0-9]{10,40}", aid)
        and value.get("clusterName") == CLUSTER
        and value.get("associationArn")
        == f"arn:aws:eks:{REGION}:{account}:podidentityassociation/{CLUSTER}/{aid}"
        and all(
            isinstance(value.get(k), str)
            and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]|[a-z0-9]", value[k])
            for k in ("namespace", "serviceAccount")
        )
        and len(value["namespace"]) <= 63
        and (value.get("ownerArn") is None or isinstance(value["ownerArn"], str)),
        "runner_association_summary_identity",
    )
    return {k: value.get(k) for k in sorted(SUMMARY)}


def detail_pin(value, account):
    require(isinstance(value, dict) and set(value).issubset(DETAIL), "runner_association_detail")
    result = summary_pin({k: value[k] for k in SUMMARY if k in value}, account)
    require(
        isinstance(value.get("roleArn"), str)
        and bool(re.fullmatch(r"arn:aws:iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]+", value["roleArn"]))
        and all(
            value.get(k) is None or isinstance(value[k], str)
            for k in ("targetRoleArn", "externalId", "policy")
        )
        and (
            not value.get("targetRoleArn")
            or re.fullmatch(r"arn:aws:iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]+", value["targetRoleArn"])
        )
        and type(value.get("disableSessionTags")) is bool
        and isinstance(value.get("tags"), dict)
        and all(isinstance(k, str) and isinstance(v, str) for k, v in value["tags"].items()),
        "runner_association_detail_authority",
    )
    result.update({k: deepcopy(value.get(k)) for k in DETAIL - SUMMARY})
    result["createdAt"], result["modifiedAt"] = (
        timestamp(value.get("createdAt")),
        timestamp(value.get("modifiedAt")),
    )
    require(result["createdAt"] <= result["modifiedAt"], "runner_association_time")
    return result


def inventory(summaries, details, account):
    require(
        isinstance(summaries, list)
        and isinstance(details, list)
        and len(summaries) <= 1000
        and len(details) == len(summaries),
        "runner_association_inventory",
    )
    before, full = {}, {}
    for row in summaries:
        pin = summary_pin(row, account)
        aid = pin["associationId"]
        require(aid not in before, "runner_association_duplicate")
        before[aid] = pin
    for row in details:
        pin = detail_pin(row, account)
        aid = pin["associationId"]
        require(
            aid not in full and aid in before and {k: pin[k] for k in SUMMARY} == before[aid],
            "runner_association_detail_identity",
        )
        full[aid] = pin
    require(set(full) == set(before), "runner_association_inventory")
    return full


def association_read(snapshot, account, now=None):
    now = now or datetime.now(UTC)
    require(
        isinstance(snapshot, dict)
        and snapshot.get("account") == account
        and snapshot.get("cluster") == CLUSTER
        and snapshot.get("region") == REGION,
        "runner_association_foreign_observation",
    )
    fresh(snapshot.get("started_at"), now)
    fresh(snapshot.get("observed_at"), now)
    require(
        datetime.fromisoformat(snapshot["started_at"]) <= datetime.fromisoformat(snapshot["observed_at"]),
        "runner_association_observation_order",
    )
    first = inventory(snapshot["summaries_before"], snapshot["details_before"], account)
    second = inventory(snapshot["summaries_after"], snapshot["details_after"], account)
    require(first == second, "runner_association_changed_during_read")
    require(
        all(datetime.fromisoformat(v["modifiedAt"]) <= now + timedelta(seconds=5) for v in second.values()),
        "runner_association_future_modification",
    )
    require(
        {p["associationId"]: summary_pin(p, account) for p in snapshot["summaries_final"]}
        == {k: {f: v[f] for f in SUMMARY} for k, v in second.items()}
        and len(snapshot["summaries_final"]) == len(second),
        "runner_association_changed_during_read",
    )
    return second


def no_reuse(rows, selected):
    aid = selected["associationId"]
    role = selected["roleArn"]
    require(rows.get(aid) == selected, "runner_association_selected_changed")
    for key, row in rows.items():
        if key != aid:
            require(
                row["roleArn"] != role and row.get("targetRoleArn") != role, "runner_association_role_reused"
            )
            require(
                (row["namespace"], row["serviceAccount"])
                != (selected["namespace"], selected["serviceAccount"]),
                "runner_association_service_account_reused",
            )


def association_target(snapshot, state, role, service_id, account, now=None):
    rows = association_read(snapshot, account, now)
    require(role["trust"] == runner_trust(service_id, account), "runner_association_trust_scope")
    aid = state.get("association_id")
    selected = rows.get(aid)
    name = "idp-run-" + service_id.replace("-", "")
    require(
        selected is not None
        and selected["associationArn"] == state.get("association_arn")
        and selected["clusterName"] == state.get("cluster_name") == CLUSTER
        and selected["namespace"] == state.get("namespace") == name
        and selected["serviceAccount"] == state.get("service_account") == "terraform"
        and selected["roleArn"] == state.get("role_arn") == role["arn"]
        and selected["disableSessionTags"] is state.get("disable_session_tags") is False
        and selected["tags"] == state.get("tags") == role["tags"]
        and all(selected.get(k) in (None, "") for k in ("ownerArn", "targetRoleArn", "externalId", "policy"))
        and all(state.get(k) in (None, "") for k in ("target_role_arn", "external_id", "policy")),
        "runner_association_state_or_owner_changed",
    )
    no_reuse(rows, selected)
    return deepcopy(selected)


class RunnerAssociationReader:
    """Call is a trusted authenticated read-only AWS CLI transport in the selected account."""

    def __init__(self, call, account):
        require(isinstance(account, str) and re.fullmatch(r"[0-9]{12}", account), "runner_association_scope")
        self.call, self.account = call, account

    def summaries(self):
        rows, tokens, token = [], set(), None
        for _ in range(10):
            args = [
                "eks",
                "list-pod-identity-associations",
                "--cluster-name",
                CLUSTER,
                "--max-results",
                "100",
                "--no-paginate",
                "--region",
                REGION,
            ]
            if token is not None:
                args += ["--next-token", token]
            body = self.call(args)
            require(
                isinstance(body, dict)
                and isinstance(body.get("associations"), list)
                and len(body["associations"]) <= 100
                and not any(body.get(k) for k in ("IsTruncated", "Marker", "NextToken")),
                "runner_association_incomplete_list",
            )
            rows.extend(body["associations"])
            pins = [summary_pin(r, self.account)["associationId"] for r in rows]
            require(len(set(pins)) == len(pins), "runner_association_duplicate")
            token = body.get("nextToken")
            if token is None:
                return rows
            require(
                isinstance(token, str) and 0 < len(token) <= 4096 and token not in tokens,
                "runner_association_pagination",
            )
            tokens.add(token)
        require(False, "runner_association_page_limit")

    def details(self, rows):
        """Ask for every link at once. Each service adds one, and their answers have to be fresh together."""
        return together(*(partial(self.detail, row) for row in rows))

    def detail(self, row):
        aid = summary_pin(row, self.account)["associationId"]
        body = self.call(
            [
                "eks",
                "describe-pod-identity-association",
                "--cluster-name",
                CLUSTER,
                "--association-id",
                aid,
                "--region",
                REGION,
            ]
        )
        require(isinstance(body, dict), "runner_association_detail")
        value = body.get("association")
        pin = detail_pin(value, self.account)
        require(pin["associationId"] == aid, "runner_association_detail_identity")
        return value

    def collect(self):
        started = datetime.now(UTC).isoformat()
        first = self.summaries()
        details = self.details(first)
        second = self.summaries()
        after = self.details(second)
        final = self.summaries()
        result = {
            "account": self.account,
            "cluster": CLUSTER,
            "region": REGION,
            "started_at": started,
            "observed_at": datetime.now(UTC).isoformat(),
            "summaries_before": first,
            "details_before": details,
            "summaries_after": second,
            "details_after": after,
            "summaries_final": final,
        }
        association_read(result, self.account)
        return result
