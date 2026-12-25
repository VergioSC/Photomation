variable "region" {
  description = "AWS region for the state backend."
  type        = string
  default     = "ap-southeast-1"
}

variable "state_bucket_name" {
  description = <<-EOT
    Globally-unique name for the S3 bucket that stores Terraform state.
    S3 bucket names are global across all AWS accounts, so pick something
    unique, e.g. "photomation-fyp-tfstate-<your-initials>".
  EOT
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.state_bucket_name))
    error_message = "Must be a valid S3 bucket name (lowercase letters, digits, dots, hyphens; 3-63 chars)."
  }
}

variable "lock_table_name" {
  description = "Name for the DynamoDB table used for Terraform state locking."
  type        = string
  default     = "photomation-fyp-tf-locks"
}
