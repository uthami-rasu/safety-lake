variable "project_name" {

  description = "Short name used as a prefix for every resource."
  type        = string
  default     = "safety-lake"
}

variable "environment" {

  description = "Where this runs: local (LocalStack) or aws."
  type        = string
  default     = "local"
}


variable "aws_region" {
  description = "AWS region for every resource."
  type        = string
  default     = "us-east-1"
}


variable "kinesis_shard_count" {
  description = "Shards in the events stream. 1 shard = 1,000 records/s, enough for 1,000 cameras."
  type        = number
  default     = 1
}


variable "kinesis_retention_hours" {

  description = "how long Kinesis keeps  events (168 h = 7 days) so failed records can be replayed."
  type        = number
  default     = 168
}





variable "raw_lock_mode" {

  description = "Object Lock mode for raw data: COMPLIANCE (nobody can delete) or GOVERNANCE (special permission can)."

  type    = string
  default = "COMPLIANCE"

  validation {
    condition = contains(["COMPLIANCE", "GOVERNANCE"], var.raw_lock_mode)

    error_message = "raw_lock_mode must be COMPLIANCE or GOVERNANCE."
  }
}

variable "raw_lock_days" {

  description = "How many days raw data cannot be deleted. Files are deleted 1 day after the lock ends."
  type        = number
  default     = 365

  validation {
    condition     = var.raw_lock_days >= 90
    error_message = "raw_lock_days must be at least 90: files move to Glacier at day 90, before they are deleted."
  }
}


variable "firehose_buffer_seconds" {
  description = "Firehose writes a file at least this often. 60 locally (fast feedback),900 on AWS (bigger files)."

  type    = number
  default = 60
}

