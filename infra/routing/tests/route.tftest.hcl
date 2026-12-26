mock_provider "aws" {}
variables {
  account_id             = "111122223333"
  service_id             = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  vpc_id                 = "vpc-test"
  node_security_group_id = "sg-node"
  public_subnet_ids      = ["subnet-a", "subnet-b"]
  health_path            = "/health/ready"
  owner                  = "test-owner"
  expires_at             = "2026-10-20T00:00:00Z"
}
run "public_http_routes_to_private_ip_targets" {
  command = plan
  assert {
    condition = (
      !aws_lb.public.internal && aws_lb.public.load_balancer_type == "application" &&
      aws_lb.public.subnets == toset(var.public_subnet_ids) &&
      aws_lb_listener.http.port == 80 && aws_lb_listener.http.protocol == "HTTP" &&
      aws_lb_target_group.application.target_type == "ip" &&
      aws_lb_target_group.application.port == 8080 &&
      aws_lb_target_group.application.health_check[0].path == "/health/ready"
    )
    error_message = "Only sample HTTP traffic may reach private application targets."
  }
}
run "backend_rule_and_wrong_tag_probe" {
  command = plan
  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.application.security_group_id == var.node_security_group_id &&
      aws_vpc_security_group_egress_rule.application.referenced_security_group_id == var.node_security_group_id &&
      aws_vpc_security_group_ingress_rule.application.from_port == 8080 &&
      aws_lb_target_group.denial.tags.Cluster == "idp-denial" &&
      aws_lb_target_group.application.tags.Cluster == "idp-development"
    )
    error_message = "Backend access and the negative identity fixture must remain separate."
  }
}
run "an_app_of_a_developer_answers_at_its_own_path" {
  command = plan
  variables { health_path = "/" }
  assert {
    condition     = aws_lb_target_group.application.health_check[0].path == "/"
    error_message = "The load balancer has to ask where the app answers."
  }
}
run "reject_a_path_with_a_query" {
  command = plan
  variables { health_path = "/ready?token=x" }
  expect_failures = [var.health_path]
}
run "reject_noncanonical_service_id" {
  command = plan
  variables { service_id = "../foundation" }
  expect_failures = [var.service_id]
}
