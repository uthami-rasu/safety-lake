# Step 5: raw storage with Firehose (detailed, with code)

**Goal:** every camera event is saved in S3, unchanged, and nobody can change or delete it for a year.
**Time:** about half a day. **Tested:** this code works against your LocalStack (12/12/2026):
every generator event arrived in S3, deleting a locked file was refused, and CloudTrail wrote audit logs.

## Where you are on the map

You build **Firehose**, the locked **S3 raw bucket** and its move to **Glacier**, plus the **IAM** role and the **CloudTrail** audit log.
You also create the empty lake, Athena and artifacts buckets, which later steps fill.

![Architecture diagram with red boxes round Firehose, S3 raw bucket, Glacier, IAM and CloudTrail](images/step5.png)

In the Razz hotel story, Firehose is the **delivery boy**: he takes copies of the order slips from the rail and files
them in a **locked archive**. Not even the manager has the key until the year is over.

```
infra/
├── variables.tf    + 3 variables
├── storage.tf      NEW: the 4 buckets, the lock, the lifecycle
├── firehose.tf     NEW: the role, the error log, the Firehose
├── kms.tf          + a key policy (CloudTrail must be allowed to use the key)
├── audit.tf        NEW: CloudTrail
└── outputs.tf      + 2 outputs
generator/
├── generate.py       1 line changes
└── test_generate.py  + 1 test
```

It is a long step. Stop after any section: each one can be applied by itself.

---

## 5.0 Before you start

```bash
bash guide/prereqs.sh                 # from the project root; every line OK
source .venv/bin/activate
source generator/localstack.env
(cd infra && tflocal plan)            # "No changes."; if it wants to add things, run tflocal apply first
```

> **In one sentence:** Start LocalStack, switch on Python, load the LocalStack settings, and check that Terraform is up to date.

`tflocal` may print a long "deprecated, use lstk" warning. It still works; ignore it.

---

## 5.1 Experiment first: what does a lock really do? (15 min)

Do this by hand, before any Terraform. The whole step depends on it.

```bash
awsl s3api create-bucket --bucket lock-test --object-lock-enabled-for-bucket
awsl s3api get-bucket-versioning --bucket lock-test        # "Enabled": Object Lock turns versioning on by itself
awsl s3api put-object-lock-configuration --bucket lock-test --object-lock-configuration \
  '{"ObjectLockEnabled":"Enabled","Rule":{"DefaultRetention":{"Mode":"COMPLIANCE","Days":1}}}'

echo hello > /tmp/hello.txt
V=$(awsl s3api put-object --bucket lock-test --key hello.txt --body /tmp/hello.txt --query VersionId --output text)
echo "$V"
```

> **In one sentence:** Make a test bucket that locks every file for 1 day, then put one file in it.

Now try to delete it in two ways:

| # | Command | Result |
|---|---|---|
| 1 | `awsl s3api delete-object --bucket lock-test --key hello.txt` | **works?!** `"DeleteMarker": true` |
| 2 | `awsl s3api head-object --bucket lock-test --key hello.txt` | `404 Not Found` |
| 3 | `awsl s3api delete-object --bucket lock-test --key hello.txt --version-id "$V"` | `AccessDenied … because object protected by object lock` |
| 4 | `awsl s3api get-object --bucket lock-test --key hello.txt --version-id "$V" /tmp/back.txt && cat /tmp/back.txt` | `hello` |

**What happened:** a delete *without* a version ID does not delete anything. S3 puts a **delete marker** on top, so the
file *looks* gone (2). The real data is the **version** underneath: it is still there (4) and it cannot be
removed (3). The lock protects versions, not names.

`lock-test` now cannot be deleted until tomorrow. On LocalStack it disappears at the next restart.

**Two lock modes:**

| Mode | Who can delete early |
|---|---|
| `GOVERNANCE` | someone with the permission `s3:BypassGovernanceRetention` |
| `COMPLIANCE` | **nobody**: not an admin, not the root user, not AWS support |

> **Warning for real AWS:** never try `COMPLIANCE` with 365 days "to see if it works". You would pay for those files
> for a year and could not delete them. On real AWS use `-var="raw_lock_mode=GOVERNANCE"` while learning.

---

## 5.2 One line in the generator: end every event with a newline

Firehose glues records together exactly as they are. Our events have no line break, so a file would look like
`{...}{...}{...}` on one line, and Athena (step 6) would not read it as separate rows.

In `generator/generate.py`, change one line in `to_record`:

```python
        "Data": (json.dumps(event) + "\n").encode("utf-8"),
```

> **In one sentence:** Put every event on its own line, so SQL can read them one by one later.

Add to the end of `generator/test_generate.py`:

```python
def test_record_ends_with_newline():
    assert to_record(make_event(1, NOW))["Data"].endswith(b"\n")
```

> **In one sentence:** Check that every event ends with a new line.

`pytest -q generator` → `8 passed`.

One JSON object per line is called **JSON Lines** (or NDJSON). It is the normal format for raw events in a data lake.

---

## 5.3 `infra/variables.tf`: add at the end

```hcl
variable "raw_lock_mode" {
  description = "Object Lock mode for raw data: COMPLIANCE (nobody can delete) or GOVERNANCE (special permission can)."
  type        = string
  default     = "COMPLIANCE"

  validation {
    condition     = contains(["COMPLIANCE", "GOVERNANCE"], var.raw_lock_mode)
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
  description = "Firehose writes a file at least this often. 60 locally (fast feedback), 900 on AWS (bigger files)."
  type        = number
  default     = 60
}
```

> **In one sentence:** Three settings: how strong the lock is, how long it lasts, and how often Firehose writes a file.

- `validation`: Terraform stops a wrong value during `plan`, before anything is created.
- **365 and 90:** S3 refuses a lifecycle that deletes files before it archives them. Files are archived at day 90, so
  the lock can't be shorter than that.

---

## 5.4 `infra/storage.tf`: new file

### Part 1: four buckets, encrypted and private

```hcl
locals {
  buckets = {
    raw       = "${var.project_name}-raw-${var.environment}"
    lake      = "${var.project_name}-lake-${var.environment}"
    athena    = "${var.project_name}-athena-${var.environment}"
    artifacts = "${var.project_name}-artifacts-${var.environment}"
  }
}

# ---------- all four buckets ----------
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
```

> **In one sentence:** Make four private, encrypted buckets, and keep old file versions in two of them.

- **`locals` + `for_each`:** one block creates four buckets. `each.key` is `raw`, `lake`, …; `each.value` is the full
  name. Refer to one of them as `aws_s3_bucket.data["raw"]`.
- **`object_lock_enabled = each.key == "raw"`:** true only for the raw bucket. The lock applies to a **whole bucket**.
  Iceberg (step 7) must delete old files, so it needs its own bucket. That is why there are four (decision D13).
- **`bucket_key_enabled`:** without it, S3 calls KMS for every single file, and each call costs money. With it, S3
  reuses one bucket-level key for a while. Same security, far fewer calls.
- **Public access block:** all four switches on. Nothing in a safety data lake should ever be public.
- **Versioning only on `raw` and `artifacts`:** raw needs it for the lock. The lake does not: Iceberg keeps its own
  history, and S3 versions would store every old file twice.

### Part 2: the lock and the lifecycle

```hcl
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
```

> **In one sentence:** Lock each file for a year, make it cheaper after 90 days, then delete it completely.

- **`default_retention`:** every new file is locked automatically. Firehose doesn't have to do anything.
- **Day 90 → `GLACIER_IR`:** much cheaper storage that can still be read immediately. The other Glacier classes need
  minutes or hours to restore a file first (decision D8).
- **Day 366 → delete:** one day *after* the lock ends. Because the bucket has versions, deleting takes two steps:
  `expiration` adds a delete marker, then `noncurrent_version_expiration` removes the real data a day later. Without
  that second rule you would pay for hidden old versions forever. This is a very common S3 cost mistake.
- **The second rule** cleans up the leftover markers. It is separate because S3 does not allow it in the same
  `expiration` as `days`.
- **`filter {}`:** the rule applies to the whole bucket.

### Part 3: the Athena results bucket

```hcl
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
```

> **In one sentence:** Throw away old query results after 7 days.

Query results can always be created again, so delete them after a week.

**Try it now:** `cd infra && tflocal apply`. This takes about a minute: the provider waits for the lifecycle rules.

---

## 5.5 `infra/firehose.tf`: new file

### Part 1: who may use the role (the trust policy)

```hcl
data "aws_caller_identity" "current" {}

# ---------- who may use the role ----------
data "aws_iam_policy_document" "firehose_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["firehose.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "firehose" {
  name               = "${var.project_name}-firehose-delivery"
  assume_role_policy = data.aws_iam_policy_document.firehose_trust.json
}
```

> **In one sentence:** Make a role (a uniform) that only the Firehose service in our account may wear.

An IAM role has **two** policies. People mix them up in interviews all the time:
- **Trust policy:** *who* may put on this uniform. Here: only the Firehose service.
- **Permissions policy** (part 2): *what* the person wearing it may do.

The `ExternalId` condition limits it to Firehoses in **your** account, so another AWS customer cannot trick the
Firehose service into using your role. This problem is called the **confused deputy**.

### Part 2: what the role may do (least privilege)

```hcl
# ---------- what the role may do ----------
data "aws_iam_policy_document" "firehose" {
  statement {
    sid = "ReadStream"
    actions = [
      "kinesis:DescribeStream",
      "kinesis:GetShardIterator",
      "kinesis:GetRecords",
      "kinesis:ListShards",
    ]
    resources = [aws_kinesis_stream.events.arn]
  }

  statement {
    sid = "RawBucket"
    actions = [
      "s3:GetBucketLocation",
      "s3:ListBucket",
      "s3:ListBucketMultipartUploads",
    ]
    resources = [aws_s3_bucket.data["raw"].arn]
  }

  statement {
    sid = "WriteRawObjects"
    actions = [
      "s3:PutObject",
      "s3:AbortMultipartUpload",
    ]
    resources = ["${aws_s3_bucket.data["raw"].arn}/*"]
  }

  statement {
    sid = "UseProjectKey"
    actions = [
      "kms:Decrypt",
      "kms:GenerateDataKey",
    ]
    resources = [aws_kms_key.main.arn]
  }

  statement {
    sid       = "WriteErrorLogs"
    actions   = ["logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.firehose.arn}:*"]
  }
}

resource "aws_iam_role_policy" "firehose" {
  name   = "delivery"
  role   = aws_iam_role.firehose.id
  policy = data.aws_iam_policy_document.firehose.json
}
```

> **In one sentence:** Firehose may read our stream, write to the raw bucket, use our key and write its error log, and nothing else.

- Read **one** stream, write to **one** bucket, use **one** key. No `"*"` in any resource.
- **Bucket vs objects:** `s3:ListBucket` needs the bucket ARN; `s3:PutObject` needs the ARN with `/*`. Mixing them up
  is the most common S3 policy bug.
- **Two KMS permissions:** `Decrypt` to read the encrypted stream, `GenerateDataKey` to write encrypted files.
- **No `s3:DeleteObject` and no `s3:GetObject`:** the delivery boy can put slips in, but not read or remove them.

> LocalStack does **not** check IAM permissions by default. A missing permission works here and fails on real AWS,
> so read this policy carefully yourself.

### Part 3: the error log and the Firehose

```hcl
# ---------- error logs ----------
resource "aws_cloudwatch_log_group" "firehose" {
  name              = "/aws/kinesisfirehose/${var.project_name}-raw"
  retention_in_days = 30
}

resource "aws_cloudwatch_log_stream" "firehose" {
  name           = "S3Delivery"
  log_group_name = aws_cloudwatch_log_group.firehose.name
}

# ---------- the delivery stream ----------
resource "aws_kinesis_firehose_delivery_stream" "raw" {
  name        = "${var.project_name}-raw"
  destination = "extended_s3"

  kinesis_source_configuration {
    kinesis_stream_arn = aws_kinesis_stream.events.arn
    role_arn           = aws_iam_role.firehose.arn
  }

  extended_s3_configuration {
    role_arn           = aws_iam_role.firehose.arn
    bucket_arn         = aws_s3_bucket.data["raw"].arn
    buffering_interval = var.firehose_buffer_seconds
    buffering_size     = 64
    compression_format = "GZIP"

    prefix              = "raw/"
    error_output_prefix = "errors/"

    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.firehose.name
      log_stream_name = aws_cloudwatch_log_stream.firehose.name
    }
  }

  depends_on = [
    aws_iam_role_policy.firehose,
    aws_s3_bucket_object_lock_configuration.raw,
  ]
}
```

> **In one sentence:** Copy every event from the stream into the raw bucket, and write down any errors.

- **Source and destination:** read the stream, write to S3. It is fully managed: no server and no code.
- **Buffering:** Firehose writes a file when 60 seconds have passed **or** 64 MB have collected, whichever is first.
- **`prefix = "raw/"`:** AWS adds the **UTC arrival time** by itself: `raw/2026/12/12/08/`. Arrival time, not event
  time: a late event goes in today's folder and step 7 sorts it into the right day (decision D5).
- **`error_output_prefix`:** files that could not be processed go to `errors/` instead of vanishing.
- **`depends_on`:** Firehose needs its permissions before it starts, and the lock must exist before the first file
  arrives. A file written before the lock would be unprotected.

---

## 5.6 `infra/kms.tf`: add at the end

CloudTrail (next section) encrypts its logs with your key, so the key must allow it.

```hcl
data "aws_iam_policy_document" "kms" {
  statement {
    sid       = "AccountAdmin"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  statement {
    sid       = "CloudTrailEncryptsLogs"
    actions   = ["kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = ["*"]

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
}

resource "aws_kms_key_policy" "main" {
  key_id = aws_kms_key.main.key_id
  policy = data.aws_iam_policy_document.kms.json
}
```

> **In one sentence:** We stay in control of the key, and CloudTrail may use it to encrypt its logs.

- A key has its own **key policy**. An AWS service from outside must be allowed here.
- **Never forget `AccountAdmin`.** A key policy *replaces* the default one. Without this statement, nobody can manage
  the key any more, not even you.
- `resources = ["*"]` is correct here: in a key policy it means "this key".

---

## 5.7 `infra/audit.tf`: new file

Object Lock proves nobody **changed** the data. CloudTrail shows who **touched** it.

### Part 1: let CloudTrail write into the artifacts bucket

```hcl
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
```

> **In one sentence:** Let CloudTrail, and only our own trail, put its logs in the artifacts bucket.

`trail_arn` is written by hand as text. If it used the trail resource, Terraform would go round in a circle: the trail
needs the bucket policy, and the policy needs the trail.

### Part 2: the trail

```hcl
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
```

> **In one sentence:** Write down everyone who reads, writes or deletes a file in the raw bucket.

- **Management events** = changes to resources ("who created this bucket?").
- **Data events** = reads and writes of files ("who downloaded this file?"). They are **off by default** and cost
  extra, so we turn them on for the raw bucket only.
- **`enable_log_file_validation`:** adds signed digests, so you can prove the logs themselves were not edited.
- The logs go in the **artifacts** bucket. In the raw bucket, writing a log would create another event to log, forever.

---

## 5.8 `infra/outputs.tf`: add at the end

Start on a **new line** after the last `}`.

```hcl
output "raw_bucket_name" {
  description = "Locked bucket that holds the original events."
  value       = aws_s3_bucket.data["raw"].bucket
}

output "firehose_name" {
  description = "Name of the Firehose that copies the stream to the raw bucket."
  value       = aws_kinesis_firehose_delivery_stream.raw.name
}
```

> **In one sentence:** Print the names of the raw bucket and the Firehose, so we can use them later.

---

## 5.9 Apply it (inside `infra/`)

| # | Command | You should see |
|---|---|---|
| 1 | `tflocal fmt && tflocal validate` | `Success! The configuration is valid.` |
| 2 | `tflocal plan` | `Plan: 25 to add, 0 to change, 0 to destroy.` (fewer if you already applied part of it) |
| 3 | `tflocal apply` → `yes` | `Apply complete!` after 1–2 minutes |
| 4 | `tflocal plan` | `No changes.` |
| 5 | `awsl firehose describe-delivery-stream --delivery-stream-name safety-lake-raw --query DeliveryStreamDescription.DeliveryStreamStatus` | `"ACTIVE"` |

---

## 5.10 Send events and find them in S3

From the project root:

```bash
python generator/generate.py --duration 120 --weapon-rate 0.01     # sent=2400 failed=0
sleep 10
B=safety-lake-raw-local
awsl s3 ls s3://$B/raw/ --recursive | tail -3
```

> **In one sentence:** Act like 200 cameras for 2 minutes, then look at the files that arrived in S3.

```
2026-12-12 14:25:00    3482 raw/2026/12/12/08/safety-lake-raw-2026-12-12-08-55-00-dfd7ed8d-…
```

The folder says `08` while your clock said 14:25: folders are in **UTC**.

Download everything and count:

```bash
rm -rf /tmp/raw && awsl s3 cp s3://$B/raw/ /tmp/raw --recursive > /dev/null
find /tmp/raw -type f -exec cat {} + | wc -l                                 # 2400
find /tmp/raw -type f -exec cat {} + | jq -r .type | sort | uniq -c          # about 24 weapons
```

> **In one sentence:** Download all the files, count the events, and count how many there are of each type.

The 1,200 events from step 3 are **not** there. A new Firehose starts reading from **now**, it does not go back. They are
still in the stream for 7 days.

### Where LocalStack differs from real AWS

| | LocalStack | Real AWS |
|---|---|---|
| Compression | ignored: files are plain text | real `.gz` files |
| Buffering | ignored: about one file per second | one file per 60 s (or 64 MB) |
| `!{timestamp:yyyy}` in a prefix | not replaced, you get that text as a folder name | replaced by the date |
| IAM permissions | not checked by default | checked |

The third row is why we use the plain `raw/` prefix instead of `year=…/month=…/`: it gives the **same folders** in both
places. Step 6 can read this layout too.

**File size matters on real AWS.** 60 seconds of our data is only about 200 KB before compression. By default S3 does not
move files under 128 KB to Glacier, so these small files would never be archived. Small files also make Athena slow. For
AWS use `-var="firehose_buffer_seconds=900"`.

---

## 5.11 Prove it is protected

```bash
K=$(awsl s3api list-objects-v2 --bucket $B --prefix raw/ --query 'Contents[0].Key' --output text)
V=$(awsl s3api head-object --bucket $B --key "$K" --query VersionId --output text)

awsl s3api head-object --bucket $B --key "$K" \
  --query '[ObjectLockMode,ObjectLockRetainUntilDate,ServerSideEncryption]'     # COMPLIANCE, a year from now, aws:kms
awsl s3api delete-object --bucket $B --key "$K" --version-id "$V"                # AccessDenied
```

> **In one sentence:** Show that a file is locked and encrypted, then try to delete it and get refused.

Now see yourself in the audit log (wait about 20 seconds first):

```bash
rm -rf /tmp/ct && awsl s3 cp s3://safety-lake-artifacts-local/cloudtrail/ /tmp/ct --recursive --exclude '*/CloudTrail/' > /dev/null
find /tmp/ct -name '*.json.gz' -exec gzip -dc {} + \
  | jq -r '.Records[] | select(.eventName == "DeleteObject") | "\(.eventTime) \(.eventName) \(.requestParameters.key)"'
```

> **In one sentence:** Download the audit logs and find your own delete attempt.

Your delete attempt is listed. On real AWS, logs arrive after several minutes, and a refused call also shows
`"errorCode": "AccessDenied"` (LocalStack leaves that out).

---

## 5.12 Break it on purpose

**A. A lock that is too short.** `tflocal plan -var="raw_lock_days=1"`. Who rejects it?

<details><summary>Answer</summary>

`Error: Invalid value for variable … raw_lock_days must be at least 90`. **Your own** `validation` block, during `plan`.
In step 2 the AWS provider rejected a bad retention value; here you wrote the rule yourself.
</details>

**B. Bring a "deleted" file back.** Delete a raw file *without* a version ID. How do you get it back?

<details><summary>Answer</summary>

Delete the **delete marker**:

```bash
awsl s3api delete-object --bucket $B --key "$K"
M=$(awsl s3api list-object-versions --bucket $B --prefix "$K" --query 'DeleteMarkers[0].VersionId' --output text)
awsl s3api delete-object --bucket $B --key "$K" --version-id "$M"
awsl s3api head-object --bucket $B --key "$K" --query ObjectLockMode      # it is back
```

> **In one sentence:** Delete a file, then remove its delete marker, and the file is back.

The marker itself is not locked, only the data is. So the lock stops data *loss*, but someone can still *hide* files.
CloudTrail shows who did it.
</details>

**C. Think (don't run it):** what would `tflocal destroy` do now?

<details><summary>Answer</summary>

It destroys almost everything, then fails with `BucketNotEmpty` (409) for the raw bucket: the files are locked, so the
bucket can't be emptied. The artifacts bucket fails too, because of its CloudTrail logs. On LocalStack a restart clears
everything. On real AWS the raw bucket would stay, and cost money, for a year. That is the lock doing its job.
</details>

---

## 5.13 Commit

```bash
git status          # no state files, nothing from /tmp
git add infra/*.tf infra/.terraform.lock.hcl generator/ guide/ docs/
git commit -m "step 5: locked raw storage, Firehose delivery and CloudTrail audit"
```

> **In one sentence:** Check that no secret files are included, then save step 5 in git.

---

## 5.14 Write in `guide/notes.md`

1. What is a delete marker, and why did the first delete "work"?
2. COMPLIANCE or GOVERNANCE: when would you choose each?
3. Why are the raw data and the Iceberg tables in different buckets?
4. Trust policy or permissions policy: what is the difference?
5. Why are folders named by arrival time and not by event time?
6. Why are 60-second files a problem on real AWS?
7. Your answers to A, B, C.

**Interview question:** *"An admin's password is stolen. Can the attacker destroy the safety evidence?"* (Hint: think
about the lock, delete markers, and also the KMS key.)

**Done when:**
- The number of events in `raw/` matches what the generator sent.
- Deleting a raw file **version** fails with `AccessDenied`.
- Your delete attempt appears in the CloudTrail log.
- `tflocal plan` shows no changes, `notes.md` has your answers, and the commit exists.

Then say **"review step 5"**. Next is step 6: ask these files questions with SQL.

---

## If something goes wrong

| Error | Fix |
|---|---|
| `connection refused` on 4566 | LocalStack is down: `bash guide/prereqs.sh`, then `tflocal apply` |
| `Reference to undeclared resource "aws_s3_bucket" "raw"` | the buckets are in one block: write `aws_s3_bucket.data["raw"]` |
| `Reference to undeclared local value … trail_arn` | `kms.tf` needs `audit.tf`: create both before you apply |
| Apply seems stuck on the lifecycle rules | normal, about a minute |
| No files in `raw/` | did you run `source generator/localstack.env`? Was the Firehose `ACTIVE` **before** you sent events? |
| `wc -l` shows 0 but the files are there | the newline from 5.2 is missing |
| `BucketNotEmpty` on destroy | see break-it C |

**Still to check on real AWS:** S3 needs a checksum on every upload into a locked bucket. LocalStack accepts Firehose's
files, but the AWS documentation does not clearly say that real Firehose sends that checksum. Test it with a small
`GOVERNANCE` bucket before relying on it.
