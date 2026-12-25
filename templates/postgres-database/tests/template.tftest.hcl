mock_provider "aws" {
  mock_data "aws_vpc" {
    defaults = { id = "vpc-0a1b2c3d", cidr_block = "10.42.0.0/16" }
  }
  mock_data "aws_subnets" {
    defaults = { ids = ["subnet-0bbb", "subnet-0aaa"] }
  }
}
variables {
  account_id  = "111122223333"
  service_id  = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  size        = "db.t4g.micro"
  storage_gb  = 20
  backup_days = 7
}
run "private_database_with_backups" {
  command = plan
  assert {
    condition = (
      aws_db_instance.database.storage_encrypted &&
      !aws_db_instance.database.publicly_accessible &&
      aws_db_instance.database.manage_master_user_password &&
      aws_db_instance.database.password == null &&
      aws_db_instance.database.backup_retention_period == 7 &&
      !aws_db_instance.database.skip_final_snapshot &&
      [for rule in aws_security_group.database.ingress : rule.cidr_blocks] == [tolist(["10.42.0.0/16"])]
    )
    error_message = "The database must stay private and backed up, and Terraform must not know its password."
  }
}
run "reject_too_little_storage" {
  command = plan
  variables { storage_gb = 5 }
  expect_failures = [var.storage_gb]
}
