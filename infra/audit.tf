locals {
  trail_name = "${var.project_name}-audit"
  trail_arn  = "arn:aws:cloudtrail:${var.aws_region}:${data.aws_caller_identity.current.account_id}:trail/${local.trail_name}"
}

# ---------- CloudTrail may write its logs into the artifacts bucket ----------
data "aws_iam_policy_document" "artifacts_bucket" {
  statement {
    sid       = "CloudTrailChecksBucket"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.data["artifacts"].arn]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }

  statement {
    sid       = "CloudTrailWritesLogs"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.data["artifacts"].arn}/cloudtrail/AWSLogs/${data.aws_caller_identity.current.account_id}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }
  }
}

resource "aws_s3_bucket_policy" "artifacts" {
  bucket = aws_s3_bucket.data["artifacts"].id
  policy = data.aws_iam_policy_document.artifacts_bucket.json
}

# ---------- the trail: who touched the raw data? ----------
resource "aws_cloudtrail" "audit" {
  name                       = local.trail_name
  s3_bucket_name             = aws_s3_bucket.data["artifacts"].id
  s3_key_prefix              = "cloudtrail"
  kms_key_id                 = aws_kms_key.main.arn
  enable_log_file_validation = true

  event_selector {
    read_write_type           = "All"
    include_management_events = true

    data_resource {
      type   = "AWS::S3::Object"
      values = ["${aws_s3_bucket.data["raw"].arn}/"]
    }
  }

  depends_on = [aws_s3_bucket_policy.artifacts, aws_kms_key_policy.main]
}