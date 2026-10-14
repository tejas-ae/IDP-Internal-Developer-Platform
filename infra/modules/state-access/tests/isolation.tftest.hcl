variables {
  state_bucket_name = "idp-state-0123456789ab"
  scope             = "service"
  service_id        = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
}

run "service_state_isolation" {
  command = plan

  assert {
    condition = (
      output.state_key == "services/f4f61d41-83c1-4a7f-a332-28bf685b0797/terraform.tfstate" &&
      toset(jsondecode(output.policy_json).Statement[1].Resource) == toset([
        "arn:aws:s3:::idp-state-0123456789ab/services/f4f61d41-83c1-4a7f-a332-28bf685b0797/terraform.tfstate",
      ]) &&
      toset(jsondecode(output.policy_json).Statement[2].Resource) == toset([
        "arn:aws:s3:::idp-state-0123456789ab/services/f4f61d41-83c1-4a7f-a332-28bf685b0797/terraform.tfstate.tflock",
      ])
    )
    error_message = "Object authority must stay within the selected service's exact state and lock."
  }

  assert {
    condition = (
      !contains(jsondecode(output.policy_json).Statement[1].Action, "s3:DeleteObject") &&
      contains(jsondecode(output.policy_json).Statement[2].Action, "s3:DeleteObject") &&
      !strcontains(output.policy_json, "*")
    )
    error_message = "Lock cleanup cannot grant state deletion or wildcard authority."
  }

  assert {
    condition = (
      toset(jsondecode(output.policy_json).Statement[0].Condition.StringEquals["s3:prefix"]) == toset([
        output.state_key,
        "${output.state_key}.tflock",
        "${output.workspace_key_prefix}/",
      ]) &&
      output.workspace_key_prefix == "workspace-discovery/services/f4f61d41-83c1-4a7f-a332-28bf685b0797"
    )
    error_message = "Workspace discovery must be scoped without granting workspace object access."
  }
}

run "foundation_is_separate" {
  command = plan
  variables {
    scope      = "foundation"
    service_id = ""
  }

  assert {
    condition = (
      output.state_key == "foundation/development/terraform.tfstate" &&
      !strcontains(output.policy_json, "services/")
    )
    error_message = "Shared foundation state must not share a service state path."
  }
}

run "reject_cross_scope_id" {
  command = plan
  variables {
    scope = "foundation"
  }
  expect_failures = [var.service_id]
}

run "reject_path_injection" {
  command = plan
  variables {
    service_id = "../foundation/development"
  }
  expect_failures = [var.service_id]
}

run "reject_wildcard_id" {
  command = plan
  variables {
    service_id = "*"
  }
  expect_failures = [var.service_id]
}

run "reject_wildcard_bucket" {
  command = plan
  variables {
    state_bucket_name = "idp-state-*"
  }
  expect_failures = [var.state_bucket_name]
}
