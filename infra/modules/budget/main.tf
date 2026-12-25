# Budget alarm: the cost safety net, applied before anything billable.
#
# A monthly AWS Budgets limit that emails you as spend approaches it. This is
# deliberately the FIRST billable-adjacent thing deployed, so a misconfigured
# resource in a later stack cannot quietly run up a bill before you hear about
# it. AWS Budgets itself is free (the first two budgets per account cost
# nothing).
#
# Thresholds fire at ACTUAL spend crossing the given percentages, plus one
# FORECASTED alert, which warns you if AWS projects you will blow the cap by
# month end even before actual spend gets there.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

resource "aws_budgets_budget" "monthly" {
  name         = var.name
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Watch only this project's spend, by the tag every resource carries, so a
  # shared account's other costs do not drown the signal. AWS must have cost
  # allocation for the "project" tag activated for this filter to populate;
  # until then the budget simply tracks total account cost, which is a safe
  # over-estimate.
  dynamic "cost_filter" {
    for_each = var.filter_by_project_tag ? [1] : []
    content {
      name   = "TagKeyValue"
      values = ["user:project$photomation-fyp"]
    }
  }

  # Actual-spend alerts at each threshold percentage.
  dynamic "notification" {
    for_each = toset(var.actual_thresholds_percent)
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = var.alert_emails
    }
  }

  # One forecasted alert: warns before actual spend arrives.
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = var.forecast_threshold_percent
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = var.alert_emails
  }
}
