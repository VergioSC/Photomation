# Queue: the SQS work queue, its dead-letter queue, and the S3 -> SQS wiring.
#
# When a photo lands in the uploads bucket, S3 publishes an ObjectCreated event
# to this queue; a worker picks it up and scores that one object. Delivery is
# at-least-once, so the worker is idempotent (a conditional DynamoDB write).
#
# Two queues:
#   - the main queue, with a visibility timeout set ABOVE the worst-case
#     per-photo processing time, so a slow photo is not redelivered while a
#     worker is still on it.
#   - a dead-letter queue, where a message lands after max_receive_count failed
#     attempts, so one poison image cannot loop forever.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.name}-dlq"
  message_retention_seconds = var.dlq_retention_seconds
  sqs_managed_sse_enabled   = true
  tags                      = { Name = "${var.name}-dlq" }
}

resource "aws_sqs_queue" "work" {
  name                       = "${var.name}-work"
  visibility_timeout_seconds = var.visibility_timeout_seconds
  message_retention_seconds  = var.retention_seconds
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })

  tags = { Name = "${var.name}-work" }
}

# Let the uploads bucket (and only it) send messages to the work queue.
resource "aws_sqs_queue_policy" "allow_s3" {
  queue_url = aws_sqs_queue.work.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowS3SendMessage"
      Effect    = "Allow"
      Principal = { Service = "s3.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.work.arn
      Condition = {
        ArnEquals    = { "aws:SourceArn" = var.source_bucket_arn }
        StringEquals = { "aws:SourceAccount" = var.account_id }
      }
    }]
  })
}

# The S3 notification: ObjectCreated under the uploads prefix -> the work queue.
# Depends on the queue policy existing first, or S3 rejects the configuration.
resource "aws_s3_bucket_notification" "uploads_to_queue" {
  bucket = var.source_bucket_name

  queue {
    queue_arn     = aws_sqs_queue.work.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = var.uploads_prefix
  }

  depends_on = [aws_sqs_queue_policy.allow_s3]
}
