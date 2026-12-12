# Build guide: Safety Events Data Lake

You write the code. Each step has a **goal**, **what to build**, **things to learn** (look them up in the AWS / Terraform docs),
**hints** (no finished code) and **done when** (checks you run yourself). Finish one step before the next.
Architecture: [../docs/architecture.md](../docs/architecture.md).

**Prerequisites:** run `bash guide/prereqs.sh` before step 0, and again whenever something seems broken
(it also starts LocalStack if it is stopped).

**Each step is collapsible:** click a step title to open or close it (VS Code: open the Markdown preview,
`Ctrl+Shift+V`). Keep only the step you are working on open.

**Order: data first.** Do the steps in this order, so real data flows early and the trial's Glue / Athena time is
used well: **0 → 1 → 2 → 3 → 5 → 6 → 7 → 4 → 8 → 9 → 10 → 11** (step 4, the real-time alerts, comes after the data lake).

**Working rules**
- One git commit per step (`step 3: event generator`).
- After each step, write 3 lines in `guide/notes.md`: what you built, what surprised you, what broke.
- Stuck? Ask for a **hint**, not the answer. Finished a step? Ask for a **review**.
- Everything runs against LocalStack (`http://localhost:4566`); nothing touches real AWS until step 11.
- **Every step from 2 on includes its security, not later:** each component gets its **own IAM role** with only the
  permissions in the architecture's "IAM roles" table, and anything that stores data is **encrypted with the project
  KMS key** (created in step 2). Tags come automatically from `default_tags`.
- Your Ultimate trial has an end date. Check it in the LocalStack web app. If it is short, do steps 6 and 7 (Glue, Athena) early.

<details>
<summary><b>Step 0: project setup (30 min)</b></summary>

**Goal:** an empty project with the right folders, under git.

Build:
```
safety-lake/          (project root; the LocalStack folder `emulator/` sits next to it)
├── docs/            project documentation (already there: architecture.md, diagram)
├── guide/           this guide + your notes.md (already there)
├── infra/           Terraform
├── generator/       camera event simulator (Python)
├── lambdas/alert/   real-time alert function (Python)
├── glue/            PySpark ETL job
├── sql/             Athena report queries
└── tests/
```

Do, in this order:
1. **Tools:** run `bash guide/prereqs.sh`. It checks Docker, Terraform, uv, Python, git and LocalStack, and installs
   what is missing without sudo: `tflocal`, AWS CLI, the project `.venv` (boto3 + pytest). Run it again until every line is `OK`.
2. **Folders:** create `infra generator lambdas/alert glue sql tests` (`docs/` and `guide/` already exist).
3. **`.gitignore`** (project root) with: `.terraform/`, `*.tfstate`, `*.tfstate.*`, `localstack_providers_override.tf`,
   `.venv/`, `__pycache__/`, `.pytest_cache/`.
4. `git init`, then `git status`: `.venv/` must **not** be listed.
5. First commit: `step 0: project setup`.

**Done when:** `prereqs.sh` ends with "All … checks passed", `git status` is clean, and the first commit exists.

</details>

<details>
<summary><b>Step 1: first Terraform resource (1 h)</b></summary>

**Detailed version with full, tested code: [step1.md](step1.md).**

**Goal:** learn the Terraform loop (write → init → plan → apply → destroy) with one S3 bucket.

**Why a "sandbox" bucket, not `raw`:** the real raw bucket needs Object Lock, and Object Lock can only be switched on
when a bucket is **created**. So the raw bucket is built in step 5; this one is only for learning.

### 1.0 Before you start (2 min)

| Check | Command | Expected |
|---|---|---|
| LocalStack is up | `docker ps --filter name=aws-emulator` | `aws-emulator … (healthy)`. If not: `(cd ../emulator && docker compose up -d)` |
| tflocal installed (step 0) | `tflocal version` | `Terraform v1.15.x` |
| You are in the project root | `pwd` ends with `/safety-lake` | |

### 1.1 Exact names

| Thing | Exact value |
|---|---|
| Folder | `infra/` |
| Files | `infra/versions.tf`, `infra/providers.tf`, `infra/variables.tf`, `infra/main.tf`, `infra/outputs.tf` |
| Variables | `project_name` = `"safety-lake"`, `environment` = `"local"`, `aws_region` = `"us-east-1"` |
| Provider | `hashicorp/aws`, version `"~> 6.0"`; Terraform `required_version = ">= 1.10"` |
| Default tags | `project` = project_name, `environment` = environment, `managed_by` = `"terraform"` |
| Resource | type `aws_s3_bucket`, Terraform name `sandbox` |
| Bucket name | `safety-lake-sandbox-local` (built from the two variables, not typed as one string) |
| Outputs | `sandbox_bucket_name`, `sandbox_bucket_arn` |

### 1.2 What goes in each file (you type it)

**`infra/versions.tf`**: a `terraform { }` block containing
- `required_version` (value from the table)
- a `required_providers { }` block with one entry `aws = { source = "...", version = "..." }`

**`infra/providers.tf`**: a `provider "aws" { }` block containing
- `region = var.aws_region`
- a `default_tags { tags = { ... } }` block with the three tags from the table (use `var.` for the first two)

**`infra/variables.tf`**: three `variable "<name>" { }` blocks. Each has `type = string`, a `default`
(value from the table) and a one-line `description`.

**`infra/main.tf`**: one `resource "aws_s3_bucket" "sandbox" { }` with one argument:
- `bucket` built with string interpolation from `var.project_name` and `var.environment`
  so it becomes `safety-lake-sandbox-local` (syntax: `"${var.something}-text"`)

**`infra/outputs.tf`**: two `output "<name>" { value = ... }` blocks:
- `sandbox_bucket_name` → the bucket's `.bucket` attribute
- `sandbox_bucket_arn` → the bucket's `.arn` attribute
  (reference format: `<resource type>.<terraform name>.<attribute>`)

**`.gitignore`** (project root): make sure it also has `localstack_providers_override.tf`
(tflocal writes that file while it runs; it must never be committed). Keep `.terraform.lock.hcl` **in** git.

### 1.3 Commands, in this order (run inside `infra/`)

| # | Command | Expected result | What it teaches |
|---|---|---|---|
| 1 | `tflocal init` | "Terraform has been successfully initialized!"; a `.terraform/` folder and `.terraform.lock.hcl` appear | downloads the provider; the lock file pins its exact version |
| 2 | `tflocal fmt` | lists files it reformatted (or nothing) | standard formatting; run it before every commit |
| 3 | `tflocal validate` | "Success! The configuration is valid." | syntax / reference check, no AWS calls |
| 4 | `tflocal plan` | `Plan: 1 to add, 0 to change, 0 to destroy.` | shows what *would* change; nothing created yet |
| 5 | `tflocal apply` → type `yes` | `Apply complete! Resources: 1 added` + both outputs printed | creates the bucket |
| 6 | `awsl s3 ls` | `… safety-lake-sandbox-local` | proof it exists in LocalStack |
| 7 | `awsl s3api get-bucket-tagging --bucket safety-lake-sandbox-local` | the 3 tags | default_tags reached the bucket |
| 8 | `tflocal output` | the two outputs | how other tools read values from Terraform |
| 9 | `tflocal state list` | `aws_s3_bucket.sandbox` | what Terraform is tracking |
| 10 | `tflocal plan` again | `No changes.` | real world matches your code (no "drift") |
| 11 | `tflocal destroy` → `yes` | `Destroy complete! Resources: 1 destroyed.`; `awsl s3 ls` is empty | clean teardown |
| 12 | `tflocal apply` → `yes` | bucket is back | everything is reproducible from code |

### 1.4 Break it on purpose (10 min, the best way to learn)

1. In `variables.tf` change `environment` default to `"dev"`, then `tflocal plan`.
   Question: why does it say **replace** (`-/+`) and not "update"? Change it back.
2. Delete the bucket **outside** Terraform: `awsl s3 rb s3://safety-lake-sandbox-local`, then `tflocal plan`.
   Question: what does Terraform want to do, and why?
3. Restart LocalStack (`docker compose restart` in the emulator folder), then `tflocal plan`.
   Question: why does state still list the bucket, but the plan wants to create it again?
   (Hint: persistence is off on your plan.)

### 1.5 Commit

`git add` the `infra/*.tf` files, `.terraform.lock.hcl` and `.gitignore`; commit message `step 1: first terraform bucket`.
Run `git status` first: `terraform.tfstate`, `.terraform/` and `localstack_providers_override.tf` must **not** be listed.

### 1.6 Write in `guide/notes.md` (answer in your own words)

1. What does `terraform.tfstate` store, and why is it never committed?
2. Why is `.terraform.lock.hcl` committed?
3. What did each "break it" experiment show?

**Done when:** all 12 commands gave the expected result, the 3 experiments are answered in `notes.md`,
and the commit exists. Then say **"review step 1"**.

</details>

<details>
<summary><b>Step 2: KMS key + Kinesis stream (30 min)</b></summary>

**Detailed version with full, tested code: [step2.md](step2.md).**

**Goal:** the front door for every event.

Build, as Terraform:
1. A **KMS key** for the whole project with alias `alias/safety-lake`, key rotation on. Every later step encrypts with it.
2. A Kinesis Data Stream `safety-lake-events`: 1 shard, 168 h (7-day) retention, **encrypted with that KMS key**.
3. Outputs: stream name and ARN, KMS key ARN.

Learn: shards, partition key, retention, sequence numbers; KMS keys, aliases, key rotation, server-side encryption.

**Done when:** `awsl kinesis describe-stream-summary --stream-name safety-lake-events` shows `ACTIVE`, 1 shard,
retention 168 and `EncryptionType: KMS`; `awsl kms list-aliases` shows `alias/safety-lake`.

</details>

<details>
<summary><b>Step 3: event generator (2–3 h)</b></summary>

**Detailed version with full, tested code: [step3.md](step3.md).**

**Goal:** a Python program that behaves like 200 cameras.

Build `generator/generate.py` with options `--cameras 200`, `--interval 10` (seconds per camera),
`--weapon-rate 0.001` (chance an event is a weapon) and `--duration 300`.

Each event: `event_id` (uuid4), `camera_id` (`CAM-001`…), `site` (`site-01`…`site-10`, 20 cameras each),
`type` (`ppe_violation` / `person_count` / `weapon`), `confidence`, `ts` (UTC ISO-8601).

Learn: `boto3` Kinesis `put_records`, batching, partition keys, retrying partial failures.

Hints:
- Read the endpoint from an environment variable (`AWS_ENDPOINT_URL`), so the same code later runs against real AWS.
- `put_records` takes up to 500 records per call. Check `FailedRecordCount` and resend only the failed ones.
- Use `camera_id` as the partition key (why? write the answer in your notes).
- Add `--late-percent` to send some events with an old `ts`. You will need this to test late data in step 7.

**Done when:**
- You can read events back with `awsl kinesis get-shard-iterator` + `get-records`.
- 200 cameras for 60 s gives about 1,200 events.
- `pytest` tests cover event shape and site / camera numbering.

</details>

<details>
<summary><b>Step 4: real-time alert path (half a day): the most important step</b></summary>

**Goal:** a weapon event becomes exactly one alert within seconds.

Build (Terraform + Python):
1. DynamoDB table `alert-dedupe`: key `camera_id`, **TTL** attribute `expires_at`.
2. SNS topic `safety-alerts`. For testing, subscribe an **SQS queue** `safety-alerts-test` to it, so you can read the alerts.
3. SQS queue `alert-on-failure`. SNS topic and both queues **encrypted with the project KMS key**.
4. IAM role `alert-lambda` with exactly the permissions in the architecture's IAM table (read the stream, Get/Put on
   `alert-dedupe`, publish to `safety-alerts`, send to `alert-on-failure`, write logs, use the KMS key). Write the
   policy with `aws_iam_policy_document`, naming each resource ARN: no `"*"` resources.
5. Lambda `lambdas/alert/handler.py`, running as `alert-lambda`, with an **event source mapping** from Kinesis:
   - filter: only `type = weapon`
   - `maximum_retry_attempts = 2`, `bisect_batch_on_function_error = true`, `maximum_record_age_in_seconds = 300`
   - on-failure destination: `alert-on-failure`
6. Handler logic: decode the record → check DynamoDB "alerted in the last 5 min?" → if not, **publish to SNS first, then** write the dedupe item.

Learn: IAM roles and policies (trust policy vs permissions), Lambda event source mappings, filter criteria, Kinesis record base64 encoding, DynamoDB conditional writes, TTL, SNS → SQS.

Hints:
- Kinesis gives Lambda the data base64-encoded. Filter patterns match on the decoded JSON under `data`.
- Package the Lambda with Terraform's `archive_file` data source.
- Read the architecture doc's "Order of operations" before writing the handler.
- Unit-test the handler with fake events (no LocalStack needed) before deploying.

**Done when:**
- 1 weapon event → 1 message in `safety-alerts-test` within ~10 s.
- 3 weapon events from the same camera within 5 min → still **1** message.
- 1,000 non-weapon events → **0** Lambda invocations (check the Lambda logs).
- A deliberately broken event (invalid JSON) does **not** block a following good weapon event.
- The role's policy has no `"*"` resource (`awsl iam get-role-policy …`).

</details>

<details>
<summary><b>Step 5: raw storage with Firehose (half a day)</b></summary>

**Detailed version with full, tested code: [step5.md](step5.md).**

**Goal:** every event saved unchanged and unchangeable.

Build:
1. **First, a 15-minute experiment:** a bucket with Object Lock (compliance mode, short retention like 1 day) and
   versioning. Try to delete an object. Then point a test Firehose at it. If Firehose cannot write to it on LocalStack,
   note it in `notes.md` and ask for review before continuing.
2. The four buckets from the architecture's **Storage layout**: `safety-lake-raw-local`, `safety-lake-lake-local`,
   `safety-lake-athena-local`, `safety-lake-artifacts-local`, all encrypted with the project KMS key.
   Raw **must** be its own bucket: Object Lock is bucket-wide and would block Iceberg later.
3. The raw bucket: Object Lock 365 days, versioning, lifecycle (Glacier Instant Retrieval at 90 days,
   expire at 366 days, expire noncurrent versions), KMS encryption.
4. IAM role `firehose-delivery` (read the stream, write the raw bucket, use the KMS key; no read or delete on S3).
5. Firehose, running as `firehose-delivery`: source = Kinesis stream, destination = S3, GZIP, prefix `raw/` (Firehose adds the
   UTC arrival time: `raw/2026/12/12/08/`), error prefix. Use a **short buffer (60 s)** locally, 900 s on AWS.
   LocalStack ignores gzip, the buffer and `!{timestamp:…}` in prefixes, so don't use `year=…/` folders.

6. CloudTrail trail with **S3 data events on the raw bucket** (the auditors' record of every access), logs to the
   artifacts bucket. On LocalStack check early that it records anything; note the result.

Learn: Firehose buffering, S3 prefixes with timestamp namespaces, Object Lock modes, lifecycle rules, CloudTrail data events.

**Done when:**
- Run the generator for 2 min → files appear under `raw/<year>/<month>/<day>/<hour>/` and contain your JSON lines.
- `awsl s3api delete-object` on a raw file **with its `--version-id`** fails (without it, S3 only adds a delete marker).
- `tflocal plan` shows no changes after apply (your Terraform matches reality).

</details>

<details>
<summary><b>Step 6: catalog + first SQL (2–3 h)</b></summary>

**Goal:** query raw files with SQL.

Build: Glue database `safety_lake`, table `raw_events` (JSON SerDe, columns as in step 3, partition projection on
year/month/day/hour, with a `storage.location.template` because the folders are `2026/12/12/08`, not `year=2026/…`) **in Terraform**, and an Athena workgroup `safety-lake` (results in the athena bucket, encrypted,
per-query scan limit).

Then **Lake Formation** (Terraform): register the raw and lake bucket locations, make your Terraform identity the
data-lake admin, and grant `SELECT` on `raw_events` to the role you query with. On LocalStack Lake Formation is only
partly emulated: first check whether a missing grant really blocks a query, and write the result in `notes.md`.

Learn: Glue Data Catalog, SerDe, partition projection, Athena workgroups, Lake Formation grants vs IAM.

**Done when:** in Athena (via `awsl athena start-query-execution` or a small Python script),
`SELECT type, count(*) FROM raw_events GROUP BY type` returns numbers that match what the generator sent.

</details>

<details>
<summary><b>Step 7: Glue ETL into Iceberg (1 day)</b></summary>

**Goal:** a clean, deduplicated, late-data-safe table.

Build:
- Iceberg table `curated_events` in the **lake** bucket, defined **in Terraform** (`aws_glue_catalog_table` with
  `open_table_format_input` for Iceberg), never by hand: decision D6. Same for `daily_reports` in step 8.
- `glue/etl_job.py` (PySpark): read the last 2 days of arrivals from `raw_events` → validate (required fields,
  known types, confidence 0–1) → bad rows to `quarantine/` → **MERGE on `event_id`** into `curated_events`.
- IAM role `glue-etl` (read raw, read/write lake, read scripts; catalog access through a Lake Formation grant).
- Glue job in Terraform, running as `glue-etl`; upload the script to the artifacts bucket with `aws_s3_object`.

Learn: Glue jobs, Spark DataFrames, Iceberg MERGE INTO, idempotency.

**Done when:**
- Row count in `curated_events` = valid events sent.
- Running the job **twice** gives the **same** count.
- Late events (generator `--late-percent`) land in `curated_events` with their real event date.
- Invalid rows show up in `quarantine/`.

</details>

<details>
<summary><b>Step 8: reports + orchestration (1 day)</b></summary>

**Goal:** the daily pipeline runs by itself and tells the right people when it fails.

Build:
- `sql/daily_report.sql`: violations per site, per hour, per type, for the days that received new data, written to
  Iceberg `daily_reports` (MERGE or overwrite those days).
- Step Functions state machine: Glue job (wait for completion) → Athena `OPTIMIZE` + `VACUUM` → report SQL, each with
  `Retry`, and a `Catch` that publishes to SNS `ops-alerts`.
- EventBridge Scheduler: cron 01:00 daily, explicit time zone.
- IAM roles `step-functions` (start and watch the Glue job, run Athena in the workgroup, publish to `ops-alerts`) and
  `scheduler` (start only this state machine).

Learn: Step Functions service integrations (`.sync`), Retry / Catch, Amazon States Language.

**Done when:**
- A manual execution succeeds end to end.
- Running it twice does not change the report numbers.
- Breaking the Glue script on purpose → a message arrives in `ops-alerts` (subscribe a test queue again), **not** in `safety-alerts`.

</details>

<details>
<summary><b>Step 9: monitoring + dashboard (half a day)</b></summary>

Build:
- An alert to `ops-alerts` when the KMS key is disabled or scheduled for deletion (EventBridge rule on CloudTrail events):
  without the key, the locked raw files can't be read (step 5 review).
- CloudWatch alarms to `ops-alerts`, all six from the architecture: Lambda IteratorAge > 30 s, on-failure queue not
  empty, Firehose delivery errors, Glue job failed, rows in `quarantine/`, data freshness.
- Grafana in Docker with the Athena data source showing `daily_reports`, querying as the read-only `athena-reader` role.
- **Secrets Manager** secret `safety-lake/grafana` holding the Grafana admin password; Grafana reads it at start-up,
  so no password sits in a file or in git.

**Done when:** you can make each alarm fire on purpose, and the dashboard shows per-site violations.

</details>

<details>
<summary><b>Step 10: load test + backfill exercise (half a day)</b></summary>

- Run the generator at `--cameras 1000`. Watch IteratorAge and alert latency. Write the numbers in `notes.md`.
- EMR Serverless: re-process all of `raw/` into a copy of `curated_events`; compare counts with Glue's result.

</details>

<details>
<summary><b>Step 11: one real AWS deploy (half a day, a few dollars)</b></summary>

- **First:** an AWS Budget with an email alarm at $10.
- **Remote state:** an S3 bucket for Terraform state (versioned, encrypted) and a `backend "s3"` block with
  `use_lockfile = true`. Real projects never keep state on a laptop.
- Same Terraform, real provider (`terraform`, not `tflocal`). Use a short Object Lock retention (1 day) for this test, or
  you cannot delete the bucket for a year.
- Run the generator for 30 min, check alerts and reports, then `terraform destroy`.
- Write down every difference from LocalStack in `notes.md`. That list is interview material.

</details>
