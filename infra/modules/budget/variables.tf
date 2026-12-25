variable "name" {
  description = "Name for the budget."
  type        = string
  default     = "photomation-fyp-monthly"
}

variable "monthly_limit_usd" {
  description = "Monthly spend cap in USD. Alerts fire as spend approaches it."
  type        = number
  default     = 20

  validation {
    condition     = var.monthly_limit_usd > 0
    error_message = "The monthly limit must be greater than zero."
  }
}

variable "alert_emails" {
  description = "Email addresses that receive budget alerts. Each must confirm the subscription once (AWS sends a confirmation email)."
  type        = list(string)

  validation {
    condition     = length(var.alert_emails) > 0
    error_message = "Provide at least one alert email, or the budget warns no one."
  }
}

variable "actual_thresholds_percent" {
  description = "Percentages of the cap at which to alert on ACTUAL spend."
  type        = list(number)
  default     = [50, 80, 100]
}

variable "forecast_threshold_percent" {
  description = "Percentage of the cap at which to alert on FORECASTED month-end spend."
  type        = number
  default     = 100
}

variable "filter_by_project_tag" {
  description = <<-EOT
    When true, the budget tracks only resources tagged project=photomation-fyp.
    Needs the "project" cost allocation tag activated in Billing first; until
    then set this false to track whole-account spend (a safe over-estimate).
  EOT
  type        = bool
  default     = false
}
