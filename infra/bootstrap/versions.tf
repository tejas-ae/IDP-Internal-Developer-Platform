terraform {
  required_version = "= 1.15.8"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.68.0"
    }
  }

  # Keep the bucket's own state outside the bucket it manages.
  backend "local" {
    path = "../../.local/terraform/bootstrap.tfstate"
  }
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
