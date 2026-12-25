output "work_queue_url" {
  description = "URL of the work queue (workers poll this)."
  value       = aws_sqs_queue.work.id
}

output "work_queue_arn" {
  description = "ARN of the work queue (for IAM and autoscaling on queue depth)."
  value       = aws_sqs_queue.work.arn
}

output "work_queue_name" {
  description = "Name of the work queue (for the ApproximateNumberOfMessages metric)."
  value       = aws_sqs_queue.work.name
}

output "dlq_url" {
  description = "URL of the dead-letter queue."
  value       = aws_sqs_queue.dlq.id
}

output "dlq_arn" {
  description = "ARN of the dead-letter queue (for the DLQ-depth alarm)."
  value       = aws_sqs_queue.dlq.arn
}
