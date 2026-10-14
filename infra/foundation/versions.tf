terraform {
  required_version = "= 1.15.8"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.68.0"
    }
  }

  # Supply the exact bootstrap output through a private backend file.
  backend "s3" {}
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      Project     = "idp"
      Environment = "development"
      Owner       = var.owner
      ExpiresAt   = var.expires_at
      ManagedBy   = "terraform"
    }
  }
}
