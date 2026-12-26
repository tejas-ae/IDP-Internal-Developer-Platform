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
    condition     = contains(["db.t4g.micro", "db.t4g.small", "db.t4g.medium"], var.size)
    error_message = "Use one of the offered sizes."
  }
}

variable "storage_gb" {
  type = number
  validation {
    condition     = var.storage_gb >= 20 && var.storage_gb <= 200 && floor(var.storage_gb) == var.storage_gb
    error_message = "Use 20 to 200 whole gigabytes."
  }
}

variable "backup_days" {
  type = number
  validation {
    condition     = var.backup_days >= 1 && var.backup_days <= 35 && floor(var.backup_days) == var.backup_days
    error_message = "Backups can be kept for 1 to 35 whole days."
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

# The firewall of the cluster's machines. The database adds one rule to it and never changes the others.
data "aws_security_group" "machines" {
  name   = "idp-development-node"
  vpc_id = data.aws_vpc.platform.id
}

resource "aws_db_subnet_group" "database" {
  name       = local.name
  subnet_ids = data.aws_subnets.private.ids
}

# Only the platform's own network gets in. Whoever connects also needs a way out. A virtual machine has its
# own, and the apps in the cluster get theirs below.
resource "aws_security_group" "database" {
  name        = local.name
  description = "PostgreSQL from inside the platform"
  vpc_id      = data.aws_vpc.platform.id
  ingress {
    description = "PostgreSQL"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [data.aws_vpc.platform.cidr_block]
  }
}

# From the cluster to this one database. Which app may use it is decided in the cluster.
resource "aws_vpc_security_group_egress_rule" "cluster" {
  security_group_id            = data.aws_security_group.machines.id
  referenced_security_group_id = aws_security_group.database.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  description                  = "PostgreSQL for the apps that use this database"
}

resource "aws_db_instance" "database" {
  identifier             = local.name
  engine                 = "postgres"
  engine_version         = "17"
  instance_class         = var.size
  allocated_storage      = var.storage_gb
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "app"
  username               = "app"
  db_subnet_group_name   = aws_db_subnet_group.database.name
  vpc_security_group_ids = [aws_security_group.database.id]
  publicly_accessible    = false

  # AWS creates and rotates the password. It never appears in Terraform or in the catalog.
  manage_master_user_password = true

  backup_retention_period   = var.backup_days
  copy_tags_to_snapshot     = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${local.name}-final"
}

output "address" { value = aws_db_instance.database.address }
output "database" { value = aws_db_instance.database.db_name }
output "password_secret" {
  value = try(regex("secret:(.+)$", aws_db_instance.database.master_user_secret[0].secret_arn)[0], "pending")
}
