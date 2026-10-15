mock_provider "aws" {}
variables {
  account_id                      = "111122223333"
  node_security_group_id          = "sg-node"
  control_plane_security_group_id = "sg-control"
  owner                           = "test-owner"
  expires_at                      = "2026-10-20T00:00:00Z"
}
run "only_register_tagged_targets" {
  command = plan
  assert {
    condition = (
      jsondecode(aws_iam_role_policy.access.policy).Statement[1].Action == ["elasticloadbalancing:RegisterTargets", "elasticloadbalancing:DeregisterTargets"] &&
      jsondecode(aws_iam_role_policy.access.policy).Statement[1].Condition.StringEquals["aws:ResourceTag/Cluster"] == "idp-development" &&
      jsondecode(aws_iam_policy.boundary.policy).Statement[2].Effect == "Deny" &&
      !contains(jsondecode(aws_iam_policy.boundary.policy).Statement[2].NotAction, "elasticloadbalancing:CreateLoadBalancer")
    )
    error_message = "The registrar must never acquire load balancer creation authority."
  }
}
run "one_service_account_can_obtain_the_role" {
  command = plan
  assert {
    condition = (
      aws_eks_pod_identity_association.controller.namespace == "idp-routing" &&
      aws_eks_pod_identity_association.controller.service_account == "idp-target-registrar" &&
      !aws_eks_pod_identity_association.controller.disable_session_tags &&
      jsondecode(aws_iam_role.controller.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-service-account"] == "idp-target-registrar"
    )
    error_message = "Only the selected cluster namespace and service account may assume this role."
  }
}
run "webhook_is_control_plane_to_node_only" {
  command = plan
  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.webhook.from_port == 9443 &&
      aws_vpc_security_group_ingress_rule.webhook.to_port == 9443 &&
      aws_vpc_security_group_ingress_rule.webhook.security_group_id == var.node_security_group_id &&
      aws_vpc_security_group_ingress_rule.webhook.referenced_security_group_id == var.control_plane_security_group_id &&
      aws_vpc_security_group_egress_rule.webhook.security_group_id == var.control_plane_security_group_id &&
      aws_vpc_security_group_egress_rule.webhook.referenced_security_group_id == var.node_security_group_id
    )
    error_message = "Webhook access must use the two exact security groups and TCP 9443."
  }
}
