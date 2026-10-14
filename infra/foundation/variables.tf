variable "region" {
  type    = string
  default = "us-east-1"

  validation {
    condition     = var.region == "us-east-1"
    error_message = "This measured demonstration profile uses us-east-1."
  }
}

variable "account_id" {
  description = "Private operator account, checked by the AWS provider."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide the expected twelve-digit account ID privately."
  }
}

variable "state_bucket_name" {
  type = string

  validation {
    condition     = can(regex("^idp-state-[a-z0-9]{12,40}$", var.state_bucket_name))
    error_message = "Use the existing validated bootstrap bucket."
  }
}

variable "owner" {
  type = string

  validation {
    condition     = length(trimspace(var.owner)) > 0 && length(var.owner) <= 128
    error_message = "Set the person responsible for these resources."
  }
}

variable "expires_at" {
  description = "UTC review/deletion deadline; tagging does not delete resources."
  type        = string

  validation {
    condition     = can(formatdate("YYYY-MM-DD", var.expires_at)) && endswith(var.expires_at, "Z")
    error_message = "Set a valid UTC RFC 3339 review timestamp ending in Z."
  }
}

variable "zone_ids" {
  description = "Two physical zones; names can map differently between accounts."
  type        = list(string)
  default     = ["use1-az1", "use1-az2"]

  validation {
    condition = (
      length(var.zone_ids) == 2 && length(distinct(var.zone_ids)) == 2 &&
      alltrue([for zone in var.zone_ids : contains(["use1-az1", "use1-az2", "use1-az4", "use1-az5", "use1-az6"], zone)])
    )
    error_message = "Choose two distinct supported us-east-1 zones; EKS disallows use1-az3."
  }
}

variable "vpc_cidr" {
  type    = string
  default = "10.42.0.0/16"

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr)) && can(regex("^10[.][0-9]+[.]0[.]0/16$", var.vpc_cidr))
    error_message = "Choose an aligned private 10.x.0.0/16 block and check existing networks before planning."
  }
}

variable "operator_principal_arn" {
  description = "Private non-root IAM user or role with explicit cluster administration access."
  type        = string
  sensitive   = true

  validation {
    condition = (
      startswith(var.operator_principal_arn, "arn:aws:iam::${var.account_id}:") &&
      can(regex("^arn:aws:iam::[0-9]{12}:(user|role)/[A-Za-z0-9_+=,.@/-]+$", var.operator_principal_arn))
    )
    error_message = "Use a non-root IAM user/role in the expected account, not an STS session or wildcard principal."
  }
}

variable "operator_cidrs" {
  description = "Private current operator public IPv4 /32 allowlist; never commit personal addresses."
  type        = list(string)
  sensitive   = true

  validation {
    condition = (
      length(var.operator_cidrs) >= 1 && length(var.operator_cidrs) <= 2 &&
      alltrue([for cidr in var.operator_cidrs : can(cidrnetmask(cidr)) && endswith(cidr, "/32")])
    )
    error_message = "Provide one or two exact IPv4 /32 operator addresses; broad internet CIDRs are rejected."
  }
}

variable "kubernetes_version" {
  type    = string
  default = "1.36"

  validation {
    condition     = var.kubernetes_version == "1.36"
    error_message = "Use the reviewed standard-support Kubernetes 1.36 profile."
  }
}

variable "node_ami_release" {
  description = "Exact AL2023 x86_64 standard release checked in the regional preflight."
  type        = string

  validation {
    condition     = can(regex("^1[.]36[.][0-9]+-[0-9]{8}$", var.node_ami_release))
    error_message = "Pin a Kubernetes 1.36 AL2023 release from the observed AWS recommendation."
  }
}

variable "addon_versions" {
  description = "Exact compatible versions selected by read-only EKS preflight."
  type        = map(string)

  validation {
    condition = (
      toset(keys(var.addon_versions)) == toset(["vpc-cni", "kube-proxy", "coredns", "eks-pod-identity-agent", "aws-ebs-csi-driver"]) &&
      alltrue([for version in values(var.addon_versions) : can(regex("^v[0-9]+[.][0-9]+[.][0-9]+-eksbuild[.][0-9]+$", version))])
    )
    error_message = "Pin all five compatible EKS addon versions; aliases and omitted addons are rejected."
  }
}

variable "system_addons_enabled" {
  description = "Enable CoreDNS/storage only after the operator installs and checks system network policies."
  type        = bool
  default     = false
}
