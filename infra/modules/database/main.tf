# Database: DynamoDB tables for per-photo scores and batch progress.
#
# On-demand billing: you pay per request, nothing between runs, which suits a
# scale-to-zero pipeline that is idle most of the time. Two tables:
#
#   scores  - one item per scored photo, keyed by (batch_id, photo_key). The
#             worker writes here with a CONDITIONAL put (attribute_not_exists),
#             so an at-least-once redelivery writes the same item at most once -
#             that is what makes processing idempotent.
#   batches - one item per batch, holding the expected total and an atomic
#             counter of how many photos are done. The worker increments the
#             counter with an atomic ADD; when done == total the aggregator runs.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

resource "aws_dynamodb_table" "scores" {
  name         = "${var.name}-scores"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "batch_id"
  range_key    = "photo_key"

  attribute {
    name = "batch_id"
    type = "S"
  }
  attribute {
    name = "photo_key"
    type = "S"
  }

  point_in_time_recovery {
    enabled = var.point_in_time_recovery
  }

  server_side_encryption {
    enabled = true
  }

  tags = { Name = "${var.name}-scores" }
}

resource "aws_dynamodb_table" "batches" {
  name         = "${var.name}-batches"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "batch_id"

  attribute {
    name = "batch_id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = var.point_in_time_recovery
  }

  server_side_encryption {
    enabled = true
  }

  tags = { Name = "${var.name}-batches" }
}
