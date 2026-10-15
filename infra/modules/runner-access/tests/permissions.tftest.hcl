variables {
  account_id        = "111122223333"
  cluster_name      = "idp-development"
  state_bucket_name = "idp-state-0123456789ab"
  service_id        = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
}

run "one_service_contract" {
  command = plan
  assert {
    condition = (
      output.contract.namespace == "idp-run-f4f61d4183c14a7fa33228bf685b0797" &&
      output.contract.service_account == "terraform" &&
      output.contract.state_key == "services/${var.service_id}/terraform.tfstate" &&
      output.contract.repository_name == "idp/services/${var.service_id}"
    )
    error_message = "Identity, state and repository must refer to the same stable service."
  }
  assert {
    condition = (
      jsonencode(jsondecode(output.contract.access_json).Statement) == jsonencode([
        for statement in jsondecode(output.contract.boundary_json).Statement : statement if statement.Effect == "Allow"
      ]) &&
      alltrue([for statement in jsondecode(output.contract.access_json).Statement :
        statement.Effect != "Allow" || alltrue([for action in statement.Action :
          startswith(action, "s3:") || startswith(action, "ecr:")
        ])
      ])
    )
    error_message = "Runner grants must contain only selected state and repository operations."
  }
}

run "exact_pod_identity_trust" {
  command = plan
  assert {
    condition = (
      jsondecode(output.contract.trust_json).Statement[0].Principal.Service == "pods.eks.amazonaws.com" &&
      jsondecode(output.contract.trust_json).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-namespace"] == output.contract.namespace &&
      jsondecode(output.contract.trust_json).Statement[0].Condition.StringEquals["aws:RequestTag/kubernetes-service-account"] == "terraform" &&
      jsondecode(output.contract.trust_json).Statement[0].Condition.StringEquals["aws:RequestTag/eks-cluster-arn"] == "arn:aws:eks:us-east-1:111122223333:cluster/idp-development"
    )
    error_message = "The role must trust the exact cluster, namespace and service account."
  }
}

run "explicit_escalation_and_cross_owner_denials" {
  command = plan
  assert {
    condition = (
      contains(jsondecode(output.contract.boundary_json).Statement[10].Action, "iam:*") &&
      contains(jsondecode(output.contract.boundary_json).Statement[10].Action, "sts:AssumeRole*") &&
      jsondecode(output.contract.boundary_json).Statement[6].NotResource[0] == "arn:aws:s3:::${var.state_bucket_name}/${output.contract.state_key}" &&
      jsondecode(output.contract.boundary_json).Statement[9].NotResource[0] == output.contract.repository_arn &&
      jsondecode(output.contract.boundary_json).Statement[7].Effect == "Deny"
    )
    error_message = "State deletion, other owners and identity administration require explicit denials."
  }
}

run "reject_service_path" {
  command = plan
  variables { service_id = "../foundation/development" }
  expect_failures = [var.service_id]
}

run "reject_service_wildcard" {
  command = plan
  variables { service_id = "*" }
  expect_failures = [var.service_id]
}

run "reject_account_wildcard" {
  command = plan
  variables { account_id = "*" }
  expect_failures = [var.account_id]
}

run "reject_foreign_cluster" {
  command = plan
  variables { cluster_name = "other-cluster" }
  expect_failures = [var.cluster_name]
}

run "reject_bucket_wildcard" {
  command = plan
  variables { state_bucket_name = "idp-state-*" }
  expect_failures = [var.state_bucket_name]
}
