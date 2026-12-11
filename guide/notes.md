## Step 1: Infra setup

Learned how to create resources with Terraform.

## Step 2: KMS key + Kinesis stream

- Created a KMS key. Why? → [answer](step2.md#why-a-kms-key)
- Created a Kinesis stream. Is it like a Kafka topic, auto-created? → [answer](step2.md#is-a-stream-like-a-kafka-topic)
- Doubt about shards → [answer](step2.md#what-is-a-shard)
- Q2: Why 7-day retention instead of the default 24 h? → more time to read back. If the reader breaks on Friday
  night and is fixed on Monday, 24 h means Saturday's events are already gone; 7 days lets us replay them.
- Q4: Why can a KMS key not be deleted immediately? → data encrypted with it would be unreadable forever.
  So AWS puts it in `PendingDeletion` for 7-30 days (we set 7) and you can cancel.
- Q5: Break-it exercises ([step2.md 2.7](step2.md#27-break-it-on-purpose)):
  - A. shard_count 1 → 2: `~` in-place update (Kinesis splits shards live), not a replace like renaming a bucket.
  - B. retention 10 h: rejected at `plan` by the AWS provider (allowed range 24 to 8,760 h), nothing sent to AWS.
  - C. destroy, then describe the key: `PendingDeletion`. `apply` makes a new key and moves the alias to it.
