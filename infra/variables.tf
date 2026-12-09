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
