mock_provider "aws" {
  mock_resource "aws_eks_cluster" {
    defaults = { certificate_authority = [{ data = "dGVzdC1jZXJ0aWZpY2F0ZQ==" }] }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/mock-role" }
  }
  mock_resource "aws_launch_template" {
    defaults = { id = "lt-0123456789abcdef0", latest_version = 1 }
  }
  mock_data "aws_availability_zones" {
    defaults = { zone_ids = ["use1-az1", "use1-az2", "use1-az3"] }
  }
}

variables {
  account_id             = "111122223333"
  state_bucket_name      = "idp-state-0123456789ab"
  owner                  = "Test operator"
  expires_at             = "2026-10-21T16:00:00Z"
  operator_principal_arn = "arn:aws:iam::111122223333:user/test-operator"
  operator_cidrs         = ["203.0.113.10/32"]
  node_ami_release       = "1.36.4-20261003"
  addon_versions = {
    vpc-cni                = "v1.22.4-eksbuild.3"
    kube-proxy             = "v1.36.0-eksbuild.25"
    coredns                = "v1.14.7-eksbuild.10"
    eks-pod-identity-agent = "v1.3.10-eksbuild.3"
    aws-ebs-csi-driver     = "v1.67.0-eksbuild.1"
  }
}

run "private_workers_and_separate_public_routes" {
  command = apply

  assert {
    condition = (
      aws_vpc.main.enable_dns_support && aws_vpc.main.enable_dns_hostnames &&
      alltrue([for s in aws_subnet.private : !s.map_public_ip_on_launch]) &&
      alltrue([for s in aws_subnet.public : !s.map_public_ip_on_launch]) &&
      length(aws_default_security_group.closed.ingress) == 0 &&
      length(aws_default_security_group.closed.egress) == 0
    )
    error_message = "DNS must work while subnet addressing and the default security group stay closed."
  }

  assert {
    condition = (
      length(aws_subnet.private) == 2 && length(aws_subnet.public) == 2 &&
      length(distinct(concat([for s in aws_subnet.private : s.cidr_block], [for s in aws_subnet.public : s.cidr_block]))) == 4 &&
      alltrue([for s in aws_subnet.public : s.tags["kubernetes.io/role/elb"] == "1"]) &&
      alltrue([for s in aws_subnet.private : s.tags["kubernetes.io/role/internal-elb"] == "1"])
    )
    error_message = "Use distinct subnets in two physical zones with the correct load-balancer discovery tags."
  }

  assert {
    condition = (
      aws_route.public_internet.gateway_id == aws_internet_gateway.main.id &&
      alltrue([for r in aws_route.private_egress : r.nat_gateway_id == aws_nat_gateway.main.id]) &&
      alltrue([for a in aws_route_table_association.private : contains([for r in aws_route_table.private : r.id], a.route_table_id)]) &&
      aws_nat_gateway.main.subnet_id == aws_subnet.public["use1-az1"].id &&
      toset(aws_vpc_endpoint.s3.route_table_ids) == toset([for r in aws_route_table.private : r.id])
    )
    error_message = "Private subnets must use the one reviewed NAT and private S3 routes; public routing uses the internet gateway."
  }

  assert {
    condition = (
      aws_vpc_endpoint.s3.vpc_endpoint_type == "Gateway" &&
      jsondecode(aws_vpc_endpoint.s3.policy).Statement[2].Resource == "arn:aws:s3:::prod-us-east-1-starport-layer-bucket/*" &&
      jsondecode(aws_vpc_endpoint.s3.policy).Statement[2].Action == ["s3:GetObject"] &&
      jsondecode(aws_vpc_endpoint.s3.policy).Statement[3].Action == ["s3:GetObject"] &&
      toset(jsondecode(aws_vpc_endpoint.s3.policy).Statement[3].Resource) == toset([
        "arn:aws:s3:::quayio-production-s3/sha256/*",
        "arn:aws:s3:::docker-images-prod/registry-v2/docker/registry/v2/blobs/sha256/*",
      ]) &&
      length(jsondecode(aws_vpc_endpoint.s3.policy).Statement) == 4 &&
      alltrue([for s in jsondecode(aws_vpc_endpoint.s3.policy).Statement : s.Resource != "*"])
    )
    error_message = "The S3 endpoint filter must cover reviewed state requests and read-only ECR/public controller layers."
  }

  assert {
    condition = (
      jsondecode(aws_iam_role.cluster.assume_role_policy).Statement[0].Principal.Service == "eks.amazonaws.com" &&
      jsondecode(aws_iam_role.node.assume_role_policy).Statement[0].Principal.Service == "ec2.amazonaws.com" &&
      toset([for p in aws_iam_role_policy_attachment.node : p.policy_arn]) == toset([
        "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
        "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPullOnly",
      ])
    )
    error_message = "Separate cluster/node service trust and keep CNI, state access, image publishing, and administrator grants off the node."
  }
}

run "reject_same_zone_twice" {
  command = plan
  variables { zone_ids = ["use1-az1", "use1-az1"] }
  expect_failures = [var.zone_ids]
}

run "reject_unsupported_eks_zone" {
  command = plan
  variables { zone_ids = ["use1-az1", "use1-az3"] }
  expect_failures = [var.zone_ids]
}

run "reject_public_network_block" {
  command = plan
  variables { vpc_cidr = "8.8.0.0/16" }
  expect_failures = [var.vpc_cidr]
}

run "reject_unavailable_zone" {
  command = plan
  variables { zone_ids = ["use1-az1", "use1-az4"] }
  expect_failures = [aws_vpc.main]
}
