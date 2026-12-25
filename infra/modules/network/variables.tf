variable "name" {
  description = "Name prefix for network resources."
  type        = string
  default     = "photomation-fyp"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "az_count" {
  description = "How many availability zones to spread across. Two is enough and keeps interface-endpoint cost down."
  type        = number
  default     = 2

  validation {
    condition     = var.az_count >= 1 && var.az_count <= 3
    error_message = "az_count must be between 1 and 3."
  }
}

variable "availability_zones" {
  description = "AZ names to use, in order. Defaults suit ap-southeast-1."
  type        = list(string)
  default     = ["ap-southeast-1a", "ap-southeast-1b", "ap-southeast-1c"]
}
