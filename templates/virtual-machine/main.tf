terraform {
  required_version = "= 1.15.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.68.0" }
  }
  backend "s3" {}
}

variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Use one exact account ID."
  }
}

variable "service_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.service_id))
    error_message = "Use a canonical lowercase service UUID."
  }
}

variable "size" {
  type = string
  validation {
    condition     = contains(["t4g.small", "t4g.medium", "t4g.large"], var.size)
    error_message = "Use one of the offered sizes."
  }
}

variable "disk_gb" {
  type = number
  validation {
    condition     = var.disk_gb >= 8 && var.disk_gb <= 200 && floor(var.disk_gb) == var.disk_gb
    error_message = "Use 8 to 200 whole gigabytes."
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { Project = "idp", ServiceId = var.service_id, ManagedBy = "terraform" }
  }
}

locals {
  name = "idp-${replace(var.service_id, "-", "")}"
}

data "aws_vpc" "platform" {
  tags = { Name = "idp-development" }
}

data "aws_subnets" "private" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.platform.id]
  }
  tags = { "kubernetes.io/role/internal-elb" = "1" }
}

data "aws_ssm_parameter" "image" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

# Lets people open a shell through AWS. There is no SSH key and no open port.
resource "aws_iam_role" "machine" {
  name = local.name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "shell" {
  role       = aws_iam_role.machine.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "machine" {
  name = local.name
  role = aws_iam_role.machine.name
}

# Nothing may come in. HTTPS may go out, and PostgreSQL to the databases of the platform.
resource "aws_security_group" "machine" {
  name        = local.name
  description = "Private machine without incoming connections"
  vpc_id      = data.aws_vpc.platform.id
  egress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    description = "PostgreSQL inside the platform"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [data.aws_vpc.platform.cidr_block]
  }
}

resource "aws_instance" "machine" {
  ami                         = data.aws_ssm_parameter.image.insecure_value
  instance_type               = var.size
  subnet_id                   = sort(data.aws_subnets.private.ids)[0]
  associate_public_ip_address = false
  iam_instance_profile        = aws_iam_instance_profile.machine.name
  vpc_security_group_ids      = [aws_security_group.machine.id]
  tags                        = { Name = local.name }

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }
  root_block_device {
    encrypted   = true
    volume_type = "gp3"
    volume_size = var.disk_gb
  }

  # A newer image must never replace a machine that is in use.
  lifecycle { ignore_changes = [ami] }
}

output "instance_id" { value = aws_instance.machine.id }
output "private_address" { value = aws_instance.machine.private_ip }
