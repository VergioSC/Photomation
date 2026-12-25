output "scores_table_name" {
  description = "Name of the per-photo scores table."
  value       = aws_dynamodb_table.scores.name
}

output "scores_table_arn" {
  description = "ARN of the scores table (for IAM)."
  value       = aws_dynamodb_table.scores.arn
}

output "batches_table_name" {
  description = "Name of the batch-progress table."
  value       = aws_dynamodb_table.batches.name
}

output "batches_table_arn" {
  description = "ARN of the batches table (for IAM)."
  value       = aws_dynamodb_table.batches.arn
}
