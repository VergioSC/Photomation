output "budget_name" {
  description = "Name of the created budget."
  value       = aws_budgets_budget.monthly.name
}

output "monthly_limit_usd" {
  description = "The monthly cap the alerts are measured against."
  value       = var.monthly_limit_usd
}
