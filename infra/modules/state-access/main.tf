variable "state_bucket_name" {
  description = "Project state bucket without wildcard characters."
  type        = string

  validation {
    condition     = can(regex("^idp-state-[a-z0-9]{12,40}$", var.state_bucket_name))
    error_message = "Use a validated project state bucket name."
  }
}

variable "scope" {
  description = "Ownership scope: shared foundation or one service."
  type        = string

  validation {
    condition     = contains(["foundation", "service"], var.scope)
    error_message = "State scope must be foundation or service."
  }
}

variable "service_id" {
  description = "Canonical service UUID; required only for service scope."
  type        = string
  default     = ""

  validation {
    condition = (
      var.scope == "foundation" ? var.service_id == "" :
      can(regex("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", var.service_id))
    )
    error_message = "Provide a lowercase service UUID for service scope, or no ID for foundation scope."
  }
}

locals {
  owner_prefix         = var.scope == "foundation" ? "foundation/development" : "services/${var.service_id}"
  state_key            = "${local.owner_prefix}/terraform.tfstate"
  workspace_key_prefix = "workspace-discovery/${local.owner_prefix}"
  bucket_arn           = "arn:aws:s3:::${var.state_bucket_name}"
  state_arn            = "${local.bucket_arn}/${local.state_key}"

  policy = {
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListOwnStateAndWorkspaceDiscovery"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [local.bucket_arn]
        Condition = {
          StringEquals = {
            "s3:prefix" = [local.state_key, "${local.state_key}.tflock", "${local.workspace_key_prefix}/"]
          }
        }
      },
      {
        Sid      = "ReadAndWriteOwnState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = [local.state_arn]
      },
      {
        Sid      = "ManageOwnLock"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = ["${local.state_arn}.tflock"]
      },
    ]
  }
}

output "state_key" {
  value = local.state_key
}

output "workspace_key_prefix" {
  description = "Backend discovery prefix; no object access is granted under it."
  value       = local.workspace_key_prefix
}

output "policy_json" {
  description = "Exact state access permissions; this is not a role or its trust policy."
  value       = jsonencode(local.policy)
}
