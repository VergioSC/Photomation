output "state_bucket" {
  description = "Name of the S3 bucket holding Terraform state. Put this in the other stacks' backend \"s3\" block."
  value       = aws_s3_bucket.state.id
}

output "lock_table" {
  description = "Name of the DynamoDB lock table. Put this in the other stacks' backend \"s3\" block as dynamodb_table."
  value       = aws_dynamodb_table.locks.name
}

output "region" {
  description = "Region the state backend lives in."
  value       = var.region
}
