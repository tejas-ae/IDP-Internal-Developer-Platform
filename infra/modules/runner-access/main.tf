terraform {
  required_version = "= 1.15.8"
}

variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Use one exact AWS account ID."
  }
}

variable "cluster_name" {
  type = string
  validation {
    condition     = var.cluster_name == "idp-development"
    error_message = "This runner profile belongs to idp-development."
  }
}

variable "state_bucket_name" {
  type = string
  validation {
    condition     = can(regex("^idp-state-[a-z0-9]{12,40}$", var.state_bucket_name))
    error_message = "Use a validated project state bucket."
  }
}

variable "service_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", var.service_id))
    error_message = "Use a canonical lowercase service UUID."
  }
}

module "state" {
  source            = "../state-access"
  scope             = "service"
  state_bucket_name = var.state_bucket_name
  service_id        = var.service_id
}

locals {
  namespace      = "idp-run-${replace(var.service_id, "-", "")}"
  repository     = "idp/services/${var.service_id}"
  repository_arn = "arn:aws:ecr:us-east-1:${var.account_id}:repository/${local.repository}"
  state_arn      = "arn:aws:s3:::${var.state_bucket_name}/${module.state.state_key}"
  policy = {
    Version = "2012-10-17"
    Statement = concat(jsondecode(module.state.policy_json).Statement, [
      {
        Sid      = "CreateAndTagOwnRepository"
        Effect   = "Allow"
        Action   = ["ecr:CreateRepository", "ecr:TagResource"]
        Resource = [local.repository_arn]
        Condition = {
          StringEquals = {
            "aws:RequestTag/Project"   = "idp"
            "aws:RequestTag/ServiceId" = var.service_id
            "aws:RequestTag/ManagedBy" = "terraform"
            "aws:RequestedRegion"      = "us-east-1"
          }
          "ForAllValues:StringEquals" = {
            "aws:TagKeys" = ["Project", "ServiceId", "ManagedBy"]
          }
        }
      },
      {
        Sid    = "ReadOwnRepository"
        Effect = "Allow"
        Action = [
          "ecr:DescribeRepositories", "ecr:ListTagsForResource",
          "ecr:GetRepositoryPolicy", "ecr:GetLifecyclePolicy",
        ]
        Resource = [local.repository_arn]
      },
      {
        Sid      = "DeleteOwnedRepository"
        Effect   = "Allow"
        Action   = ["ecr:DeleteRepository"]
        Resource = [local.repository_arn]
        Condition = {
          StringEquals = {
            "aws:ResourceTag/Project"   = "idp"
            "aws:ResourceTag/ServiceId" = var.service_id
            "aws:RequestedRegion"       = "us-east-1"
          }
        }
      },
      {
        Sid         = "DenyOtherStateObjects"
        Effect      = "Deny"
        Action      = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject"]
        NotResource = [local.state_arn, "${local.state_arn}.tflock"]
      },
      {
        Sid      = "PreserveStateAndVersionHistory"
        Effect   = "Deny"
        Action   = ["s3:DeleteObject"]
        Resource = [local.state_arn]
      },
      {
        Sid      = "DenyVersionDeletion"
        Effect   = "Deny"
        Action   = ["s3:DeleteObjectVersion"]
        Resource = ["*"]
      },
      {
        Sid         = "DenyOtherRepositoryAuthority"
        Effect      = "Deny"
        Action      = ["ecr:*"]
        NotResource = [local.repository_arn]
      },
      {
        Sid    = "DenyIdentityAndInfrastructureAdministration"
        Effect = "Deny"
        Action = [
          "iam:*", "sts:AssumeRole*", "sts:GetFederationToken", "sts:GetSessionToken",
          "eks:*", "ec2:*", "secretsmanager:*", "kms:*",
        ]
        Resource = ["*"]
      },
    ])
  }
  trust = {
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Condition = {
        StringEquals = {
          "aws:RequestTag/eks-cluster-arn"            = "arn:aws:eks:us-east-1:${var.account_id}:cluster/${var.cluster_name}"
          "aws:RequestTag/kubernetes-namespace"       = local.namespace
          "aws:RequestTag/kubernetes-service-account" = "terraform"
        }
      }
    }]
  }
}

output "contract" {
  description = "Operator-managed identity contract; policy documents alone attach no authority."
  value = {
    role_name            = local.namespace
    namespace            = local.namespace
    service_account      = "terraform"
    repository_name      = local.repository
    repository_arn       = local.repository_arn
    state_key            = module.state.state_key
    workspace_key_prefix = module.state.workspace_key_prefix
    trust_json           = jsonencode(local.trust)
    access_json = jsonencode({
      Version   = "2012-10-17"
      Statement = [for statement in local.policy.Statement : statement if statement.Effect == "Allow"]
    })
    boundary_json = jsonencode(local.policy)
  }
  sensitive = true
}
