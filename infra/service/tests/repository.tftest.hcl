mock_provider "aws" {}
variables {
  account_id = "111122223333"
  service_id = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
}
run "one_owned_repository" {
  command = plan
  assert {
    condition = (
      aws_ecr_repository.service.name == "idp/services/${var.service_id}" &&
      aws_ecr_repository.service.image_tag_mutability == "IMMUTABLE" &&
      aws_ecr_repository.service.encryption_configuration[0].encryption_type == "AES256" &&
      !aws_ecr_repository.service.force_delete &&
      aws_ecr_repository.service.tags == tomap({ Project = "idp", ServiceId = var.service_id, ManagedBy = "terraform" })
    )
    error_message = "Only the immutable encrypted service repository and exact ownership tags are supported."
  }
}
run "reject_service_path" {
  command = plan
  variables { service_id = "../foundation" }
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
