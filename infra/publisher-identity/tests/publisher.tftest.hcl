mock_provider "aws" {}
variables {
  account_id = "111122223333"
  service_id = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  owner      = "test-owner"
  expires_at = "2026-10-20T00:00:00Z"
}
run "exact_oidc_and_repository" {
  command = plan
  assert {
    condition = (
      local.repository == "idp/services/f4f61d41-83c1-4a7f-a332-28bf685b0797" &&
      local.trust.Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:tejas-ae@201814263/IDP-Internal-Developer-Platform@1417915690:ref:refs/heads/main" &&
      local.grants[0].Action == ["ecr:GetAuthorizationToken"] &&
      local.grants[1].Resource == [local.repository_arn] &&
      !aws_iam_role.publisher.force_detach_policies && aws_iam_role.publisher.max_session_duration == 3600
    )
    error_message = "Preserve the exact immutable main-branch trust, bounded publisher and own repository."
  }
}
run "deny_other_authority" {
  command = plan
  assert {
    condition = (
      local.boundary.Statement[2].NotResource == [local.repository_arn] &&
      !contains(local.boundary.Statement[3].NotAction, "s3:GetObject") &&
      !contains(local.boundary.Statement[3].NotAction, "iam:PassRole") &&
      !contains(local.boundary.Statement[3].NotAction, "ecr:DeleteRepository")
    )
    error_message = "Publisher boundaries must deny state, IAM, deletion and other repositories."
  }
}
run "reject_foreign_service_path" {
  command = plan
  variables { service_id = "../another" }
  expect_failures = [var.service_id]
}
