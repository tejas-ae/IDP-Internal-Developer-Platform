mock_provider "aws" {
  mock_resource "aws_eks_cluster" {
    defaults = { certificate_authority = [{ data = "dGVzdC1jZXJ0aWZpY2F0ZQ==" }] }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/mock-role" }
  }
  mock_resource "aws_launch_template" {
    defaults = { id = "lt-0123456789abcdef0", latest_version = 1 }
  }
  mock_data "aws_availability_zones" {
    defaults = { zone_ids = ["use1-az1", "use1-az2"] }
  }
}

override_resource {
  target = aws_iam_role.addon["cni"]
  values = { arn = "arn:aws:iam::111122223333:role/idp-development-cni" }
}

override_resource {
  target = aws_iam_role.addon["storage"]
  values = { arn = "arn:aws:iam::111122223333:role/idp-development-storage" }
}

variables {
  account_id             = "111122223333"
  state_bucket_name      = "idp-state-0123456789ab"
  owner                  = "Test operator"
  expires_at             = "2026-10-21T16:00:00Z"
  operator_principal_arn = "arn:aws:iam::111122223333:user/test-operator"
  operator_cidrs         = ["203.0.113.10/32"]
  node_ami_release       = "1.36.4-20261003"
  addon_versions = {
    vpc-cni                = "v1.22.4-eksbuild.3"
    kube-proxy             = "v1.36.0-eksbuild.25"
    coredns                = "v1.14.7-eksbuild.10"
    eks-pod-identity-agent = "v1.3.10-eksbuild.3"
    aws-ebs-csi-driver     = "v1.67.0-eksbuild.1"
  }
}

run "explicit_access_and_private_nodes" {
  command = apply

  assert {
    condition = (
      aws_eks_cluster.main.access_config[0].authentication_mode == "API" &&
      !aws_eks_cluster.main.access_config[0].bootstrap_cluster_creator_admin_permissions &&
      aws_eks_access_entry.operator.principal_arn == var.operator_principal_arn &&
      aws_eks_access_policy_association.operator.access_scope[0].type == "cluster" &&
      aws_eks_cluster.main.vpc_config[0].endpoint_private_access &&
      aws_eks_cluster.main.vpc_config[0].endpoint_public_access &&
      toset(aws_eks_cluster.main.vpc_config[0].public_access_cidrs) == toset(var.operator_cidrs) &&
      aws_eks_cluster.main.upgrade_policy[0].support_type == "STANDARD"
    )
    error_message = "Cluster administration must be explicit and public API access must use the private operator allowlist."
  }

  assert {
    condition = (
      aws_launch_template.node.metadata_options[0].http_tokens == "required" &&
      aws_launch_template.node.metadata_options[0].http_put_response_hop_limit == 1 &&
      aws_launch_template.node.metadata_options[0].instance_metadata_tags == "disabled" &&
      one(aws_launch_template.node.block_device_mappings).ebs[0].encrypted &&
      one(aws_launch_template.node.block_device_mappings).ebs[0].delete_on_termination &&
      toset(aws_eks_node_group.main.instance_types) == toset(["m7i.large"]) &&
      toset(aws_eks_node_group.main.subnet_ids) == toset([aws_subnet.private["use1-az1"].id]) &&
      aws_eks_node_group.main.scaling_config[0].desired_size == 1 &&
      aws_eks_node_group.main.scaling_config[0].max_size == 2 &&
      aws_eks_node_group.main.update_config[0].update_strategy == "MINIMAL" &&
      toset(aws_launch_template.node.vpc_security_group_ids) == toset([aws_security_group.node.id])
    )
    error_message = "Use one private reviewed node, encrypted disposable root storage, and IMDSv2 without ordinary-pod metadata access."
  }

  assert {
    condition = (
      !aws_eks_cluster.main.bootstrap_self_managed_addons &&
      jsondecode(aws_eks_addon.cni.configuration_values).enableNetworkPolicy == "true" &&
      jsondecode(aws_eks_addon.cni.configuration_values).env.NETWORK_POLICY_ENFORCING_MODE == "strict" &&
      length(aws_eks_addon.dns) == 0 && length(aws_eks_addon.storage) == 0
    )
    error_message = "Strict network enforcement starts before ordinary addons; system policies must precede CoreDNS/storage."
  }

  assert {
    condition = alltrue([
      for name, role in aws_iam_role.addon :
      jsondecode(role.assume_role_policy).Statement[0].Principal.Service == "pods.eks.amazonaws.com" &&
      toset(jsondecode(role.assume_role_policy).Statement[0].Action) == toset(["sts:AssumeRole", "sts:TagSession"]) &&
      jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/eks-cluster-arn"] == "arn:aws:eks:us-east-1:111122223333:cluster/idp-development" &&
      jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-namespace"] == "kube-system" &&
      jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-service-account"] == local.addon_accounts[name].service_account
    ])
    error_message = "Addon sessions must match the exact cluster, namespace and service account."
  }
}

run "ordinary_addons_after_system_policies" {
  command = apply
  variables { system_addons_enabled = true }

  assert {
    condition = (
      length(aws_eks_addon.dns) == 1 && length(aws_eks_addon.storage) == 1 &&
      jsondecode(aws_eks_addon.dns[0].configuration_values).replicaCount == 1 &&
      one(aws_eks_addon.storage[0].pod_identity_association).service_account == "ebs-csi-controller-sa" &&
      one(aws_eks_addon.storage[0].pod_identity_association).role_arn == aws_iam_role.addon["storage"].arn
    )
    error_message = "Use one DNS replica and the dedicated storage identity in this single-node demonstration."
  }
}

run "reject_internet_api_allowlist" {
  command = plan
  variables { operator_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.operator_cidrs]
}

run "reject_root_cluster_principal" {
  command = plan
  variables { operator_principal_arn = "arn:aws:iam::111122223333:root" }
  expect_failures = [var.operator_principal_arn]
}

run "reject_other_account_cluster_principal" {
  command = plan
  variables { operator_principal_arn = "arn:aws:iam::444455556666:user/outsider" }
  expect_failures = [var.operator_principal_arn]
}

run "reject_unpinned_addon" {
  command = plan
  variables {
    addon_versions = {
      vpc-cni                = "latest"
      kube-proxy             = "v1.36.0-eksbuild.25"
      coredns                = "v1.14.7-eksbuild.10"
      eks-pod-identity-agent = "v1.3.10-eksbuild.3"
      aws-ebs-csi-driver     = "v1.67.0-eksbuild.1"
    }
  }
  expect_failures = [var.addon_versions]
}

run "reject_other_node_release" {
  command = plan
  variables { node_ami_release = "1.35.9-20261003" }
  expect_failures = [var.node_ami_release]
}
