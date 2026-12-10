resource "aws_kinesis_stream" "events" {
  name             = "${var.project_name}-events"
  shard_count      = var.kinesis_shard_count
  retention_period = var.kinesis_retention_hours


  stream_mode_details {
    stream_mode = "PROVISIONED"
  }

  encryption_type = "KMS"
  kms_key_id      = aws_kms_key.main.arn
}

