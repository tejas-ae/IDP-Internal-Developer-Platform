mock_provider "aws" {
  mock_resource "aws_ecr_repository" {
    defaults = { registry_id = "111122223333" }
  }
}

variables {
  account_id     = "111122223333"
  service_id     = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  inject_failure = true
}

run "deliberate_postcondition_failure" {
  command         = apply
  expect_failures = [aws_ecr_repository.probe]
}
