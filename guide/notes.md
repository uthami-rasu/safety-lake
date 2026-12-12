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

## Step 5: raw storage with Firehose

Firehose copies every event from the stream into a locked S3 bucket. Full guide: [step5.md](step5.md).

Quiz: answer out loud first, then open the answer.

**Q1. What is a delete marker, and why did the first delete "work"?**

<details><summary>Answer</summary>

A normal delete does not remove the file. S3 puts a "deleted" label (the **delete marker**) on top, so the file looks gone.
The real data is the **version** underneath, and the lock protects that. Deleting the version gives `AccessDenied`.
</details>

**Q2. COMPLIANCE or GOVERNANCE: when would you choose each?**

<details><summary>Answer</summary>

- **COMPLIANCE**: nobody can delete early, not even the root user. For legal or safety evidence.
- **GOVERNANCE**: people with a special permission can delete early. For learning, testing and protection against accidents.
</details>

**Q3. Why are the raw data and the Iceberg tables in different buckets?**

<details><summary>Answer</summary>

Our lock rule covers the **whole bucket**. Iceberg must delete old files when it tidies up, and the lock would stop it.
</details>

**Q4. Trust policy or permissions policy: what is the difference?**

<details><summary>Answer</summary>

- **Trust policy**: **who** may wear the uniform (only the Firehose service, for our account).
- **Permissions policy**: **what** they may do while wearing it (read our stream, write to the raw bucket, use our key,
  write the error log).
</details>

**Q5. Why are folders named by arrival time and not by event time?**

<details><summary>Answer</summary>

Events can arrive late. With arrival folders, a late event lands in **today's** folder, so the daily job finds it by reading
only the last 2 days of folders. With event-time folders it would go into an old folder that nobody reads again.
</details>

**Q6. Why are 60-second files a problem on real AWS?**

<details><summary>Answer</summary>

They are too small. By default S3 does not move files under 128 KB to Glacier, so we would keep paying the normal price.
Many small files also make Athena slow. On AWS use 900 seconds.
</details>

**Q7. Break-it A: `raw_lock_days=1`. Who rejects it?**

<details><summary>Answer</summary>

Our own `validation` block, during `plan`. Nothing is sent to AWS. Files move to Glacier at day 90, so the lock can't be shorter.
</details>

**Q8. Break-it B: how do you bring a "deleted" file back?**

<details><summary>Answer</summary>

Delete the **delete marker**. The version underneath shows up again. So the lock stops data *loss*, but someone can still
*hide* files, and CloudTrail shows who did it.
</details>

**Q9. Break-it C: what would `tflocal destroy` do now?**

<details><summary>Answer</summary>

It removes almost everything, then fails with `BucketNotEmpty`: the raw files are locked, and the artifacts bucket still holds
CloudTrail logs. A LocalStack restart clears it. On real AWS the raw bucket would stay for a year.
</details>

**Interview question: an admin's password is stolen. Can the attacker destroy the safety evidence?**

<details><summary>Answer</summary>

- **Delete the files?** No. The COMPLIANCE lock stops everyone.
- **Hide them?** Yes, with delete markers. We can undo that.
- **Make them unreadable?** Yes, this is the weak point: they could schedule deletion of the **KMS key**. The files would
  still be there, but nobody could ever read them.

What helps: the key waits 7 days before it is really deleted, so we can cancel if we notice. So add an alarm on "key disabled" and
"key deletion scheduled", and don't let everyday admins delete keys.
</details>
