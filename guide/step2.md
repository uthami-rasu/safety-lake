# Step 2: KMS key + Kinesis stream (detailed, with code)

**Goal:** the project's encryption key and the stream every camera event goes into.
**Time:** about 30–45 minutes. **Tested:** this exact code works against your LocalStack (10/12/2026).

## Where you are on the map

You build the **Kinesis stream** that every event goes through, and the **KMS key** that encrypts the data.

![Architecture diagram with red boxes round Kinesis Streams and KMS](images/step2.png)

You **add** to the Step 1 code: 2 new files, and you extend 2 existing ones. The sandbox bucket from Step 1 stays.

```
infra/
├── versions.tf     (unchanged)
├── providers.tf    (unchanged)
├── variables.tf    + 2 variables
├── main.tf         (unchanged: sandbox bucket)
├── kms.tf          NEW: the project encryption key
├── kinesis.tf      NEW: the events stream
└── outputs.tf      + 4 outputs
```

---

## 2.0 Before you start

```bash
bash guide/prereqs.sh            # from the project root; every line OK (also starts LocalStack)
cd infra
tflocal plan
```

> **In one sentence:** Check that the tools and LocalStack are ready, then see whether Terraform wants to change anything.

If LocalStack was restarted since Step 1, the plan says `1 to add` (your sandbox bucket is gone: persistence is off).
Run `tflocal apply` first so you start from a clean state. That is break-it experiment C from Step 1 happening for real.

---

## 2.1 `infra/variables.tf`: add at the end

```hcl
variable "kinesis_shard_count" {
  description = "Shards in the events stream. 1 shard = 1,000 records/s, enough for 1,000 cameras."
  type        = number
  default     = 1
}

variable "kinesis_retention_hours" {
  description = "How long Kinesis keeps events (168 h = 7 days) so failed records can be replayed."
  type        = number
  default     = 168
}
```

> **In one sentence:** Two settings: how many lanes the stream has (1), and how many days it remembers events (7).

Why:
- `type = number` this time: Terraform rejects `"one"` or `"1"` in quotes.
- **1 shard:** a shard takes 1 MB/s or 1,000 records/s. We need ~20 records/s (200 cameras), and even the 1,000-camera
  load test needs only ~100/s. More shards = more cost for no benefit.
- **168 hours:** the default is 24 h. 7 days lets you **replay** events after a bug (the alert Lambda's on-failure queue
  only stores *pointers*; the data must still be in the stream). Longer retention costs extra on real AWS.

---

## 2.2 `infra/kms.tf`: new file

```hcl
resource "aws_kms_key" "main" {
  description             = "${var.project_name}: encrypts every data store"
  enable_key_rotation     = true
  deletion_window_in_days = 7
}

resource "aws_kms_alias" "main" {
  name          = "alias/${var.project_name}"
  target_key_id = aws_kms_key.main.key_id
}
```

> **In one sentence:** Make one encryption key for the whole project, and give it an easy name: `alias/safety-lake`.

Why:
- **One customer-managed key for the whole project.** Every later step (SNS, SQS, the 4 buckets) encrypts with it.
  Unlike the AWS-managed default keys, you control **who may use it** (key policy + IAM) and every use is logged in
  CloudTrail.
- `enable_key_rotation`: AWS creates new key material every year automatically; old data stays readable.
  Security reviews check this.
- `deletion_window_in_days = 7`: a KMS key is **never deleted immediately**. Destroy only schedules deletion, because
  deleting a key makes every byte encrypted with it unreadable forever. 7 days is the minimum safety net.
- **The alias** (`alias/safety-lake`) is a readable name for the key. Key IDs are random UUIDs; code and people use the alias.
- No `key_policy` here: the default policy lets IAM policies decide access. In Step 4 each role gets `kms:` permissions
  in its own IAM policy.

---

## 2.3 `infra/kinesis.tf`: new file

```hcl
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
```

> **In one sentence:** Make the stream that every camera event goes into: 1 lane, 7 days of memory, locked with our key.

Why:
- The stream is named `safety-lake-events`.
- `PROVISIONED`: you choose the number of shards. The other mode, `ON_DEMAND`, scales by itself but costs more at a
  steady, predictable rate like ours (~20 events/s all day). Interview question: when would you pick on-demand? (Spiky,
  unpredictable traffic, or when you can't size it yet.)
- `encryption_type = "KMS"` + `kms_key_id`: every record is encrypted at rest with **your** key.
- `aws_kms_key.main.arn` is a **reference** to the key in `kms.tf`. Terraform sees that the stream depends on the key,
  so it creates the key first and destroys it last. You never write the order yourself.

---

## 2.4 `infra/outputs.tf`: add at the end (keep the two sandbox outputs)

```hcl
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
```

> **In one sentence:** Print the names and IDs of the key and the stream, so we can use them later.

Why: other tools can read these values, for example `tflocal output -raw events_stream_name`, instead of you copying them by hand.

---

## 2.5 Run it (inside `infra/`)

| # | Command | You should see |
|---|---|---|
| 1 | `tflocal fmt` | nothing, or the files it tidied |
| 2 | `tflocal validate` | `Success! The configuration is valid.` |
| 3 | `tflocal plan` | `Plan: 3 to add, 0 to change, 0 to destroy.` (key, alias, stream) |
| 4 | `tflocal apply` → `yes` | `Apply complete! Resources: 3 added` and 6 outputs (2 sandbox + 4 new) |
| 5 | `awsl kinesis describe-stream-summary --stream-name safety-lake-events --query 'StreamDescriptionSummary.[StreamStatus,OpenShardCount,RetentionPeriodHours,EncryptionType]' --output text` | `ACTIVE  1  168  KMS` |
| 6 | `awsl kms list-aliases --query 'Aliases[?AliasName==\`alias/safety-lake\`].AliasName' --output text` | `alias/safety-lake` |
| 7 | `awsl kms get-key-rotation-status --key-id alias/safety-lake --output text` | a line containing `True` |
| 8 | `tflocal plan` | `No changes.` |

Expected end of step 4:

```
Apply complete! Resources: 3 added, 0 changed, 0 destroyed.

Outputs:

events_stream_arn = "arn:aws:kinesis:us-east-1:000000000000:stream/safety-lake-events"
events_stream_name = "safety-lake-events"
kms_alias = "alias/safety-lake"
kms_key_arn = "arn:aws:kms:us-east-1:000000000000:key/<random-id>"
sandbox_bucket_arn = "arn:aws:s3:::safety-lake-sandbox-local"
sandbox_bucket_name = "safety-lake-sandbox-local"
```

`000000000000` is LocalStack's fake account ID; real AWS shows your 12-digit account.

---

## 2.6 Send one event by hand (your first data!)

Put a record in:

```bash
awsl kinesis put-record --stream-name safety-lake-events --partition-key CAM-001 \
  --data '{"event_id":"test-1","camera_id":"CAM-001","type":"person_count"}'
```

> **In one sentence:** Put one test event into the stream by hand.

You see a `ShardId`, a long `SequenceNumber` and `"EncryptionType": "KMS"`.

Read it back:

```bash
IT=$(awsl kinesis get-shard-iterator --stream-name safety-lake-events \
  --shard-id shardId-000000000000 --shard-iterator-type TRIM_HORIZON \
  --query ShardIterator --output text)
awsl kinesis get-records --shard-iterator "$IT" --query 'Records[0].Data' --output text | base64 -d; echo
```

> **In one sentence:** Put a bookmark at the oldest event, read from there, and decode it back to normal text.

You see your JSON again: `{"event_id":"test-1","camera_id":"CAM-001","type":"person_count"}`.

What just happened:
- **Partition key** `CAM-001` decides the shard. All events of one camera go to the same shard, so they stay **in order**.
- **Sequence number**: the record's position in the shard. Consumers remember it to continue where they stopped.
- **Shard iterator**: a bookmark for reading. `TRIM_HORIZON` = start at the oldest record still kept; `LATEST` = only new ones.
- **Data comes back base64-encoded**: Kinesis stores bytes, not text. That is why you pipe it through `base64 -d`.
  Your Lambda in Step 4 must decode it the same way.

Note: your AWS CLI is version 1, which sends `--data` as plain text. With AWS CLI version 2 you would add
`--cli-binary-format raw-in-base64-out`. Good to know when you follow AWS docs, which use version 2.

---

## 2.7 Break it on purpose

**A. Scale up.** `tflocal plan -var="kinesis_shard_count=2"`. Is it a replace (`-/+`) or an update (`~`)? Compare with
renaming the bucket in Step 1.

<details><summary>Answer</summary>

`~ shard_count = 1 -> 2`, `1 to change`: an **in-place update**. Kinesis can split shards while running (`UpdateShardCount`),
so no data is lost and producers keep writing. A bucket *name* cannot change, so that was a replace. Always check
which one a plan shows before typing `yes`.
</details>

**B. Invalid value.** `tflocal plan -var="kinesis_retention_hours=10"`. Who rejects it, and when?

<details><summary>Answer</summary>

`Error: expected retention_period to be in the range (24 - 8760), got 10`. The **AWS provider** checks it during
`plan`, before anything is sent to AWS. Kinesis keeps data between 24 hours and 365 days (8,760 h).
</details>

**C. Destroy the key.** `tflocal destroy` → `yes`, then:
`awsl kms describe-key --key-id <the kms_key_arn output> --query 'KeyMetadata.KeyState' --output text`.
What state is the key in, and why? Then `tflocal apply` again.

<details><summary>Answer</summary>

`PendingDeletion`. AWS waits the deletion window (7 days) before really deleting a key, because data encrypted with it
would become unreadable forever. During the window you can cancel (`cancel-key-deletion`). `apply` creates a **new**
key and points the alias at it. In real AWS a forgotten key costs $1/month until it is deleted.
</details>

---

## 2.8 Commit

```bash
cd ..               # project root
git status          # only infra/*.tf files changed; no state files
git add infra/variables.tf infra/kms.tf infra/kinesis.tf infra/outputs.tf
git commit -m "step 2: project KMS key and encrypted Kinesis events stream"
```

> **In one sentence:** Look at what changed, then save the step 2 files in git.

---

## 2.9 Write in `guide/notes.md`

1. Why 1 shard, and when would you add more?
2. Why 7-day retention instead of the default 24 h?
3. Why does the partition key matter for ordering?
4. Why can a KMS key not be deleted immediately?
5. Your answers to A, B, C.

**Done when:** the 8 commands gave the expected results, you sent and read back an event, `notes.md` has your
answers, and the commit exists. Then say **"review step 2"**. Next is Step 3: the generator that sends 200 cameras' worth of
events into this stream.

---

## 2.10 Your questions answered

### Why a KMS key?
Kinesis is where camera events land first. Your own key (not the default AWS one) gives:
- **Access control on the data itself**: Kinesis permission is not enough, you also need permission on the key
  (step 7: the Lambda role needs `kms:Decrypt`).
- **Audit**: every use of the key is logged in CloudTrail ("who read the safety data?").
- **Kill switch**: disable the key and all the data becomes unreadable at once.

The same key is reused for S3, DynamoDB and SNS later, which is why it is `alias/safety-lake`, not `kinesis-key`.

### Is a stream like a Kafka topic?
Yes: **stream = topic**. Creating `aws_kinesis_stream` is like creating a topic. There are no brokers or ZooKeeper to
run (AWS runs them). Nothing is auto-created: sending to a stream that does not exist is an error.

### What is a shard?
**Shard = Kafka partition**, with fixed capacity: write 1 MB/s or 1,000 records/s, read 2 MB/s.
Each record has a **partition key**; Kinesis hashes it to pick the shard. Key = `camera_id` means one camera's
events go to one shard, in order (step 3).

Our load: ~20 events/s × ~0.5 KB ≈ 10 KB/s, about 1% of one shard, so **1 shard**, `PROVISIONED`
(`ON_DEMAND` is for unpredictable traffic and costs more at a small steady load).

**Interview question:** *traffic grows 100×, what breaks first?* (Hint: the per-shard limits, and one noisy camera.)

---

## If something goes wrong

| Error | Fix |
|---|---|
| `Could not connect to the endpoint URL` | LocalStack is down: `bash guide/prereqs.sh` |
| `Reference to undeclared resource` | a typo: `aws_kms_key.main` must match `resource "aws_kms_key" "main"` exactly |
| `Unknown options: --cli-binary-format` | you are on AWS CLI v1: drop that option (see 2.6) |
| `AlreadyExistsException: alias/safety-lake` | an alias from an old run is still there: `awsl kms delete-alias --alias-name alias/safety-lake`, then apply |
| `ResourceInUseException` on the stream | the stream exists but is not in your state: `awsl kinesis delete-stream --stream-name safety-lake-events`, wait 10 s, apply |
