terraform {
  required_version = "= 1.15.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.68.0" }
  }
  backend "s3" {}
}
variable "account_id" { type = string }
variable "node_security_group_id" { type = string }
variable "control_plane_security_group_id" { type = string }
variable "owner" { type = string }
variable "expires_at" { type = string }
provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}
locals {
  name = "idp-target-registrar"
  reads = [
    "elasticloadbalancing:DescribeLoadBalancers", "elasticloadbalancing:DescribeTargetGroups",
    "elasticloadbalancing:DescribeTargetHealth", "elasticloadbalancing:DescribeTargetGroupAttributes",
    "elasticloadbalancing:DescribeTags", "elasticloadbalancing:DescribeListeners",
    "ec2:DescribeInstances", "ec2:DescribeNetworkInterfaces", "ec2:DescribeSecurityGroups",
    "ec2:DescribeSubnets", "ec2:DescribeVpcs", "ec2:DescribeAvailabilityZones",
  ]
  writes = ["elasticloadbalancing:RegisterTargets", "elasticloadbalancing:DeregisterTargets"]
  grants = [
    {
      Sid       = "ReadRegionalRouting", Effect = "Allow", Action = local.reads, Resource = ["*"]
      Condition = { StringEquals = { "aws:RequestedRegion" = "us-east-1" } }
    },
    {
      Sid      = "RegisterOwnedTargets", Effect = "Allow", Action = local.writes
      Resource = ["arn:aws:elasticloadbalancing:us-east-1:${var.account_id}:targetgroup/idp-public-*/*"]
      Condition = { StringEquals = {
        "aws:RequestedRegion"       = "us-east-1", "aws:ResourceTag/Project" = "idp",
        "aws:ResourceTag/ManagedBy" = "terraform", "aws:ResourceTag/Cluster" = "idp-development"
      } }
    },
  ]
  access = { Version = "2012-10-17", Statement = local.grants }
  boundary = {
    Version = "2012-10-17"
    Statement = concat(local.grants, [{
      Sid       = "DenyOtherAuthority", Effect = "Deny", Resource = ["*"]
      NotAction = concat(local.reads, local.writes, ["sts:GetCallerIdentity"])
    }])
  }
  trust = {
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow", Principal = { Service = "pods.eks.amazonaws.com" }
      Action = ["sts:AssumeRole", "sts:TagSession"]
      Condition = { StringEquals = {
        "aws:RequestTag/eks-cluster-name"           = "idp-development",
        "aws:RequestTag/kubernetes-namespace"       = "idp-routing",
        "aws:RequestTag/kubernetes-service-account" = local.name
      } }
    }]
  }
  tags = { Project = "idp", ManagedBy = "terraform", Cluster = "idp-development", Owner = var.owner, ExpiresAt = var.expires_at }
}
resource "aws_iam_policy" "boundary" {
  name   = "${local.name}-boundary"
  policy = jsonencode(local.boundary)
  tags   = local.tags
}
resource "aws_iam_role" "controller" {
  name                  = local.name
  assume_role_policy    = jsonencode(local.trust)
  permissions_boundary  = aws_iam_policy.boundary.arn
  max_session_duration  = 3600
  force_detach_policies = false
  tags                  = local.tags
}
resource "aws_iam_role_policy" "access" {
  name   = "RegisterOwnedTargets"
  role   = aws_iam_role.controller.name
  policy = jsonencode(local.access)
}
resource "aws_eks_pod_identity_association" "controller" {
  cluster_name         = "idp-development"
  namespace            = "idp-routing"
  service_account      = local.name
  role_arn             = aws_iam_role.controller.arn
  disable_session_tags = false
  tags                 = local.tags
  depends_on           = [aws_iam_role_policy.access]
}
resource "aws_vpc_security_group_ingress_rule" "webhook" {
  security_group_id            = var.node_security_group_id
  referenced_security_group_id = var.control_plane_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 9443
  to_port                      = 9443
  description                  = "API server to the owned target registration webhook."
}
resource "aws_vpc_security_group_egress_rule" "webhook" {
  security_group_id            = var.control_plane_security_group_id
  referenced_security_group_id = var.node_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 9443
  to_port                      = 9443
  description                  = "API server to the owned target registration webhook."
}
