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
