variable "name" {
  description = "Name prefix for the tables."
  type        = string
  default     = "photomation-fyp"
}

variable "point_in_time_recovery" {
  description = "Enable PITR on the tables. Cheap insurance against accidental data loss."
  type        = bool
  default     = true
}
