resource "aws_security_group" "control_plane" {
  name        = "idp-development-control-plane"
  description = "Additional control-plane group; EKS also owns its cluster group."
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "node" {
  name        = "idp-development-node"
  description = "Private nodes; no SSH or direct internet ingress."
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "control_plane_from_node" {
  security_group_id            = aws_security_group.control_plane.id
  referenced_security_group_id = aws_security_group.node.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  description                  = "Node and pod API requests."
}

resource "aws_vpc_security_group_egress_rule" "control_plane_to_node" {
  for_each                     = toset(["443", "10250"])
  security_group_id            = aws_security_group.control_plane.id
  referenced_security_group_id = aws_security_group.node.id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.key)
  to_port                      = tonumber(each.key)
  description                  = "Control-plane HTTPS and kubelet access."
}

resource "aws_vpc_security_group_ingress_rule" "node_from_control_plane" {
  for_each                     = toset(["443", "10250"])
  security_group_id            = aws_security_group.node.id
  referenced_security_group_id = aws_security_group.control_plane.id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.key)
  to_port                      = tonumber(each.key)
  description                  = "Control-plane HTTPS and kubelet access."
}

resource "aws_vpc_security_group_ingress_rule" "node_self" {
  security_group_id            = aws_security_group.node.id
  referenced_security_group_id = aws_security_group.node.id
  ip_protocol                  = "-1"
  description                  = "Node and pod traffic; Kubernetes policies constrain pod paths."
}

resource "aws_vpc_security_group_egress_rule" "node_self" {
  security_group_id            = aws_security_group.node.id
  referenced_security_group_id = aws_security_group.node.id
  ip_protocol                  = "-1"
  description                  = "Node and pod traffic within the owned node group."
}

resource "aws_vpc_security_group_egress_rule" "node_https" {
  security_group_id = aws_security_group.node.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
  description       = "Outbound HTTPS through NAT or gateway endpoints."
}

resource "aws_vpc_security_group_egress_rule" "node_dns" {
  for_each          = toset(["tcp", "udp"])
  security_group_id = aws_security_group.node.id
  ip_protocol       = each.key
  from_port         = 53
  to_port           = 53
  cidr_ipv4         = var.vpc_cidr
  description       = "VPC DNS; link-local metadata is controlled separately."
}
