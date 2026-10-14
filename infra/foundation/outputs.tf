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
