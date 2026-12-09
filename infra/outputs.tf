output "sandbox_bucket_name" {
  description = "Name of the learning bucket."
  value       = aws_s3_bucket.sandbox.bucket
}


output "sandbox_bucket_arn" {
  description = "ARN of the learning bucket."
  value       = aws_s3_bucket.sandbox.arn
}