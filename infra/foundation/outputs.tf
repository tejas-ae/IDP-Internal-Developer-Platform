output "network" {
  description = "Identifiers for trusted foundation consumers; contains no credentials or Terraform state."
  value = {
    region             = var.region
    vpc_id             = aws_vpc.main.id
    private_subnet_ids = [for zone in var.zone_ids : aws_subnet.private[zone].id]
    public_subnet_ids  = [for zone in var.zone_ids : aws_subnet.public[zone].id]
    primary_zone_id    = var.zone_ids[0]
    s3_endpoint_id     = aws_vpc_endpoint.s3.id
  }
}

output "cluster_role_arn" {
  value     = aws_iam_role.cluster.arn
  sensitive = true
}

output "node_role_arn" {
  value     = aws_iam_role.node.arn
  sensitive = true
}

output "cluster_connection" {
  description = "Private operator connection data; use a dedicated kubeconfig/context."
  sensitive   = true
  value = {
    name                   = aws_eks_cluster.main.name
    region                 = var.region
    endpoint               = aws_eks_cluster.main.endpoint
    certificate_authority  = aws_eks_cluster.main.certificate_authority[0].data
    node_security_group_id = aws_security_group.node.id
  }
}
