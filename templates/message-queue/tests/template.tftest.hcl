mock_provider "aws" {}
variables {
  account_id = "111122223333"
  service_id = "f4f61d41-83c1-4a7f-a332-28bf685b0797"
  keep_days  = 4
  attempts   = 5
}
run "encrypted_queue_with_second_queue" {
  command = apply
  assert {
    condition = (
      aws_sqs_queue.messages.name == "idp-f4f61d4183c14a7fa33228bf685b0797" &&
      aws_sqs_queue.messages.message_retention_seconds == 345600 &&
      aws_sqs_queue.messages.sqs_managed_sse_enabled &&
      aws_sqs_queue.failed.sqs_managed_sse_enabled &&
      jsondecode(aws_sqs_queue.messages.redrive_policy).maxReceiveCount == 5 &&
      jsondecode(aws_sqs_queue.messages.redrive_policy).deadLetterTargetArn == aws_sqs_queue.failed.arn
    )
    error_message = "Failing messages must end up in the encrypted second queue."
  }
}
run "reject_too_many_days" {
  command = plan
  variables { keep_days = 15 }
  expect_failures = [var.keep_days]
}
