mock_provider "aws" {
  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::111122223333:policy/test-boundary" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/test-runner" }
  }
}

variables {
  account_id        = "111122223333"
  state_bucket_name = "idp-state-0123456789ab"
  service_id        = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  owner             = "Test operator"
  expires_at        = "2026-10-22T16:00:00Z"
}

run "operator_owns_bound_identity" {
  command = apply
  assert {
    condition = (
      aws_iam_role.runner.permissions_boundary == aws_iam_policy.boundary.arn &&
      aws_iam_role.runner.assume_role_policy == module.access.contract.trust_json &&
      aws_iam_role_policy.access.policy == module.access.contract.access_json &&
      aws_iam_policy.boundary.policy == module.access.contract.boundary_json &&
      aws_iam_role_policy.access.role == aws_iam_role.runner.name &&
      aws_iam_role.runner.max_session_duration == 3600 &&
      !aws_iam_role.runner.force_detach_policies
    )
    error_message = "The role must receive the exact contract and attached cap without forced detachment."
  }
  assert {
    condition = (
      aws_eks_pod_identity_association.runner.namespace == module.access.contract.namespace &&
      aws_eks_pod_identity_association.runner.service_account == "terraform" &&
      aws_eks_pod_identity_association.runner.cluster_name == "idp-development" &&
      aws_eks_pod_identity_association.runner.role_arn == aws_iam_role.runner.arn &&
      !aws_eks_pod_identity_association.runner.disable_session_tags &&
      aws_iam_role.runner.tags.ServiceId == var.service_id &&
      aws_iam_policy.boundary.tags.ExpiresAt == var.expires_at
    )
    error_message = "The association and ownership must remain bound to this service."
  }
}

run "reject_missing_owner" {
  command = plan
  variables { owner = " " }
  expect_failures = [var.owner]
}

run "reject_invalid_review_time" {
  command = plan
  variables { expires_at = "later" }
  expect_failures = [var.expires_at]
}
