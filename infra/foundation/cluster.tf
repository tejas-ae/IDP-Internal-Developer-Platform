locals {
  cluster_name = "idp-development"
  cluster_arn  = "arn:aws:eks:${var.region}:${var.account_id}:cluster/${local.cluster_name}"
  resource_tags = {
    Project     = "idp"
    Environment = "development"
    Owner       = var.owner
    ExpiresAt   = var.expires_at
    ManagedBy   = "terraform"
  }
}

resource "aws_cloudwatch_log_group" "cluster" {
  name              = "/aws/eks/${local.cluster_name}/cluster"
  retention_in_days = 7
}

resource "aws_eks_cluster" "main" {
  name                          = local.cluster_name
  version                       = var.kubernetes_version
  role_arn                      = aws_iam_role.cluster.arn
  bootstrap_self_managed_addons = false
  enabled_cluster_log_types     = ["api", "audit", "authenticator"]

  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = false
  }

  vpc_config {
    subnet_ids              = [for zone in var.zone_ids : aws_subnet.private[zone].id]
    security_group_ids      = [aws_security_group.control_plane.id]
    endpoint_private_access = true
    endpoint_public_access  = true
    public_access_cidrs     = var.operator_cidrs
  }

  kubernetes_network_config {
    ip_family         = "ipv4"
    service_ipv4_cidr = "172.20.0.0/16"
  }

  upgrade_policy {
    support_type = "STANDARD"
  }

  timeouts {
    create = "40m"
    delete = "40m"
    update = "40m"
  }

  depends_on = [aws_iam_role_policy_attachment.cluster, aws_cloudwatch_log_group.cluster]
}

resource "aws_eks_access_entry" "operator" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = var.operator_principal_arn
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "operator" {
  cluster_name  = aws_eks_cluster.main.name
  principal_arn = aws_eks_access_entry.operator.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}

resource "aws_launch_template" "node" {
  name                   = "idp-development-node"
  description            = "Private EKS worker with encrypted storage and restricted metadata."
  update_default_version = true
  vpc_security_group_ids = [aws_security_group.node.id]

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    http_protocol_ipv6          = "disabled"
    instance_metadata_tags      = "disabled"
  }

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_type           = "gp3"
      volume_size           = 30
      encrypted             = true
      delete_on_termination = true
    }
  }

  dynamic "tag_specifications" {
    for_each = toset(["instance", "volume", "network-interface"])
    content {
      resource_type = tag_specifications.value
      tags          = merge(local.resource_tags, { Name = "idp-development-worker" })
    }
  }
}

resource "aws_eks_node_group" "main" {
  cluster_name    = aws_eks_cluster.main.name
  node_group_name = "idp-development-main"
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = [aws_subnet.private[var.zone_ids[0]].id]
  instance_types  = ["m7i.large"]
  capacity_type   = "ON_DEMAND"
  ami_type        = "AL2023_x86_64_STANDARD"
  version         = var.kubernetes_version
  release_version = var.node_ami_release

  scaling_config {
    desired_size = 1
    min_size     = 1
    max_size     = 2
  }

  update_config {
    max_unavailable = 1
    update_strategy = "MINIMAL"
  }

  launch_template {
    id      = aws_launch_template.node.id
    version = tostring(aws_launch_template.node.latest_version)
  }

  labels = { "idp.platform/role" = "shared" }

  timeouts {
    create = "40m"
    delete = "40m"
    update = "40m"
  }

  depends_on = [
    aws_iam_role_policy_attachment.node,
    aws_eks_access_policy_association.operator,
    aws_eks_addon.cni,
    aws_eks_addon.pod_identity,
    aws_eks_addon.proxy,
    aws_route.private_egress,
    aws_route.public_internet,
    aws_vpc_security_group_ingress_rule.node_from_control_plane,
    aws_vpc_security_group_ingress_rule.control_plane_from_node,
    aws_vpc_security_group_ingress_rule.node_self,
    aws_vpc_security_group_egress_rule.node_https,
    aws_vpc_security_group_egress_rule.node_self,
    aws_vpc_security_group_egress_rule.node_dns,
  ]
}
