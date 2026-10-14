variable "region" {
  description = "The selected commercial AWS region."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[1-9][0-9]*$", var.region))
    error_message = "Use a commercial AWS region name."
  }
}

variable "account_id" {
  description = "Private expected account ID; the provider rejects a different account."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "The expected account ID must contain twelve digits."
  }
}

variable "state_bucket_name" {
  description = "A globally unique project bucket name without account identifiers."
  type        = string

  validation {
    condition     = can(regex("^idp-state-[a-z0-9]{12,40}$", var.state_bucket_name))
    error_message = "Use idp-state- followed by twelve to forty lowercase letters or digits."
  }
}

variable "owner" {
  description = "Person responsible for retained resources and cleanup."
  type        = string

  validation {
    condition     = length(trimspace(var.owner)) > 0 && length(var.owner) <= 128
    error_message = "Set a nonempty owner of at most 128 characters."
  }
}

variable "expires_at" {
  description = "UTC review/deletion deadline; the tag does not perform automatic deletion."
  type        = string

  validation {
    condition     = can(formatdate("YYYY-MM-DD", var.expires_at)) && endswith(var.expires_at, "Z")
    error_message = "Set an RFC 3339 timestamp ending in Z."
  }
}
