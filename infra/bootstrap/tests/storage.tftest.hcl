mock_provider "aws" {
  mock_resource "aws_s3_bucket" {
    defaults = {
      id  = "idp-state-0123456789ab"
      arn = "arn:aws:s3:::idp-state-0123456789ab"
    }
  }
}

variables {
  account_id        = "111122223333"
  state_bucket_name = "idp-state-0123456789ab"
  owner             = "Test operator"
  expires_at        = "2026-10-21T16:00:00Z"
}

run "protected_storage" {
  command = apply

  assert {
    condition = (
      !aws_s3_bucket.state.force_destroy &&
      aws_s3_bucket_public_access_block.state.block_public_acls &&
      aws_s3_bucket_public_access_block.state.block_public_policy &&
      aws_s3_bucket_public_access_block.state.ignore_public_acls &&
      aws_s3_bucket_public_access_block.state.restrict_public_buckets
    )
    error_message = "State storage must reject public access and bulk deletion."
  }

  assert {
    condition = (
      aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled" &&
      one(aws_s3_bucket_server_side_encryption_configuration.state.rule).apply_server_side_encryption_by_default[0].sse_algorithm == "AES256" &&
      aws_s3_bucket_ownership_controls.state.rule[0].object_ownership == "BucketOwnerEnforced"
    )
    error_message = "State must retain previous versions, encrypt storage, and disable ACL ownership."
  }

  assert {
    condition = (
      jsondecode(aws_s3_bucket_policy.state.policy).Statement[0].Effect == "Deny" &&
      jsondecode(aws_s3_bucket_policy.state.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false" &&
      toset(jsondecode(aws_s3_bucket_policy.state.policy).Statement[0].Resource) == toset([
        "arn:aws:s3:::idp-state-0123456789ab",
        "arn:aws:s3:::idp-state-0123456789ab/*",
      ])
    )
    error_message = "Plain HTTP must be denied for both bucket and object actions."
  }

  assert {
    condition = (
      output.foundation_backend.use_lockfile &&
      output.foundation_backend.encrypt &&
      output.foundation_backend.key == "foundation/development/terraform.tfstate" &&
      output.foundation_backend.allowed_account_ids == [var.account_id]
    )
    error_message = "The foundation backend must enable locking and preserve the account guard."
  }
}

run "reject_unowned_bucket_name" {
  command = plan
  variables {
    state_bucket_name = "unrelated-bucket"
  }
  expect_failures = [var.state_bucket_name]
}

run "reject_invalid_account" {
  command = plan
  variables {
    account_id = "wrong-account"
  }
  expect_failures = [var.account_id]
}

run "require_utc_deadline" {
  command = plan
  variables {
    expires_at = "next week"
  }
  expect_failures = [var.expires_at]
}
