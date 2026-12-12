output "sandbox_bucket_name" {
  description = "Name of the learning bucket."
  value       = aws_s3_bucket.sandbox.bucket
}


output "sandbox_bucket_arn" {
  description = "ARN of the learning bucket."
  value       = aws_s3_bucket.sandbox.arn
}


output "kms_key_arn" {
  description = "ARN of the project KMS key."
  value       = aws_kms_key.main.arn
}

output "kms_alias" {
  description = "Alias of the project KMS key."
  value       = aws_kms_alias.main.name
}

output "events_stream_name" {
  description = "Name of the Kinesis stream every event goes into."
  value       = aws_kinesis_stream.events.name
}

output "events_stream_arn" {
  description = "ARN of the Kinesis events stream."
  value       = aws_kinesis_stream.events.arn
}
output "raw_bucket_name" {
  description = "Locked bucket that holds the original events."
  value       = aws_s3_bucket.data["raw"].bucket
}

output "firehose_name" {
  description = "Name of the Firehose that copies the stream to the raw bucket."
  value       = aws_kinesis_firehose_delivery_stream.raw.name
}