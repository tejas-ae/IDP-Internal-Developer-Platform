terraform {
  required_version = "= 1.15.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.68.0" }
  }
  backend "s3" {}
}
variable "account_id" { type = string }
variable "service_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.service_id))
    error_message = "Use a canonical service UUID."
  }
}
variable "vpc_id" { type = string }
variable "node_security_group_id" { type = string }
variable "public_subnet_ids" { type = list(string) }
variable "health_path" {
  type = string
  validation {
    condition     = can(regex("^/[A-Za-z0-9._~/-]{0,99}$", var.health_path))
    error_message = "Use a plain path such as /health/ready."
  }
}
variable "owner" { type = string }
variable "expires_at" { type = string }
provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = [var.account_id]
}
locals {
  name = "idp-public-${substr(replace(var.service_id, "-", ""), 0, 20)}"
  tags = { Project = "idp", ServiceId = var.service_id, ManagedBy = "terraform", Cluster = "idp-development", Owner = var.owner, ExpiresAt = var.expires_at }
}
resource "aws_security_group" "frontend" {
  name        = local.name
  description = "HTTP sample application; no platform administration."
  vpc_id      = var.vpc_id
  tags        = local.tags
}
resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.frontend.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}
resource "aws_vpc_security_group_egress_rule" "application" {
  security_group_id            = aws_security_group.frontend.id
  referenced_security_group_id = var.node_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
}
resource "aws_vpc_security_group_ingress_rule" "application" {
  security_group_id            = var.node_security_group_id
  referenced_security_group_id = aws_security_group.frontend.id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
}
resource "aws_lb" "public" {
  name                       = local.name
  internal                   = false
  load_balancer_type         = "application"
  ip_address_type            = "ipv4"
  subnets                    = var.public_subnet_ids
  security_groups            = [aws_security_group.frontend.id]
  enable_deletion_protection = false
  drop_invalid_header_fields = true
  desync_mitigation_mode     = "strictest"
  tags                       = local.tags
}
resource "aws_lb_target_group" "application" {
  name                 = local.name
  vpc_id               = var.vpc_id
  port                 = 8080
  protocol             = "HTTP"
  target_type          = "ip"
  deregistration_delay = 5
  health_check {
    path                = var.health_path
    matcher             = "200"
    interval            = 5
    timeout             = 2
    healthy_threshold   = 2
    unhealthy_threshold = 2
  }
  tags = local.tags
}
resource "aws_lb_target_group" "denial" {
  name        = "idp-public-deny-${substr(replace(var.service_id, "-", ""), 0, 16)}"
  vpc_id      = var.vpc_id
  port        = 8080
  protocol    = "HTTP"
  target_type = "ip"
  tags        = merge(local.tags, { Cluster = "idp-denial" })
}
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.public.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.application.arn
  }
}
output "route" {
  sensitive = true
  value = {
    load_balancer_arn          = aws_lb.public.arn, hostname = aws_lb.public.dns_name,
    target_group_arn           = aws_lb_target_group.application.arn, denial_target_group_arn = aws_lb_target_group.denial.arn,
    frontend_security_group_id = aws_security_group.frontend.id
  }
}
