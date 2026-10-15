terraform {
  required_version = "= 1.15.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.68.0" }
  }
  backend "s3" {}
}
variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Use one exact account ID."
  }
}
variable "service_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.service_id))
    error_message = "Use a canonical lowercase service UUID."
  }
}
variable "owner" { type = string }
variable "expires_at" { type = string }
provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}
locals {
  role_name      = "idp-publish-${replace(var.service_id, "-", "")}"
  repository     = "idp/services/${var.service_id}"
  repository_arn = "arn:aws:ecr:us-east-1:${var.account_id}:repository/${local.repository}"
  actions = [
    "ecr:BatchCheckLayerAvailability", "ecr:CompleteLayerUpload", "ecr:InitiateLayerUpload",
    "ecr:UploadLayerPart", "ecr:PutImage", "ecr:BatchGetImage", "ecr:DescribeImages",
    "ecr:DescribeRepositories", "ecr:ListImages", "ecr:GetDownloadUrlForLayer", "ecr:ListTagsForResource",
  ]
  grants = [
    {
      Sid       = "RegistryLogin", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = ["*"]
      Condition = { StringEquals = { "aws:RequestedRegion" = "us-east-1" } }
    },
    {
      Sid       = "PublishOwnImages", Effect = "Allow", Action = local.actions, Resource = [local.repository_arn]
      Condition = { StringEquals = { "aws:RequestedRegion" = "us-east-1" } }
    },
  ]
  access = { Version = "2012-10-17", Statement = local.grants }
  boundary = {
    Version = "2012-10-17"
    Statement = concat(local.grants, [
      {
        Sid = "DenyOtherRepositories", Effect = "Deny", Action = local.actions, NotResource = [local.repository_arn]
      },
      {
        Sid       = "DenyOtherAuthority", Effect = "Deny"
        NotAction = concat(local.actions, ["ecr:GetAuthorizationToken", "sts:GetCallerIdentity"])
        Resource  = ["*"]
      },
    ])
  }
  trust = {
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = "arn:aws:iam::${var.account_id}:oidc-provider/token.actions.githubusercontent.com" }
      Action    = ["sts:AssumeRoleWithWebIdentity"]
      Condition = { StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:tejas-ae@201814263/IDP-Internal-Developer-Platform@1417915690:ref:refs/heads/main"
      } }
    }]
  }
  tags = { Project = "idp", ServiceId = var.service_id, ManagedBy = "terraform", Owner = var.owner, ExpiresAt = var.expires_at }
}
resource "aws_iam_policy" "boundary" {
  name   = "${local.role_name}-boundary"
  policy = jsonencode(local.boundary)
  tags   = local.tags
}
resource "aws_iam_role" "publisher" {
  name                  = local.role_name
  assume_role_policy    = jsonencode(local.trust)
  permissions_boundary  = aws_iam_policy.boundary.arn
  max_session_duration  = 3600
  force_detach_policies = false
  tags                  = local.tags
}
resource "aws_iam_role_policy" "access" {
  name   = "ImagePublication"
  role   = aws_iam_role.publisher.name
  policy = jsonencode(local.access)
}
output "contract" {
  value = {
    role_name  = local.role_name, repository_name = local.repository, repository_arn = local.repository_arn
    trust_json = jsonencode(local.trust), access_json = jsonencode(local.access), boundary_json = jsonencode(local.boundary)
  }
  sensitive = true
}
