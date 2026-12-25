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

variable "name" {
  description = "Name prefix for all resources in this environment."
  type        = string
  default     = "photomation-fyp"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "az_count" {
  description = "Number of availability zones to use."
  type        = number
  default     = 2
}

variable "uploads_bucket_name" {
  description = "Globally-unique name for the uploads bucket, e.g. photomation-fyp-uploads-<initials>."
  type        = string
}

variable "upload_retention_days" {
  description = "Days before an uploaded original is auto-expired."
  type        = number
  default     = 7
}

variable "upload_allowed_origins" {
  description = "Origins allowed to PUT via presigned URL (the web app's URLs)."
  type        = list(string)
  default     = ["http://localhost:5000"]
}
