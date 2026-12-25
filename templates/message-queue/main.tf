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

variable "keep_days" {
  type = number
  validation {
    condition     = var.keep_days >= 1 && var.keep_days <= 14 && floor(var.keep_days) == var.keep_days
    error_message = "Messages can be kept for 1 to 14 whole days."
  }
}

variable "attempts" {
  type = number
  validation {
    condition     = var.attempts >= 1 && var.attempts <= 20 && floor(var.attempts) == var.attempts
    error_message = "Use 1 to 20 attempts."
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { Project = "idp", ServiceId = var.service_id, ManagedBy = "terraform" }
  }
}

locals {
  name = "idp-${replace(var.service_id, "-", "")}"
}

# Messages that keep failing wait here for a person instead of blocking the others.
resource "aws_sqs_queue" "failed" {
  name                      = "${local.name}-failed"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "messages" {
  name                      = local.name
  message_retention_seconds = var.keep_days * 86400
  sqs_managed_sse_enabled   = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.failed.arn
    maxReceiveCount     = var.attempts
  })
}

output "queue_url" { value = aws_sqs_queue.messages.url }
output "failed_queue_url" { value = aws_sqs_queue.failed.url }
