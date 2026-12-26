mock_provider "aws" {
  mock_data "aws_vpc" {
    defaults = { id = "vpc-0a1b2c3d", cidr_block = "10.42.0.0/16" }
  }
  mock_data "aws_subnets" {
    defaults = { ids = ["subnet-0bbb", "subnet-0aaa"] }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { insecure_value = "ami-0123456789abcdef0" }
  }
}
variables {
  account_id = "111122223333"
  service_id = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  size       = "t4g.small"
  disk_gb    = 20
}
run "private_machine" {
  command = apply
  assert {
    condition = (
      aws_instance.machine.instance_type == "t4g.small" &&
      aws_instance.machine.subnet_id == "subnet-0aaa" &&
      !aws_instance.machine.associate_public_ip_address &&
      aws_instance.machine.metadata_options[0].http_tokens == "required" &&
      aws_instance.machine.root_block_device[0].encrypted &&
      aws_instance.machine.root_block_device[0].volume_size == 20 &&
      length(aws_security_group.machine.ingress) == 0 &&
      { for rule in aws_security_group.machine.egress : rule.to_port => one(rule.cidr_blocks) } ==
      { 443 = "0.0.0.0/0", 5432 = "10.42.0.0/16" }
    )
    error_message = "The machine must stay private, encrypted and closed to incoming connections."
  }
}
run "reject_expensive_size" {
  command = plan
  variables { size = "p5.48xlarge" }
  expect_failures = [var.size]
}
