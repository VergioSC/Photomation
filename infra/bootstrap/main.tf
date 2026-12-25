# Bootstrap: the remote Terraform state backend.
#
# Chicken-and-egg: this stack CREATES the S3 bucket and DynamoDB lock table that
# every other stack stores its state in, so this one stack keeps its own state
# locally. Applied once, first. After it exists, the other stacks point their
# backend "s3" block at the bucket and table named here.
#
# Cost: an empty, versioned S3 bucket and a tiny on-demand DynamoDB table are
# effectively free until real state is written to them.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

provider "aws" {
  region = var.region

  # Every resource this project creates carries this tag, so the whole project
  # is findable and can be torn down together.
  default_tags {
    tags = {
      project   = "photomation-fyp"
      managedby = "terraform"
      stack     = "bootstrap"
    }
  }
}

# The bucket that holds Terraform state for every other stack.
resource "aws_s3_bucket" "state" {
  bucket = var.state_bucket_name
}

# State files describe infrastructure and can contain secrets, and a bad apply
# can corrupt them - versioning keeps every previous version recoverable.
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

# State must never be world-readable; block every form of public access.
resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Refuse any request to this bucket that is not over TLS.
resource "aws_s3_bucket_policy" "state_tls_only" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.state.arn,
        "${aws_s3_bucket.state.arn}/*",
      ]
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}

# The lock table stops two applies running at once and clobbering state.
# On-demand billing: it is read/written only during a terraform run, so there is
# nothing to pay for between runs.
resource "aws_dynamodb_table" "locks" {
  name         = var.lock_table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "LockID"

  attribute {
    name = "LockID"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }
}
