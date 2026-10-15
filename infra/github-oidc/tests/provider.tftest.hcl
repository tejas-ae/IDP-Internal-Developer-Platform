mock_provider "aws" {}
variables {
  account_id = "111122223333"
  owner      = "test-owner"
  expires_at = "2026-10-20T00:00:00Z"
}
run "one_github_issuer_and_sts_audience" {
  command = plan
  assert {
    condition     = aws_iam_openid_connect_provider.github.url == "https://token.actions.githubusercontent.com" && aws_iam_openid_connect_provider.github.client_id_list == toset(["sts.amazonaws.com"])
    error_message = "Only the exact GitHub issuer and STS audience belong to this shared provider."
  }
}
