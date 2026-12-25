variable "name" {
  description = "Name prefix for the queues."
  type        = string
  default     = "photomation-fyp"
}

variable "visibility_timeout_seconds" {
  description = <<-EOT
    How long a received message is hidden from other workers. Must exceed the
    worst-case per-photo processing time, or a slow photo gets redelivered and
    processed twice. 300s (5 min) covers a large RAW plus ML scoring on CPU.
  EOT
  type        = number
  default     = 300
}

variable "retention_seconds" {
  description = "How long a message lives in the work queue if never processed."
  type        = number
  default     = 345600 # 4 days
}

variable "dlq_retention_seconds" {
  description = "How long a poison message is kept in the DLQ for inspection."
  type        = number
  default     = 1209600 # 14 days, the SQS maximum
}

variable "max_receive_count" {
  description = "Failed receives before a message is moved to the DLQ. Bounds retries so a poison image cannot loop."
  type        = number
  default     = 5
}

variable "source_bucket_name" {
  description = "Name of the uploads bucket that notifies this queue."
  type        = string
}

variable "source_bucket_arn" {
  description = "ARN of the uploads bucket (for the send-message permission)."
  type        = string
}

variable "uploads_prefix" {
  description = "Only objects under this prefix trigger a message."
  type        = string
  default     = "uploads/"
}

variable "account_id" {
  description = "AWS account id, to scope the S3 send-message permission."
  type        = string
}
