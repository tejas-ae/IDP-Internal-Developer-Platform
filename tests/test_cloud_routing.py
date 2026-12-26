"""Routing privilege and ownership checks before any AWS write."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from platform_core import cloud_routing as routing
from platform_core.operator_terraform import valid_target, validate_plan
from platform_core.routing_contract import ACCOUNT, ADDRESSES, NAMESPACE, binding_name, contract, name, tags
from platform_core.runner_contract import Rejected

SID = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
ACCOUNT_ID = "111122223333"
NETWORK = {
    "vpc_id": "vpc-test",
    "public_subnet_ids": ["subnet-a", "subnet-b"],
    "public_subnet_cidrs": ["10.42.0.0/24", "10.42.1.0/24"],
    "node_security_group_id": "sg-node",
    "control_plane_security_group_id": "sg-control",
}


def plan(profile, unknown=False):
    variables = dict(account_id=ACCOUNT_ID, owner="test-owner", expires_at="2026-10-20T00:00:00Z")
    variables["node_security_group_id"] = NETWORK["node_security_group_id"]
    values = {}
    if profile == "routing-controller":
        variables["control_plane_security_group_id"] = NETWORK["control_plane_security_group_id"]
        policies = contract(ACCOUNT_ID)
        values = {
            "aws_iam_policy.boundary": dict(
                name=ACCOUNT + "-boundary",
                arn="boundary-arn",
                policy=json.dumps(policies["boundary"]),
                tags=tags(variables, False),
            ),
            "aws_iam_role.controller": dict(
                name=ACCOUNT,
                arn="role-arn",
                max_session_duration=3600,
                force_detach_policies=False,
                permissions_boundary="boundary-arn",
                assume_role_policy=json.dumps(policies["trust"]),
                tags=tags(variables, False),
            ),
            "aws_iam_role_policy.access": dict(
                name="RegisterOwnedTargets", role=ACCOUNT, policy=json.dumps(policies["access"])
            ),
            "aws_eks_pod_identity_association.controller": dict(
                cluster_name="idp-development",
                namespace=NAMESPACE,
                service_account=ACCOUNT,
                role_arn="role-arn",
                disable_session_tags=False,
                tags=tags(variables, False),
            ),
        }
        for direction, target, source in [
            ("ingress", "sg-node", "sg-control"),
            ("egress", "sg-control", "sg-node"),
        ]:
            values[f"aws_vpc_security_group_{direction}_rule.webhook"] = dict(
                security_group_id=target,
                referenced_security_group_id=source,
                ip_protocol="tcp",
                from_port=9443,
                to_port=9443,
            )
    else:
        variables |= {k: NETWORK[k] for k in ["vpc_id", "public_subnet_ids"]}
        variables |= {"service_id": SID, "health_path": "/health/ready"}
        common = dict(name=name(SID), vpc_id=NETWORK["vpc_id"], tags=tags(variables))
        tg = common | dict(
            arn="target-arn",
            target_type="ip",
            port=8080,
            protocol="HTTP",
            deregistration_delay="5",
            health_check=[
                dict(
                    path=variables["health_path"],
                    matcher="200",
                    interval=5,
                    timeout=2,
                    healthy_threshold=2,
                    unhealthy_threshold=2,
                )
            ],
        )
        values = {
            "aws_security_group.frontend": common | dict(id="sg-frontend", ingress=[], egress=[]),
            "aws_lb.public": common
            | dict(
                arn="load-balancer-arn",
                internal=False,
                load_balancer_type="application",
                ip_address_type="ipv4",
                enable_deletion_protection=False,
                drop_invalid_header_fields=True,
                desync_mitigation_mode="strictest",
                subnets=NETWORK["public_subnet_ids"],
                security_groups=["sg-frontend"],
            ),
            "aws_lb_target_group.application": tg,
            "aws_lb_target_group.denial": tg
            | dict(
                name="idp-public-deny-" + SID.replace("-", "")[:16],
                tags=tags(variables) | {"Cluster": "idp-denial"},
            ),
            "aws_lb_listener.http": dict(
                load_balancer_arn="load-balancer-arn",
                port=80,
                protocol="HTTP",
                default_action=[dict(type="forward", target_group_arn="target-arn")],
            ),
            "aws_vpc_security_group_ingress_rule.http": dict(
                security_group_id="sg-frontend",
                ip_protocol="tcp",
                from_port=80,
                to_port=80,
                cidr_ipv4="0.0.0.0/0",
            ),
            "aws_vpc_security_group_ingress_rule.application": dict(
                security_group_id="sg-node",
                ip_protocol="tcp",
                from_port=8080,
                to_port=8080,
                referenced_security_group_id="sg-frontend",
            ),
            "aws_vpc_security_group_egress_rule.application": dict(
                security_group_id="sg-frontend",
                ip_protocol="tcp",
                from_port=8080,
                to_port=8080,
                referenced_security_group_id="sg-node",
            ),
        }
    result = dict(
        terraform_version="1.15.8",
        variables={k: {"value": v} for k, v in variables.items()},
        resource_changes=[
            dict(
                address=a, type=a.split(".")[0], change=dict(actions=["create"], after=v, before=deepcopy(v))
            )
            for a, v in values.items()
        ],
    )
    if unknown:
        row = next(x for x in result["resource_changes"] if x["address"] == "aws_lb_listener.http")
        row["change"]["after"]["default_action"][0].pop("target_group_arn")
        row["change"]["after_unknown"] = {"default_action": [{"target_group_arn": True}]}
        result["configuration"] = {
            "root_module": {
                "resources": [
                    {
                        "address": row["address"],
                        "expressions": {
                            "default_action": {"references": ["aws_lb_target_group.application.arn"]}
                        },
                    }
                ]
            }
        }
    return result, variables


@pytest.mark.parametrize("profile", ["routing", "routing-controller"])
def test_exact_route_and_registrar_scope(profile):
    value, variables = plan(profile)
    assert len(validate_plan(value, profile, variables, "create")) == len(ADDRESSES[profile])


@pytest.mark.parametrize(
    "field,value",
    [
        ("subnets", ["subnet-foreign", "subnet-b"]),
        ("internal", True),
        ("security_groups", ["sg-foreign"]),
        ("load_balancer_type", "network"),
    ],
)
def test_reject_changed_frontend(field, value):
    candidate, variables = plan("routing")
    next(x for x in candidate["resource_changes"] if x["address"] == "aws_lb.public")["change"]["after"][
        field
    ] = value
    with pytest.raises(Rejected):
        validate_plan(candidate, "routing", variables, "create")


@pytest.mark.parametrize("profile", ["routing", "routing-controller"])
@pytest.mark.parametrize("fault", ["extra", "replace", "wide_port", "wrong_tag"])
def test_plans_cannot_expand_privileges(profile, fault):
    value, variables = plan(profile)
    if fault == "extra":
        value["resource_changes"].append(deepcopy(value["resource_changes"][0]))
    elif fault == "replace":
        value["resource_changes"][0]["change"]["actions"] = ["delete", "create"]
    elif fault == "wide_port":
        next(x for x in value["resource_changes"] if "_rule." in x["address"])["change"]["after"][
            "to_port"
        ] = 65535
    else:
        value["resource_changes"][0]["change"]["after"]["tags"]["Project"] = "foreign"
    with pytest.raises(Rejected):
        validate_plan(value, profile, variables, "create")


def destroy_plan(*addresses):
    value, variables = plan("routing")
    value["resource_changes"] = [r for r in value["resource_changes"] if r["address"] in addresses]
    for row in value["resource_changes"]:
        row["change"]["actions"] = ["delete"]
    return value, variables


@pytest.mark.parametrize("gone", sorted(ADDRESSES["routing"]))
def test_a_removal_may_destroy_what_an_earlier_run_left_of_a_route(gone):
    value, variables = destroy_plan(*(ADDRESSES["routing"] - {gone}))
    with pytest.raises(Rejected, match="routing_plan_addresses"):
        validate_plan(value, "routing", variables, "delete")
    assert len(validate_plan(value, "routing", variables, "delete", partial=True)) == 7


@pytest.mark.parametrize(
    "left,field,foreign",
    [
        ("aws_security_group.frontend", "vpc_id", "vpc-foreign"),
        ("aws_lb.public", "name", "foreign"),
        ("aws_lb_target_group.application", "tags", {}),
        ("aws_lb_target_group.denial", "name", name(SID)),
        ("aws_lb_listener.http", "port", 443),
        ("aws_vpc_security_group_ingress_rule.http", "to_port", 65535),
        ("aws_vpc_security_group_ingress_rule.application", "security_group_id", "sg-foreign"),
        ("aws_vpc_security_group_egress_rule.application", "cidr_ipv4", "0.0.0.0/0"),
    ],
)
def test_the_last_route_resource_still_has_to_belong_to_the_service(left, field, foreign):
    value, variables = destroy_plan(left)
    assert len(validate_plan(value, "routing", variables, "delete", partial=True)) == 1
    value["resource_changes"][0]["change"]["before"][field] = foreign
    with pytest.raises(Rejected, match="routing_resource_scope"):
        validate_plan(value, "routing", variables, "delete", partial=True)


def test_a_partial_route_can_only_be_destroyed():
    value, variables = plan("routing")
    value["resource_changes"].pop()
    with pytest.raises(Rejected, match="routing_plan_addresses"):
        validate_plan(value, "routing", variables, "create", partial=True)


def test_unknown_listener_target_requires_exact_terraform_reference():
    value, variables = plan("routing", unknown=True)
    validate_plan(value, "routing", variables, "create")
    value["configuration"]["root_module"]["resources"][0]["expressions"] = {}
    with pytest.raises(Rejected):
        validate_plan(value, "routing", variables, "create")


def test_shared_registrar_cannot_be_destroyed():
    value, variables = plan("routing-controller")
    with pytest.raises(Rejected, match="owner_approval"):
        validate_plan(value, "routing-controller", variables, "delete")
    assert valid_target("routing-controller", None)
    assert not valid_target("routing-controller", SID)
    assert not valid_target("routing", "../foundation")


def test_controller_has_no_secret_or_aws_creation_authority():
    objects = routing.controller_objects(NETWORK, b"certificate", ["10.42.16.10", "10.42.17.10"])
    rules = [r for o in objects if o["kind"] in {"Role", "ClusterRole"} for r in o["rules"]]
    assert all("secrets" not in r["resources"] and "*" not in r["verbs"] for r in rules)
    assert all(
        not set(r["verbs"]) & {"create", "patch", "update", "delete"}
        for r in rules
        if "services" in r["resources"]
    )
    deployment = next(o for o in objects if o["kind"] == "Deployment")
    pod = deployment["spec"]["template"]["spec"]
    assert "@sha256:" in pod["containers"][0]["image"]
    assert pod["serviceAccountName"] == ACCOUNT
    assert "--watch-namespace=idp-apps" in pod["containers"][0]["args"]
    hook = next(o for o in objects if o["kind"] == "ValidatingWebhookConfiguration")["webhooks"][0]
    assert hook["failurePolicy"] == "Fail"
    assert hook["rules"][0]["resources"] == ["targetgroupbindings"]
    assert hook["namespaceSelector"]["matchLabels"] == {"kubernetes.io/metadata.name": "idp-apps"}
    writes = contract(ACCOUNT_ID)["access"]["Statement"][1]
    assert writes["Condition"]["StringEquals"]["aws:ResourceTag/Cluster"] == "idp-development"
    assert "CreateLoadBalancer" not in json.dumps(contract(ACCOUNT_ID))


def test_certificate_reuse_and_rotation_guard(monkeypatch, tmp_path):
    monkeypatch.setattr(routing, "DIRECTORY", tmp_path)
    secret, first = routing.certificate()
    key = (tmp_path / "webhook-key.pem").read_bytes()
    second_secret, second = routing.certificate()
    assert secret == second_secret and first.serial_number == second.serial_number
    assert (tmp_path / "webhook-key.pem").stat().st_mode & 0o777 == 0o600
    assert second.not_valid_after_utc > datetime.now(UTC) + timedelta(days=89)
    (tmp_path / "webhook-cert.pem").unlink()
    routing.certificate()
    assert key == (tmp_path / "webhook-key.pem").read_bytes()


def test_binding_cannot_refer_to_another_account_or_service():
    arn = f"arn:aws:elasticloadbalancing:us-east-1:{ACCOUNT_ID}:targetgroup/{name(SID)}/1234"
    binding = routing.binding(SID, {"target_group_arn": arn}, NETWORK, ACCOUNT_ID)
    assert binding["metadata"]["name"] == binding_name(SID)
    assert binding["spec"]["targetType"] == "ip" and "networking" not in binding["spec"]
    for other in [arn.replace(ACCOUNT_ID, "999988887777"), arn.replace(name(SID), "idp-public-foreign")]:
        with pytest.raises(RuntimeError):
            routing.binding(SID, {"target_group_arn": other}, NETWORK, ACCOUNT_ID)
    network = routing.application_network(SID, NETWORK)["spec"]
    assert network["egress"] == []
    asked = routing.application_network(SID, NETWORK, outgoing=True)["spec"]
    assert asked["ingress"] == network["ingress"]
    names, public = asked["egress"]
    assert {p["port"] for p in names["ports"]} == {53} and [p["port"] for p in public["ports"]] == [443]
    # Neither this network nor the metadata of the machine can be reached.
    assert {"10.0.0.0/8", "172.16.0.0/12", "169.254.0.0/16"} <= set(public["to"][0]["ipBlock"]["except"])
    assert network["ingress"][0]["ports"] == [{"protocol": "TCP", "port": 8080}]
    assert len(network["ingress"][0]["from"]) == 2


def test_pinned_document_selection_excludes_optional_certificate_objects():
    documents = [
        "apiVersion: apiextensions.k8s.io/v1\nkind: CustomResourceDefinition\nmetadata:\n  name: " + n + "\n"
        for n in ["targetgroupbindings.elbv2.k8s.aws", "ingressclassparams.elbv2.k8s.aws"]
    ]
    optional = "apiVersion: cert-manager.io/v1\nkind: Certificate\nmetadata:\n  name: unrelated\n"
    selected = routing.crd_source("---\n".join([optional, *documents]))
    assert "cert-manager" not in selected
    assert selected.count("kind: CustomResourceDefinition") == 2
    with pytest.raises(RuntimeError, match="duplicate"):
        routing.crd_source("---\n".join(documents + documents))
    with pytest.raises(RuntimeError, match="missing"):
        routing.crd_source(documents[0])


def test_the_load_balancer_asks_where_the_app_of_a_developer_answers():
    value, variables = plan("routing")
    variables["health_path"] = "/healthz"
    value["variables"]["health_path"] = {"value": "/healthz"}
    # A plan that still asks the platform's own path is refused.
    with pytest.raises(Rejected, match="routing_resource_scope"):
        validate_plan(value, "routing", variables, "create")
    row = next(r for r in value["resource_changes"] if r["address"] == "aws_lb_target_group.application")
    row["change"]["after"]["health_check"][0]["path"] = "/healthz"
    assert len(validate_plan(value, "routing", variables, "create")) == len(ADDRESSES["routing"])
