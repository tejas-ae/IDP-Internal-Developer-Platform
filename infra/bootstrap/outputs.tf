output "state_bucket_name" {
  description = "State storage created by the bootstrap operator."
  value       = aws_s3_bucket.state.id
}

output "foundation_backend" {
  description = "Noncredential backend settings for the future foundation root."
  value = {
    bucket               = var.state_bucket_name
    region               = var.region
    key                  = module.foundation_state_access.state_key
    encrypt              = true
    use_lockfile         = true
    workspace_key_prefix = module.foundation_state_access.workspace_key_prefix
    allowed_account_ids  = [var.account_id]
  }
  sensitive = true
}

output "foundation_state_policy" {
  description = "State access policy only; attaching it to a restricted role is later work."
  value       = module.foundation_state_access.policy_json
}
