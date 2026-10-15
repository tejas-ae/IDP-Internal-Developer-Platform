terraform {
  required_version = "= 1.15.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.68.0" }
  }
  backend "s3" {}
}

variable "account_id" { type = string }
variable "state_bucket_name" { type = string }
variable "service_id" { type = string }
variable "owner" {
  type = string
  validation {
    condition     = length(trimspace(var.owner)) > 0 && length(var.owner) <= 80
    error_message = "Record the responsible operator."
  }
}
variable "expires_at" {
  type = string
  validation {
    condition     = can(timecmp(var.expires_at, var.expires_at))
    error_message = "Use an explicit RFC3339 review deadline."
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}

module "access" {
  source            = "../modules/runner-access"
  account_id        = var.account_id
  cluster_name      = "idp-development"
  state_bucket_name = var.state_bucket_name
  service_id        = var.service_id
}

locals {
  selected = module.access.contract
  tags = {
    Project   = "idp"
    ServiceId = var.service_id
    ManagedBy = "terraform"
    Owner     = var.owner
    ExpiresAt = var.expires_at
  }
}

resource "aws_iam_policy" "boundary" {
  name   = "${local.selected.role_name}-boundary"
  policy = local.selected.boundary_json
  tags   = local.tags
}

resource "aws_iam_role" "runner" {
  name                  = local.selected.role_name
  assume_role_policy    = local.selected.trust_json
  permissions_boundary  = aws_iam_policy.boundary.arn
  max_session_duration  = 3600
  force_detach_policies = false
  tags                  = local.tags
}

resource "aws_iam_role_policy" "access" {
  name   = "ServiceAccess"
  role   = aws_iam_role.runner.name
  policy = local.selected.access_json
}

resource "aws_eks_pod_identity_association" "runner" {
  cluster_name         = "idp-development"
  namespace            = local.selected.namespace
  service_account      = "terraform"
  role_arn             = aws_iam_role.runner.arn
  disable_session_tags = false
  tags                 = local.tags
  depends_on           = [aws_iam_role_policy.access]
}

output "contract" {
  value     = local.selected
  sensitive = true
}
