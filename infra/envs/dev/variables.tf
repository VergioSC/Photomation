variable "region" {
  description = "AWS region for the dev deployment."
  type        = string
  default     = "ap-southeast-1"
}

variable "monthly_budget_usd" {
  description = "Monthly spend cap in USD for the budget alarm."
  type        = number
  default     = 20
}

variable "budget_alert_emails" {
  description = "Emails that receive budget alerts. Each confirms once via AWS."
  type        = list(string)
}

variable "budget_filter_by_project_tag" {
  description = "Track only project=photomation-fyp spend (needs the tag activated for cost allocation first)."
  type        = bool
  default     = false
}
