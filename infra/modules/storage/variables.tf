variable "bucket_name" {
  description = "Globally-unique name for the uploads bucket."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.bucket_name))
    error_message = "Must be a valid S3 bucket name."
  }
}

variable "uploads_prefix" {
  description = "Key prefix under which originals are uploaded (per-user prefixes nest below this)."
  type        = string
  default     = "uploads/"
}

variable "retention_days" {
  description = "Days before an uploaded original is auto-expired. Cost and privacy control."
  type        = number
  default     = 7

  validation {
    condition     = var.retention_days >= 1
    error_message = "Retention must be at least one day."
  }
}

variable "allowed_origins" {
  description = "Origins allowed to PUT via presigned URL (the web app's URLs). Avoid '*'."
  type        = list(string)
  default     = ["http://localhost:5000"]
}
