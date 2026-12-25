output "budget_name" {
  description = "The monthly budget alarm's name."
  value       = module.budget.budget_name
}

output "monthly_budget_usd" {
  description = "The monthly cap alerts are measured against."
  value       = module.budget.monthly_limit_usd
}

output "vpc_id" {
  description = "The VPC id."
  value       = module.network.vpc_id
}

output "private_subnet_ids" {
  description = "Private subnets for the workers and web tasks."
  value       = module.network.private_subnet_ids
}

output "uploads_bucket" {
  description = "The uploads bucket name."
  value       = module.storage.bucket_name
}

output "work_queue_url" {
  description = "The work queue URL."
  value       = module.queue.work_queue_url
}

output "dlq_arn" {
  description = "The dead-letter queue ARN."
  value       = module.queue.dlq_arn
}

output "scores_table" {
  description = "The per-photo scores table name."
  value       = module.database.scores_table_name
}

output "batches_table" {
  description = "The batch-progress table name."
  value       = module.database.batches_table_name
}
