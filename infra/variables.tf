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

