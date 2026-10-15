terraform {
  required_version = "= 1.15.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.68.0" }
  }
  backend "s3" {}
}
variable "account_id" { type = string }
variable "owner" { type = string }
variable "expires_at" { type = string }
provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  tags           = { Project = "idp", ManagedBy = "terraform", Owner = var.owner, ExpiresAt = var.expires_at }
}
