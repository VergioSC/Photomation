output "bucket_name" {
  description = "Name of the uploads bucket."
  value       = aws_s3_bucket.uploads.id
}

output "bucket_arn" {
  description = "ARN of the uploads bucket (for IAM policies and the S3->SQS notification)."
  value       = aws_s3_bucket.uploads.arn
}

output "uploads_prefix" {
  description = "Key prefix originals are uploaded under."
  value       = var.uploads_prefix
}
