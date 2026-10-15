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
    error_message = "Use one exact AWS account ID."
  }
}
variable "service_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.service_id))
    error_message = "Use a canonical lowercase service UUID."
  }
}
variable "inject_failure" {
  type        = bool
  description = "Fail a postcondition after AWS has returned a real repository. Never used by the service runner."
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}

resource "aws_ecr_repository" "probe" {
  name                 = "idp-recovery/${var.service_id}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  encryption_configuration { encryption_type = "AES256" }
  tags = { Project = "idp-check", ServiceId = var.service_id, ManagedBy = "terraform" }

  lifecycle {
    postcondition {
      condition     = self.registry_id == (var.inject_failure ? "000000000000" : var.account_id)
      error_message = "Deliberate recovery fixture postcondition failed after the AWS result."
    }
  }
}
