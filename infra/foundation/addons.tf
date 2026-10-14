locals {
  addon_accounts = {
    cni = {
      service_account = "aws-node"
      policy          = "AmazonEKS_CNI_Policy"
    }
    storage = {
      service_account = "ebs-csi-controller-sa"
      policy          = "AmazonEBSCSIDriverPolicyV2"
    }
  }
}

resource "aws_iam_role" "addon" {
  for_each             = local.addon_accounts
  name                 = "idp-development-${each.key}"
  description          = "One kube-system addon identity; session tags bind cluster and service account."
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Condition = {
        StringEquals = {
          "aws:RequestTag/eks-cluster-arn"            = local.cluster_arn
          "aws:RequestTag/kubernetes-namespace"       = "kube-system"
          "aws:RequestTag/kubernetes-service-account" = each.value.service_account
        }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "addon" {
  for_each   = local.addon_accounts
  role       = aws_iam_role.addon[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/${each.value.policy}"
}

resource "aws_eks_addon" "pod_identity" {
  cluster_name                = aws_eks_cluster.main.name
  addon_name                  = "eks-pod-identity-agent"
  addon_version               = var.addon_versions["eks-pod-identity-agent"]
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "NONE"
  preserve                    = false
}

resource "aws_eks_addon" "cni" {
  cluster_name                = aws_eks_cluster.main.name
  addon_name                  = "vpc-cni"
  addon_version               = var.addon_versions["vpc-cni"]
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "NONE"
  preserve                    = false
  configuration_values = jsonencode({
    enableNetworkPolicy = "true"
    env = {
      NETWORK_POLICY_ENFORCING_MODE = "strict"
      ENABLE_PREFIX_DELEGATION      = "true"
      WARM_PREFIX_TARGET            = "1"
    }
  })

  pod_identity_association {
    service_account = local.addon_accounts.cni.service_account
    role_arn        = aws_iam_role.addon["cni"].arn
  }

  depends_on = [aws_iam_role_policy_attachment.addon, aws_eks_addon.pod_identity]
}

resource "aws_eks_addon" "proxy" {
  cluster_name                = aws_eks_cluster.main.name
  addon_name                  = "kube-proxy"
  addon_version               = var.addon_versions["kube-proxy"]
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "NONE"
  preserve                    = false
}

# Install ordinary pod addons after their strict-mode network policies exist.
resource "aws_eks_addon" "dns" {
  count                       = var.system_addons_enabled ? 1 : 0
  cluster_name                = aws_eks_cluster.main.name
  addon_name                  = "coredns"
  addon_version               = var.addon_versions["coredns"]
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "NONE"
  preserve                    = false
  configuration_values        = jsonencode({ replicaCount = 1 })
  depends_on                  = [aws_eks_node_group.main]
}

resource "aws_eks_addon" "storage" {
  count                       = var.system_addons_enabled ? 1 : 0
  cluster_name                = aws_eks_cluster.main.name
  addon_name                  = "aws-ebs-csi-driver"
  addon_version               = var.addon_versions["aws-ebs-csi-driver"]
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "NONE"
  preserve                    = false
  configuration_values = jsonencode({
    controller = {
      replicaCount = 1
      env = [
        { name = "AWS_EC2_METADATA_DISABLED", value = "true" }
      ]
    }
    node = {
      metadataSources = "kubernetes"
      env             = [{ name = "AWS_EC2_METADATA_DISABLED", value = "true" }]
    }
  })

  pod_identity_association {
    service_account = local.addon_accounts.storage.service_account
    role_arn        = aws_iam_role.addon["storage"].arn
  }

  depends_on = [aws_eks_node_group.main, aws_iam_role_policy_attachment.addon, aws_eks_addon.dns]
}
