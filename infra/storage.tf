locals {
  buckets = {
    raw       = "${var.project_name}-raw-${var.environment}"
    lake      = "${var.project_name}-lake-${var.environment}"
    athena    = "${var.project_name}-athena-${var.environment}"
    artifacts = "${var.project_name}-artifacts-${var.environment}"

  }
}

resource "aws_s3_bucket" "data" {
  for_each = local.buckets

  bucket              = each.value
  object_lock_enabled = each.key == "raw"
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  for_each = aws_s3_bucket.data

  bucket = each.value.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.main.arn
    }
    bucket_key_enabled = true
  }
}


resource "aws_s3_bucket_public_access_block" "data" {
  for_each = aws_s3_bucket.data

  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "data" {
  for_each = toset(["raw", "artifacts"])

  bucket = aws_s3_bucket.data[each.key].id

  versioning_configuration {
    status = "Enabled"
  }
}


# ---------- raw: locked, then archived, then deleted ----------
resource "aws_s3_bucket_object_lock_configuration" "raw" {
  bucket = aws_s3_bucket.data["raw"].id

  rule {
    default_retention {
      mode = var.raw_lock_mode
      days = var.raw_lock_days
    }
  }

  depends_on = [aws_s3_bucket_versioning.data]
}

resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.data["raw"].id

  rule {
    id     = "archive-then-delete"
    status = "Enabled"
    filter {}

    transition {
      days          = 90
      storage_class = "GLACIER_IR"
    }

    expiration {
      days = var.raw_lock_days + 1
    }

    noncurrent_version_expiration {
      noncurrent_days = 1
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  rule {
    id     = "remove-empty-delete-markers"
    status = "Enabled"
    filter {}

    expiration {
      expired_object_delete_marker = true
    }
  }

  depends_on = [aws_s3_bucket_versioning.data]
}


# ---------- athena: query results are throw-away ----------
resource "aws_s3_bucket_lifecycle_configuration" "athena" {
  bucket = aws_s3_bucket.data["athena"].id

  rule {
    id     = "delete-old-results"
    status = "Enabled"
    filter {}

    expiration {
      days = 7
    }
  }
}