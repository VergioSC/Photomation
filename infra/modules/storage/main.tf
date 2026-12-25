# Storage: the S3 bucket photos are uploaded to.
#
# Photographers' originals land here via short-lived presigned PUT URLs, under a
# per-user key prefix. The bucket is private, encrypted, and expires its objects
# after a set number of days so a forgotten shoot does not sit in storage (and
# cost) forever - and so the privacy promise ("your photos do not linger") is
# enforced by the bucket, not by remembering to clean up.
#
# An S3 ObjectCreated event is what drives the pipeline; the notification wiring
# itself is added with the queue module (it needs the SQS ARN).

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

resource "aws_s3_bucket" "uploads" {
  bucket = var.bucket_name
}

# Never public: these are someone's photographs.
resource "aws_s3_bucket_public_access_block" "uploads" {
  bucket                  = aws_s3_bucket.uploads.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

# Versioning: an overwrite or delete does not destroy the only copy. Combined
# with lifecycle expiry below, old versions are also cleaned up on a schedule.
resource "aws_s3_bucket_versioning" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  versioning_configuration {
    status = "Enabled"
  }
}

# Auto-delete originals after a retention window. This is both a cost control
# and the privacy policy: uploads do not outlive the job that needed them.
resource "aws_s3_bucket_lifecycle_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    id     = "expire-originals"
    status = "Enabled"
    filter {
      prefix = var.uploads_prefix
    }
    expiration {
      days = var.retention_days
    }
    noncurrent_version_expiration {
      noncurrent_days = var.retention_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 3
    }
  }
}

# CORS: the browser PUTs directly to S3 with a presigned URL, which is a
# cross-origin request from the web app's domain, so the bucket must allow it.
# Allowed origins are passed in rather than "*", so only the app can upload.
resource "aws_s3_bucket_cors_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  cors_rule {
    allowed_methods = ["PUT", "GET", "HEAD"]
    allowed_origins = var.allowed_origins
    allowed_headers = ["*"]
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

# Refuse any non-TLS request to the bucket.
resource "aws_s3_bucket_policy" "uploads_tls_only" {
  bucket = aws_s3_bucket.uploads.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.uploads.arn,
        "${aws_s3_bucket.uploads.arn}/*",
      ]
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}
