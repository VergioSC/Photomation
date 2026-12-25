output "budget_name" {
  description = "The monthly budget alarm's name."
  value       = module.budget.budget_name
}

output "monthly_budget_usd" {
  description = "The monthly cap alerts are measured against."
  value       = module.budget.monthly_limit_usd
}
