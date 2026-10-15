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

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}

resource "aws_ecr_repository" "service" {
  name                 = "idp/services/${var.service_id}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  encryption_configuration { encryption_type = "AES256" }
  tags = { Project = "idp", ServiceId = var.service_id, ManagedBy = "terraform" }
}
