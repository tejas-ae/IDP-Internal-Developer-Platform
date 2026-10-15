mock_provider "aws" {
  mock_resource "aws_ecr_repository" {
    defaults = { registry_id = "111122223333" }
  }
}

variables {
  account_id     = "111122223333"
  service_id     = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  inject_failure = false
}

run "ordinary_result" {
  command = apply
  assert {
    condition     = aws_ecr_repository.probe.registry_id == var.account_id && !aws_ecr_repository.probe.force_delete
    error_message = "The fixture must preserve an owned repository without forced image deletion."
  }
}

run "deliberate_postcondition_failure" {
  command = apply
  variables { inject_failure = true }
  expect_failures = [aws_ecr_repository.probe]
}
