"""Observe external ALB routing, target denial, replacement and owned withdrawal."""

import hashlib
import ipaddress
import json
import socket
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from platform_core.cloud_bootstrap import aws, run, write_private
from platform_core.cloud_delivery import APPS, apply, ensure_owned, get, kube
from platform_core.cloud_routing import (
    ACCOUNT,
    DIRECTORY,
    NAMESPACE,
    application_network,
    binding,
    check_identity,
)
from platform_core.operator_terraform import PROFILES, environment, optional_aws, paths, selected
from platform_core.operator_terraform import apply as terraform_apply
from platform_core.operator_terraform import plan as terraform_plan
from platform_core.rollout import NotHealthy
from platform_core.routing_contract import binding_name, tags


def public_url(hostname):
    if not hostname.startswith("idp-public-") or not hostname.endswith(".us-east-1.elb.amazonaws.com"):
        raise RuntimeError("public_route_hostname_not_selected")
    addresses = {row[4][0] for row in socket.getaddrinfo(hostname, 80, type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise RuntimeError("public_route_did_not_resolve_to_public_addresses")
    return "http://" + hostname


def target_health(arn):
    return aws(["elbv2", "describe-target-health", "--target-group-arn", arn], name="public-target-health")[
        "TargetHealthDescriptions"
    ]


def wait_empty(arn, observation, timeout=45):
    deadline = time.monotonic() + timeout
    observation["samples"] = []
    while time.monotonic() < deadline:
        rows = target_health(arn)
        observation["samples"].append(
            {
                "observed_at": datetime.now(UTC).isoformat(),
                "states": [r["TargetHealth"]["State"] for r in rows],
            }
        )
        if rows == []:
            return True
        time.sleep(1)
    return False


def verified_response(url, expected):
    try:
        with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client:
            # An app of a developer answers in its own words, at the path that its developer named.
            if "path" in expected:
                return client.get(url + expected["path"]).status_code == 200
            ready = client.get(url + "/health/ready")
            version = client.get(url + "/version")
        return (
            ready.status_code == version.status_code == 200
            and ready.json()
            == {"service_id": expected["service_id"], "generation": expected["generation"], "status": "ready"}
            and version.json() == expected
        )
    except httpx.RequestError, ValueError:
        return False


def wait_unavailable(url, timeout=30):
    deadline = time.monotonic() + timeout
    with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client:
        while time.monotonic() < deadline:
            try:
                if client.get(url + "/version").status_code == 503:
                    return True
            except httpx.RequestError:
                pass
            time.sleep(1)
    return False


def wait_public(sid, arn, url, expected, previous_ip=None, previous_uid=None, timeout=240):
    from aws_delivery_fixture import wait_active_pod

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pod = wait_active_pod(sid, previous_uid=previous_uid, timeout=60)
        ip = pod["status"]["podIP"]
        rows = target_health(arn)
        ready = [
            (x["Target"]["Id"], x["Target"]["Port"]) for x in rows if x["TargetHealth"]["State"] == "healthy"
        ]
        current = get("targetgroupbinding", binding_name(sid), APPS)
        if (
            ready == [(ip, 8080)]
            and (
                previous_ip is None
                or previous_ip == ip
                or all(x["Target"]["Id"] != previous_ip for x in rows)
            )
            and current
            and current.get("status", {}).get("observedGeneration") == current["metadata"]["generation"]
            and verified_response(url, expected)
        ):
            return pod
        time.sleep(2)
    raise NotHealthy("public_route_not_at_expected_target_and_response")


def execute(sid, mode):
    review = terraform_plan("routing", sid, mode)
    result = terraform_apply("routing", sid, review["plan_sha256"])
    if not result["success"]:
        raise RuntimeError("public_route_original_terraform_writer_requires_reconciliation")
    return result


def forbidden(result):
    return result.returncode != 0 and "forbidden" in result.stderr.casefold()


def delete_owned(value):
    current = get(value["kind"], value["metadata"]["name"], value["metadata"]["namespace"])
    if current is None:
        raise RuntimeError("public_fixture_object_disappeared_before_owned_delete")
    ensure_owned(value)
    kube(
        [
            "delete",
            "-f",
            "-",
            "--raw",
            "/apis/elbv2.k8s.aws/v1beta1/namespaces/"
            + APPS
            + "/targetgroupbindings/"
            + value["metadata"]["name"],
        ],
        value={
            "apiVersion": "v1",
            "kind": "DeleteOptions",
            "preconditions": {"uid": current["metadata"]["uid"]},
        },
        name="public-binding-delete",
    )
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if get(value["kind"], value["metadata"]["name"], APPS) is None:
            return
        time.sleep(1)
    raise RuntimeError("public_target_binding_finalizer_requires_reconciliation")


def run_check(journal, journal_path, expected, image_digest, on_verified=None):
    sid = journal["service_id"]
    path = Path(journal["directory"]) / "public-routing-observation.json"
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "protocol": "HTTP",
        "public_endpoint_verified": False,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
    }

    def require(label, condition):
        result["checks"][label] = bool(condition)
        write_private(path, result)
        if not condition:
            raise RuntimeError("unproven_public_routing_" + label)

    result["registrar_identity"] = check_identity()
    journal["public_routing_active"] = True
    write_private(journal_path, journal)
    network = json.loads((DIRECTORY / "network.json").read_text())
    variables, _ = selected("routing", sid)
    timer = time.monotonic()
    result["route_submission_started_at"] = datetime.now(UTC).isoformat()
    created = execute(sid, "create")
    result["create"] = created
    directory, _ = paths("routing", sid)
    output = json.loads(
        run(
            ["terraform", "-chdir=" + PROFILES["routing"], "output", "-json"],
            env=environment(directory),
            name="public-route-output",
        )
    )
    route = output["route"]["value"]
    write_private(Path(journal["directory"]) / "public-route.json", route)
    url = public_url(route["hostname"])
    result["hostname_sha256"] = hashlib.sha256(route["hostname"].encode()).hexdigest()
    lb = aws(
        ["elbv2", "describe-load-balancers", "--load-balancer-arns", route["load_balancer_arn"]],
        name="public-owned-lb",
    )["LoadBalancers"]
    require(
        "internet_facing_alb_in_two_selected_subnets",
        len(lb) == 1
        and lb[0]["Type"] == "application"
        and lb[0]["Scheme"] == "internet-facing"
        and lb[0]["VpcId"] == network["vpc_id"]
        and {s["SubnetId"] for s in lb[0]["AvailabilityZones"]} == set(network["public_subnet_ids"])
        and lb[0]["SecurityGroups"] == [route["frontend_security_group_id"]],
    )
    observed_tags = aws(
        [
            "elbv2",
            "describe-tags",
            "--resource-arns",
            route["load_balancer_arn"],
            route["target_group_arn"],
            route["denial_target_group_arn"],
        ],
        name="public-route-tags",
    )["TagDescriptions"]
    by_arn = {r["ResourceArn"]: {t["Key"]: t["Value"] for t in r["Tags"]} for r in observed_tags}
    require(
        "positive_and_wrong_tag_groups_are_exactly_owned",
        by_arn
        == {
            route["load_balancer_arn"]: tags(variables),
            route["target_group_arn"]: tags(variables),
            route["denial_target_group_arn"]: tags(variables) | {"Cluster": "idp-denial"},
        },
    )
    net = application_network(sid, network)
    target = binding(sid, route, network, variables["account_id"])
    for value in [net, target]:
        ensure_owned(value)
        apply(value)
    first = wait_public(sid, route["target_group_arn"], url, expected)
    result["first_verified_public_response_at"] = datetime.now(UTC).isoformat()
    result["route_submission_to_verified_response_seconds"] = time.monotonic() - timer
    result["endpoint_response"] = expected
    result["public_endpoint_verified"] = True
    require(
        "external_http_health_and_baked_version_match_current_ready_ip_target",
        first["status"]["containerStatuses"][0]["imageID"].endswith("@" + image_digest),
    )
    require(
        "binding_omits_controller_managed_security_group_rules",
        "networking" not in get("targetgroupbinding", binding_name(sid), APPS)["spec"],
    )
    denials = {}
    for kind in ["secrets", "roles"]:
        denied = kube(
            [
                "get",
                kind,
                "-n",
                APPS,
                "--as=system:serviceaccount:" + NAMESPACE + ":" + ACCOUNT,
                "-o",
                "name",
            ],
            name="registrar-denied-" + kind,
            check=False,
        )
        denials[kind] = forbidden(denied)
    denied = kube(
        [
            "create",
            "service",
            "clusterip",
            "denied-" + sid[:8],
            "--tcp=80:8080",
            "-n",
            APPS,
            "--dry-run=server",
            "--as=system:serviceaccount:" + NAMESPACE + ":" + ACCOUNT,
        ],
        name="registrar-denied-service-create",
        check=False,
    )
    denials["service_create"] = forbidden(denied)
    result["registrar_kubernetes_denials"] = denials
    require("registrar_cannot_read_secrets_rbac_or_create_services", all(denials.values()))
    negative = json.loads(json.dumps(target))
    negative["metadata"]["name"] += "-denied"
    negative["spec"]["targetGroupARN"] = route["denial_target_group_arn"]
    ensure_owned(negative)
    apply(negative)
    deadline = time.monotonic() + 90
    denial = False
    while time.monotonic() < deadline:
        logs = kube(
            ["logs", "deployment/" + ACCOUNT, "-n", NAMESPACE, "--since=5m"], name="registrar-wrong-tag-log"
        ).stdout
        for line in logs.splitlines():
            if (
                negative["metadata"]["name"] in line
                and "RegisterTargets" in line
                and "AccessDenied" in line
                and route["denial_target_group_arn"] in line
                and "assumed-role/" + ACCOUNT + "/" in line
            ):
                denial = True
                result["wrong_tag_denial_log_sha256"] = hashlib.sha256(line.encode()).hexdigest()
        if denial:
            break
        time.sleep(2)
    require(
        "actual_registrar_register_targets_denied_on_matching_name_wrong_tag",
        denial and target_health(route["denial_target_group_arn"]) == [],
    )
    delete_owned(negative)
    from aws_delivery_fixture import wait_active_pod

    old = wait_active_pod(sid)
    timer = time.monotonic()
    fault = datetime.now(UTC)
    kube(
        ["delete", "-f", "-", "--raw", "/api/v1/namespaces/" + APPS + "/pods/" + old["metadata"]["name"]],
        value={"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": {"uid": old["metadata"]["uid"]}},
        name="public-inject-pod-loss",
    )
    replacement = wait_public(
        sid,
        route["target_group_arn"],
        url,
        expected,
        previous_ip=old["status"]["podIP"],
        previous_uid=old["metadata"]["uid"],
    )
    require(
        "pod_loss_replaced_uid_and_verified_current_public_target_response",
        replacement["metadata"]["uid"] != old["metadata"]["uid"]
        and replacement["status"]["containerStatuses"][0]["imageID"].endswith("@" + image_digest),
    )
    result["public_pod_recovery"] = {
        "injected_at": fault.isoformat(),
        "verified_at": datetime.now(UTC).isoformat(),
        "seconds": time.monotonic() - timer,
        "pod_ip_changed": replacement["status"]["podIP"] != old["status"]["podIP"],
        "original_uid": old["metadata"]["uid"],
        "replacement_uid": replacement["metadata"]["uid"],
    }
    write_private(path, result)
    # Completion must observe a live route; withdrawal only follows a successful callback.
    if on_verified is not None:
        result["workflow_completion"] = on_verified(route, url)
        write_private(path, result)
    withdrawal_timer = time.monotonic()
    result["target_withdrawal"] = {"binding_delete_started_at": datetime.now(UTC).isoformat()}
    delete_owned(target)
    require(
        "binding_finalizer_withdraws_all_application_targets",
        wait_empty(route["target_group_arn"], result["target_withdrawal"]),
    )
    result["target_withdrawal"].update(
        empty_verified_at=datetime.now(UTC).isoformat(), seconds=time.monotonic() - withdrawal_timer
    )
    require("public_listener_returns_unavailable_after_target_withdrawal", wait_unavailable(url))
    ensure_owned(net)
    kube(
        ["delete", "networkpolicy", net["metadata"]["name"], "-n", APPS, "--wait=true", "--timeout=30s"],
        name="public-remove-network",
    )
    removed = execute(sid, "delete")
    result["delete"] = removed
    require(
        "route_state_empty_and_original_version_backed_up",
        removed["after_state"]["tracked_resource_count"] == 0
        and removed["before_state"]["backup_verified"]
        and removed["after_state"]["backup_verified"],
    )
    require(
        "owned_load_balancer_and_both_target_groups_absent",
        optional_aws(
            ["elbv2", "describe-load-balancers", "--load-balancer-arns", route["load_balancer_arn"]],
            "LoadBalancerNotFound",
            directory,
        )
        is None
        and all(
            optional_aws(
                ["elbv2", "describe-target-groups", "--target-group-arns", route[k]],
                "TargetGroupNotFound",
                directory,
            )
            is None
            for k in ["target_group_arn", "denial_target_group_arn"]
        ),
    )
    require(
        "owned_frontend_group_and_binding_absent",
        optional_aws(
            ["ec2", "describe-security-groups", "--group-ids", route["frontend_security_group_id"]],
            "InvalidGroup.NotFound",
            directory,
        )
        is None
        and get("targetgroupbinding", binding_name(sid), APPS) is None,
    )
    result.update(
        finished_at=datetime.now(UTC).isoformat(),
        success=all(result["checks"].values()),
        limits=[
            "The operator created a disposable HTTP sample route; no TLS, platform API exposure or automated developer lifecycle is established.",
            "Two successful external requests are point observations, not continuous availability or a performance guarantee.",
            "Pod-loss recovery includes target health propagation; no independent manual baseline or actual billed charges are measured.",
            "Disposable route resources were removed; the shared registrar, cluster and working environment remain retained pending explicit final teardown approval.",
        ],
    )
    write_private(path, result)
    journal["public_routing_active"] = False
    write_private(journal_path, journal)
    return result
