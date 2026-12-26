"""Bound the routing controller and each operator-owned public HTTP route."""

import json
from uuid import UUID

from platform_core.cloud_bootstrap import PRIVATE, aws
from platform_core.publication import comparable_policy
from platform_core.runner_contract import Rejected

NAMESPACE = "idp-routing"
ACCOUNT = "idp-target-registrar"
SHARED = "routing-controller"
READS = [
    "elasticloadbalancing:DescribeLoadBalancers",
    "elasticloadbalancing:DescribeTargetGroups",
    "elasticloadbalancing:DescribeTargetHealth",
    "elasticloadbalancing:DescribeTargetGroupAttributes",
    "elasticloadbalancing:DescribeTags",
    "elasticloadbalancing:DescribeListeners",
    "ec2:DescribeInstances",
    "ec2:DescribeNetworkInterfaces",
    "ec2:DescribeSecurityGroups",
    "ec2:DescribeSubnets",
    "ec2:DescribeVpcs",
    "ec2:DescribeAvailabilityZones",
]
WRITES = ["elasticloadbalancing:RegisterTargets", "elasticloadbalancing:DeregisterTargets"]
ADDRESSES = {
    SHARED: {
        "aws_iam_policy.boundary",
        "aws_iam_role.controller",
        "aws_iam_role_policy.access",
        "aws_eks_pod_identity_association.controller",
        "aws_vpc_security_group_ingress_rule.webhook",
        "aws_vpc_security_group_egress_rule.webhook",
    },
    "routing": {
        "aws_security_group.frontend",
        "aws_vpc_security_group_ingress_rule.http",
        "aws_vpc_security_group_ingress_rule.application",
        "aws_vpc_security_group_egress_rule.application",
        "aws_lb.public",
        "aws_lb_target_group.application",
        "aws_lb_target_group.denial",
        "aws_lb_listener.http",
    },
}


def name(sid):
    if str(UUID(sid)) != sid:
        raise Rejected("canonical_routing_service_id")
    return "idp-public-" + sid.replace("-", "")[:20]


def binding_name(sid):
    name(sid)
    return "route-" + sid.replace("-", "")[:20]


def contract(account):
    condition = {"StringEquals": {"aws:RequestedRegion": "us-east-1"}}
    grants = [
        {
            "Sid": "ReadRegionalRouting",
            "Effect": "Allow",
            "Action": READS,
            "Resource": ["*"],
            "Condition": condition,
        },
        {
            "Sid": "RegisterOwnedTargets",
            "Effect": "Allow",
            "Action": WRITES,
            "Resource": [f"arn:aws:elasticloadbalancing:us-east-1:{account}:targetgroup/idp-public-*/*"],
            "Condition": {
                "StringEquals": {
                    "aws:RequestedRegion": "us-east-1",
                    "aws:ResourceTag/Project": "idp",
                    "aws:ResourceTag/ManagedBy": "terraform",
                    "aws:ResourceTag/Cluster": "idp-development",
                }
            },
        },
    ]
    access = {"Version": "2012-10-17", "Statement": grants}
    boundary = {
        "Version": "2012-10-17",
        "Statement": grants
        + [
            {
                "Sid": "DenyOtherAuthority",
                "Effect": "Deny",
                "Resource": ["*"],
                "NotAction": READS + WRITES + ["sts:GetCallerIdentity"],
            }
        ],
    }
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "pods.eks.amazonaws.com"},
                "Action": ["sts:AssumeRole", "sts:TagSession"],
                "Condition": {
                    "StringEquals": {
                        "aws:RequestTag/eks-cluster-name": "idp-development",
                        "aws:RequestTag/kubernetes-namespace": NAMESPACE,
                        "aws:RequestTag/kubernetes-service-account": ACCOUNT,
                    }
                },
            }
        ],
    }
    return {"access": access, "boundary": boundary, "trust": trust}


def parameters(profile, sid, foundation):
    network = json.loads((PRIVATE / "routing/network.json").read_text())
    common = {k: foundation[k] for k in ["account_id", "owner", "expires_at"]}
    common["node_security_group_id"] = network["node_security_group_id"]
    if profile == SHARED:
        if sid is not None:
            raise Rejected("shared_routing_identity_has_no_service")
        return common | {"control_plane_security_group_id": network["control_plane_security_group_id"]}
    name(sid)
    return common | {k: network[k] for k in ["vpc_id", "public_subnet_ids"]} | {"service_id": sid}


def tags(variables, service=True):
    result = {"Project": "idp", "ManagedBy": "terraform", "Cluster": "idp-development"}
    result |= {k: variables[k] for k in ["owner", "expires_at"]}
    result["Owner"] = result.pop("owner")
    result["ExpiresAt"] = result.pop("expires_at")
    if service:
        result["ServiceId"] = variables["service_id"]
    return result


def validate(plan, profile, variables, mode, partial=False):
    from platform_core.operator_terraform import expected_addresses

    if profile == SHARED and mode != "create":
        raise Rejected("shared_routing_teardown_requires_owner_approval")
    rows = plan.get("resource_changes", [])
    if not expected_addresses(rows, ADDRESSES[profile], mode, partial):
        raise Rejected("routing_plan_addresses")
    if any(
        x["type"] != x["address"].split(".")[0] or x["change"]["actions"] not in [[mode], ["no-op"]]
        for x in rows
    ):
        raise Rejected("routing_plan_actions")
    by_address = {x["address"]: x for x in rows}
    side = "before" if mode == "delete" else "after"
    values = {address: row["change"][side] for address, row in by_address.items()}
    expressions = {
        x["address"]: x.get("expressions", {})
        for x in plan.get("configuration", {}).get("root_module", {}).get("resources", [])
    }

    def require(value):
        if not value:
            raise Rejected("routing_resource_scope")

    def ref(address, key, target, attribute="id", singleton=False):
        value = values[address].get(key)
        if target not in values:  # Only possible in a partial destroy.
            require(value)
        elif mode != "delete" and by_address[address]["change"].get("after_unknown", {}).get(key):
            references = expressions.get(address, {}).get(key, {}).get("references", [])
            require(target + "." + attribute in references)
        else:
            expected = values[target].get(attribute)
            require(expected is not None and value == ([expected] if singleton else expected))

    if profile == SHARED:
        expected = contract(variables["account_id"])
        role = values["aws_iam_role.controller"]
        policy = values["aws_iam_policy.boundary"]
        inline = values["aws_iam_role_policy.access"]
        require(
            role["name"] == ACCOUNT
            and role["max_session_duration"] == 3600
            and role["force_detach_policies"] is False
        )
        require(policy["name"] == ACCOUNT + "-boundary" and inline["name"] == "RegisterOwnedTargets")
        for actual, wanted in [
            (role["assume_role_policy"], expected["trust"]),
            (policy["policy"], expected["boundary"]),
            (inline["policy"], expected["access"]),
        ]:
            require(comparable_policy(json.loads(actual)) == comparable_policy(wanted))
        require(role["tags"] == policy["tags"] == tags(variables, False))
        ref("aws_iam_role.controller", "permissions_boundary", "aws_iam_policy.boundary", "arn")
        require(inline["role"] == ACCOUNT)
        association = values["aws_eks_pod_identity_association.controller"]
        require(
            association["cluster_name"] == "idp-development"
            and association["namespace"] == NAMESPACE
            and association["service_account"] == ACCOUNT
            and association["disable_session_tags"] is False
            and association["tags"] == tags(variables, False)
        )
        ref("aws_eks_pod_identity_association.controller", "role_arn", "aws_iam_role.controller", "arn")
        for kind, source, dest in [("ingress", "node", "control_plane"), ("egress", "control_plane", "node")]:
            rule = values[f"aws_vpc_security_group_{kind}_rule.webhook"]
            require(
                rule["security_group_id"] == variables[source + "_security_group_id"]
                and rule["referenced_security_group_id"] == variables[dest + "_security_group_id"]
                and rule["ip_protocol"] == "tcp"
                and rule["from_port"] == rule["to_port"] == 9443
            )
            require(
                not rule.get("cidr_ipv4") and not rule.get("cidr_ipv6") and not rule.get("prefix_list_id")
            )
    else:
        expected_name = name(variables["service_id"])
        expected_tags = tags(variables)
        # A partial destroy lists fewer resources. Whatever it lists still has to pass its own checks.
        if sg := values.get("aws_security_group.frontend"):
            require(sg["name"] == expected_name and sg["tags"] == expected_tags)
            require(sg["vpc_id"] == variables["vpc_id"])
            for key, port, cidrs, groups in [
                ("ingress", 80, ["0.0.0.0/0"], []),
                ("egress", 8080, [], [variables["node_security_group_id"]]),
            ]:
                for rule in sg.get(key) or []:
                    require(
                        rule["protocol"] == "tcp"
                        and rule["from_port"] == rule["to_port"] == port
                        and rule.get("cidr_blocks", []) == cidrs
                        and rule.get("security_groups", []) == groups
                        and not rule.get("ipv6_cidr_blocks")
                        and not rule.get("prefix_list_ids")
                        and not rule.get("self")
                    )
        if lb := values.get("aws_lb.public"):
            require(lb["name"] == expected_name and lb["tags"] == expected_tags)
            require(
                lb["internal"] is False
                and lb["load_balancer_type"] == "application"
                and lb["ip_address_type"] == "ipv4"
                and lb["enable_deletion_protection"] is False
                and lb["drop_invalid_header_fields"] is True
                and lb["desync_mitigation_mode"] == "strictest"
            )
            require(set(lb["subnets"]) == set(variables["public_subnet_ids"]) and len(lb["subnets"]) == 2)
            ref("aws_lb.public", "security_groups", "aws_security_group.frontend", singleton=True)
        denied_name = "idp-public-deny-" + variables["service_id"].replace("-", "")[:16]
        for address, group_name, group_tags in [
            ("aws_lb_target_group.application", expected_name, expected_tags),
            ("aws_lb_target_group.denial", denied_name, expected_tags | {"Cluster": "idp-denial"}),
        ]:
            if group := values.get(address):
                require(group["name"] == group_name and group["tags"] == group_tags)
                require(group["vpc_id"] == variables["vpc_id"])
                require(
                    group["target_type"] == "ip" and group["port"] == 8080 and group["protocol"] == "HTTP"
                )
        if tg := values.get("aws_lb_target_group.application"):
            health = tg["health_check"][0]
            require(
                tg["deregistration_delay"] == "5"
                and health["path"] == variables["health_path"]
                and health["matcher"] == "200"
                and health["interval"] == 5
                and health["timeout"] == 2
                and health["healthy_threshold"] == health["unhealthy_threshold"] == 2
            )
        if listener := values.get("aws_lb_listener.http"):
            require(listener["port"] == 80 and listener["protocol"] == "HTTP")
            ref("aws_lb_listener.http", "load_balancer_arn", "aws_lb.public", "arn")
            action = listener["default_action"][0]
            require(len(listener["default_action"]) == 1 and action["type"] == "forward")
            unknown = (
                by_address["aws_lb_listener.http"]["change"]
                .get("after_unknown", {})
                .get("default_action", [{}])[0]
                .get("target_group_arn")
                if mode != "delete"
                else False
            )
            require(
                (
                    unknown
                    and "aws_lb_target_group.application.arn"
                    in json.dumps(expressions.get("aws_lb_listener.http", {}))
                )
                or (
                    not unknown
                    and action.get("target_group_arn") is not None
                    and (tg is None or action["target_group_arn"] == tg.get("arn"))
                )
            )
        for kind, suffix, port in [
            ("ingress", "http", 80),
            ("ingress", "application", 8080),
            ("egress", "application", 8080),
        ]:
            address = f"aws_vpc_security_group_{kind}_rule.{suffix}"
            if address not in values:
                continue
            rule = values[address]
            require(
                rule["ip_protocol"] == "tcp"
                and rule["from_port"] == rule["to_port"] == port
                and not rule.get("cidr_ipv6")
                and not rule.get("prefix_list_id")
            )
            if suffix == "http":
                ref(address, "security_group_id", "aws_security_group.frontend")
                require(rule["cidr_ipv4"] == "0.0.0.0/0" and not rule.get("referenced_security_group_id"))
            else:
                require(not rule.get("cidr_ipv4"))
                if kind == "ingress":
                    require(rule["security_group_id"] == variables["node_security_group_id"])
                    ref(address, "referenced_security_group_id", "aws_security_group.frontend")
                else:
                    ref(address, "security_group_id", "aws_security_group.frontend")
                    require(rule["referenced_security_group_id"] == variables["node_security_group_id"])
    return [{"address": x["address"], "actions": x["change"]["actions"]} for x in rows]


def collisions(profile, variables, changes, directory):
    from platform_core.operator_terraform import optional_aws

    actions = {x["address"]: x["actions"] for x in changes}
    if profile == SHARED:
        for address, args in [
            ("aws_iam_role.controller", ["iam", "get-role", "--role-name", ACCOUNT]),
            (
                "aws_iam_policy.boundary",
                [
                    "iam",
                    "get-policy",
                    "--policy-arn",
                    f"arn:aws:iam::{variables['account_id']}:policy/{ACCOUNT}-boundary",
                ],
            ),
        ]:
            if actions[address] == ["create"] and optional_aws(args, "NoSuchEntity", directory):
                raise Rejected("untracked_routing_identity")
        if actions["aws_eks_pod_identity_association.controller"] == ["create"]:
            rows = aws(
                [
                    "eks",
                    "list-pod-identity-associations",
                    "--cluster-name",
                    "idp-development",
                    "--namespace",
                    NAMESPACE,
                    "--service-account",
                    ACCOUNT,
                ],
                name="routing-identity-collision",
            )
            if rows.get("nextToken") or rows["associations"]:
                raise Rejected("untracked_routing_association")
    else:
        for address, args, absence in [
            (
                "aws_lb.public",
                ["elbv2", "describe-load-balancers", "--names", name(variables["service_id"])],
                "LoadBalancerNotFound",
            ),
            (
                "aws_lb_target_group.application",
                ["elbv2", "describe-target-groups", "--names", name(variables["service_id"])],
                "TargetGroupNotFound",
            ),
            (
                "aws_lb_target_group.denial",
                [
                    "elbv2",
                    "describe-target-groups",
                    "--names",
                    "idp-public-deny-" + variables["service_id"].replace("-", "")[:16],
                ],
                "TargetGroupNotFound",
            ),
        ]:
            if actions[address] == ["create"] and optional_aws(args, absence, directory):
                raise Rejected("untracked_public_route")
        if actions["aws_security_group.frontend"] == ["create"]:
            rows = aws(
                [
                    "ec2",
                    "describe-security-groups",
                    "--filters",
                    "Name=group-name,Values=" + name(variables["service_id"]),
                    "Name=vpc-id,Values=" + variables["vpc_id"],
                ],
                name="routing-group-collision",
            )
            if rows["SecurityGroups"]:
                raise Rejected("untracked_public_security_group")


def deletion_guard(sid):
    from platform_core.cloud_delivery import APPS, get

    if get("customresourcedefinition", "targetgroupbindings.elbv2.k8s.aws") and get(
        "targetgroupbinding", binding_name(sid), APPS
    ):
        raise Rejected("remove_target_binding_before_public_route")
