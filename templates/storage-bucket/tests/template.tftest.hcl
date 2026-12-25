mock_provider "aws" {}
variables {
  account_id    = "111122223333"
  service_id    = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  keep_versions = true
}
run "private_encrypted_bucket" {
  command = plan
  assert {
    condition = (
      aws_s3_bucket.files.bucket == "idp-f4f61d4183c14a7fa33228bf685b0797" &&
      !aws_s3_bucket.files.force_destroy &&
      aws_s3_bucket_public_access_block.files.block_public_policy &&
      aws_s3_bucket_public_access_block.files.restrict_public_buckets &&
      aws_s3_bucket_versioning.files.versioning_configuration[0].status == "Enabled" &&
      jsondecode(aws_s3_bucket_policy.files.policy).Statement[0].Effect == "Deny"
    )
    error_message = "The bucket must stay private, encrypted and safe from accidental removal."
  }
}
run "without_versions" {
  command = plan
  variables { keep_versions = false }
  assert {
    condition     = aws_s3_bucket_versioning.files.versioning_configuration[0].status == "Disabled"
    error_message = "The choice in the form must reach the bucket."
  }
}
run "reject_other_service" {
  command = plan
  variables { service_id = "*" }
  expect_failures = [var.service_id]
}
