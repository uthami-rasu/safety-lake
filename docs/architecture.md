# Safety Events Data Lake: architecture

Version 3.1, 09/12/2026, after five review rounds. Diagram: [architecture.png](architecture.png) (source: `architecture.py`).
Earlier versions: [v1](architecture-v1.png) (first draft), [v2](architecture-v2.png) (after review 1), [v3](architecture-v3.png).

![architecture](architecture.png)

## 1. Problem

A company runs CCTV-based safety detection on **200 cameras across 10 sites**. Each camera sends a JSON event
(PPE violation, weapon seen, person count) about every 10 seconds, with a unique `event_id`.

| Who | Needs |
|---|---|
| Safety team | A **weapon alert within 1 minute**, once per incident (not a message every 10 s) |
| Managers | **Daily reports**: violations per site and hour, worst cameras, 90-day trends; correct even when events arrive late |
| Auditors | The **original** events **kept 1 year** and **impossible to change or delete** in that year |
| Engineers | To know quickly when something breaks, without paging the safety team |

## 2. Sizing

One event per camera every 10 s, about 500 bytes each.

| | 100 cameras | **200 cameras (design)** | 1,000 cameras (load test) |
|---|---|---|---|
| Events/s | 10 | **20** | 100 |
| Events/day | 0.86 M | **1.7 M** | 8.6 M |
| JSON per day (before gzip) | 0.4 GB | **0.9 GB** | 4.3 GB |
| Kinesis shards | 1 | **1** | 1 (limit is 1,000 records/s) |

**Conclusion:** this is small data. The design is driven by **latency, compliance and reliability**, not volume.
It scales to 1,000+ cameras by adding Kinesis shards and Glue workers, with no change to the architecture.

## 3. Architecture

Two paths read the same stream; that, not the volume, is why Kinesis is there.

### Real-time path: alert in under 1 minute

| Component | Role and settings |
|---|---|
| Kinesis Data Streams | Every event; **7-day retention** so failed records can be replayed |
| Lambda | Event-source **filter `type = weapon`** (not invoked for other events). **Max 2 retries, split batch on error, max record age 5 min**: one bad record can never block the shard |
| DynamoDB | Dedupe: one alert per camera per 5 minutes. Items expire by **TTL (10 min)** |
| SNS `safety-alerts` | SMS / email to the safety team |
| SQS on-failure destination | Receives **pointers** (shard, sequence numbers) to records Lambda gave up on; replay them from Kinesis |

**Order of operations (important):** check DynamoDB, **publish to SNS, then record the alert** in DynamoDB.
If the record were written first and the publish failed, the retry would see "already sent" and the alert would be lost.
A rare duplicate SMS is acceptable; a lost weapon alert is not.

### Batch path: daily data lake

| Component | Role and settings |
|---|---|
| Firehose | Delivers the stream to S3 as **gzip JSON, unchanged**, in folders by **arrival** date / hour |
| S3 `raw/` | The **original** events. **Object Lock (compliance mode, 365 days) + versioning**: nobody, not even an admin, can change or delete them |
| S3 lifecycle | `raw/` to **Glacier Instant Retrieval** after 90 days (still readable by Glue, Athena, EMR); **delete at 366 days**, including old versions (after the lock ends) |
| Glue ETL (PySpark) | Reads the **last 2 days of arrivals**, validates, removes duplicates and **MERGEs on `event_id`** into `curated/`. A late event is picked up whenever it arrives, whatever its event date |
| S3 `quarantine/` | Rows that fail data-quality checks, kept for inspection instead of silently dropped |
| S3 `curated/` (Apache Iceberg) | The clean table; site is a column, not a folder (no small-files problem) |
| Athena | SQL; a workgroup with a per-query scan limit |
| S3 `reports/` (Iceberg) | Daily aggregates. Each run **rewrites every day that received new events** (MERGE / overwrite), so re-runs never double-count and late events correct old days |
| Dashboard | Queries `reports/` through Athena. QuickSight in production, Grafana locally (LocalStack has no QuickSight) |
| EMR Serverless | **Learning exercise only:** re-process a full year from `raw/`. Not needed at 200 cameras |

### Metadata and access (no data flows here)

| Component | Role |
|---|---|
| Glue Data Catalog | Table schemas (`raw`, `curated`, `reports`), **defined in Terraform**, no crawlers. Used by Glue, Athena and EMR |
| Lake Formation | Governs **all** catalog access: Glue and EMR job roles as well as Athena users and the dashboard |

### Storage layout (buckets)

Object Lock works on a **whole bucket**, and Iceberg must be able to delete old files (`OPTIMIZE`, `VACUUM`).
So the locked raw data and the Iceberg tables can never share a bucket.

| Bucket | Holds | Protection |
|---|---|---|
| `safety-lake-raw-<env>` | `raw/` original gzip JSON from Firehose | **Object Lock** compliance 365 d, versioning, lifecycle (Glacier IR 90 d, delete 366 d), KMS |
| `safety-lake-lake-<env>` | `curated/`, `reports/` (Iceberg), `quarantine/` | versioning off (Iceberg keeps its own snapshots), KMS |
| `safety-lake-athena-<env>` | Athena query results | lifecycle: delete after 7 days, KMS |
| `safety-lake-artifacts-<env>` | Glue scripts, Lambda packages | versioning, KMS |

In real AWS bucket names are global: add the account ID (`safety-lake-raw-aws-<account-id>`).

### IAM roles (one per component, least privilege)

| Role | May do | Nothing else |
|---|---|---|
| `alert-lambda` | read the Kinesis stream; Get/Put on the `alert-dedupe` table; publish to `safety-alerts`; send to `alert-on-failure`; write its logs; use the KMS key | no S3, no other topics |
| `firehose-delivery` | read the Kinesis stream; write to the raw bucket; use the KMS key | no read or delete on S3 |
| `glue-etl` | read the raw bucket; read/write the lake bucket; read scripts; update the catalog tables (granted through Lake Formation) | no delete on raw (Object Lock blocks it anyway) |
| `step-functions` | start / watch the Glue job; run Athena queries in the workgroup; publish to `ops-alerts` | no data access of its own |
| `scheduler` | start the one state machine | nothing else |
| `athena-reader` (dashboard) | query `reports` through Lake Formation; read Athena results | no raw, no curated |
| `emr-backfill` (exercise) | read raw, write a copy table in the lake bucket | |

### Orchestration

EventBridge Scheduler starts a Step Functions workflow every day at 01:00 (time zone set explicitly):

1. Glue ETL over the last 2 days of arrivals (with retries)
2. `OPTIMIZE` the Iceberg tables and expire old snapshots (`VACUUM`)
3. report SQL: rewrite the affected days in `reports/`

Any failure goes to the **`ops-alerts`** SNS topic and the on-call engineer, **never** to the safety team.

### Cross-cutting

| Concern | How |
|---|---|
| Monitoring | CloudWatch alarms to `ops-alerts`: Lambda `IteratorAge` > 30 s (alerts late), messages in the on-failure queue, Firehose delivery errors, Glue job failure, rows in `quarantine/`, **data freshness** (no new data in `curated/` for 2 h after the run) |
| Access | One IAM role per component, least privilege; Lake Formation grants on tables |
| Encryption | KMS keys for S3, Kinesis, SNS, SQS |
| Audit | CloudTrail, including S3 data events on `raw/` |
| Secrets | Secrets Manager holds the **dashboard credentials** (Grafana admin password, Athena data-source access); no keys in code or in Terraform variables |
| Infrastructure | Terraform for everything; **the same code** deploys to LocalStack and to AWS |

## 4. Decisions

| # | Decision | Alternatives | Reason |
|---|---|---|---|
| D1 | Kinesis Data Streams in front | Firehose only; SQS | Two consumers (alert + lake) and 7-day replay |
| D2 | `raw/` keeps the original gzip JSON | Firehose converts to Parquet | Auditors need the original; a conversion that drops a field cannot be undone. Glue does the conversion |
| D3 | Glue for ETL; EMR only as an exercise | EMR as the main engine | ~1 GB/day does not need a cluster |
| D4 | Iceberg for `curated/` and `reports/` | Plain Parquet folders | MERGE makes re-runs safe; compaction; schema changes |
| D5 | Folders by arrival time; process last 2 days of arrivals; MERGE on `event_id` | Process "yesterday" by event time | Late events are never missed; re-runs are safe |
| D6 | Tables defined in Terraform | Glue crawlers | Crawlers guess and can change schemas silently |
| D7 | Object Lock (compliance) on `raw/` | Bucket policy | An admin can change a policy, not a compliance lock |
| D8 | Glacier **Instant Retrieval**, delete at 366 d | Flexible Retrieval / Deep Archive | The backfill must read old data directly; expiry after the 365-day lock |
| D9 | Lambda: 2 retries, split batch, max age 5 min | Defaults (retry until expiry) | Defaults let one bad record stop all alerts |
| D10 | Publish SNS, then record the alert | Record first | At-least-once alerts: a duplicate is acceptable, a lost alert is not |
| D11 | Separate `safety-alerts` and `ops-alerts` | One topic | Engineering failures must not page safety staff |
| D12 | 200 cameras as design point | 1,000 | Realistic for one company; 1,000 used as a load test |
| D13 | Raw data in its own Object Lock bucket; Iceberg tables in a separate lake bucket | One bucket with prefixes | Object Lock is bucket-wide and would stop Iceberg deleting old files |

## 5. Review history

| Round | Found | Fixed in |
|---|---|---|
| 1 (v1) | Glacier unreadable for backfill; no immutability; catalog drawn in the data path; date/site small files; failures paged the safety team; no Lambda DLQ / filter / dedupe; Firehose errors lost; no KMS / CloudTrail | v2 |
| 2 (v2) | One bad record could block all alerts, and the DLQ holds pointers only; `raw/` was not raw (converted to Parquet); late events lost; no DynamoDB TTL; `UNLOAD` not a table; Lake Formation scope; old versions never deleted | v3 |
| 3 (v3 draft) | Late-data window must be by arrival, MERGE on `event_id`; report re-runs double-counted; retention vs expiry boundary; `event_id` must exist | v3 |
| 4 (v3) | Alert could be lost if recorded before publishing (D10) | v3 |
| 5 (v3) | Raw and Iceberg data drawn in one bucket: Object Lock would block Iceberg compaction (D13). IAM roles and the Secrets Manager use were not specified | v3.1 (this document) |

## 6. Known limits (accepted for this project)

| Limit | Why it is accepted |
|---|---|
| Single AWS region, no disaster recovery | Learning / portfolio scope; production would add cross-region replication of `raw/` |
| Cameras simulated, IAM credentials on the generator | Production would use AWS IoT Core with an X.509 certificate per camera |
| An admin could schedule deletion of the KMS key, which would make the locked raw files unreadable | 7-day waiting period to cancel; alarm planned in step 9. Production: deny key deletion with an SCP |
| CloudTrail logs are in the same account and not locked | Learning scope; production would send them to a locked bucket in a separate log account |
| No dashboard authentication design | QuickSight users / SSO are outside this scope |

## 7. To verify early (LocalStack and AWS)

| Item | Why |
|---|---|
| Firehose delivering into an **Object Lock** bucket | Object Lock requires checksums on upload; LocalStack: works (tested 12/12/2026). **Still open:** one small AWS test (GOVERNANCE mode); the AWS docs do not confirm it |
| Iceberg `MERGE`, `OPTIMIZE`, `VACUUM` in Athena / Glue on LocalStack | Partly emulated |
| Lake Formation permissions on LocalStack | Partly emulated |
| Lambda event-source filter and failure settings on LocalStack | Behaviour must match AWS |
| QuickSight | Not in LocalStack: use Grafana locally |

## 8. Rough monthly cost on AWS (200 cameras)

Order of magnitude only; check with the AWS Pricing Calculator before quoting.

| Item | Approx. |
|---|---|
| Kinesis (1 shard, 7-day retention) | ~$15–25 |
| Firehose (~27 GB/month) | ~$1 |
| Glue ETL (1 short job per day) | ~$5 |
| S3 + Glacier IR (gzip JSON + Iceberg, < 100 GB/year) | < $3 |
| Athena, Lambda, SNS, SQS, DynamoDB, Step Functions | < $5 |
| **Total before dashboard** | **~$30–40 / month** |
| QuickSight | per user, extra |

## 9. Build order

### Built so far (Terraform in `infra/`, run with `tflocal apply` against LocalStack)

| Resource | Name | Settings |
|---|---|---|
| KMS key + alias | `alias/safety-lake` | key rotation on, deletion window 7 days; shared by every data store |
| Kinesis stream | `safety-lake-events` | provisioned, 1 shard (~1% used at 20 events/s), retention 168 h, KMS-encrypted |
| S3 raw bucket | `safety-lake-raw-local` | Object Lock COMPLIANCE 365 d, versioning, Glacier IR at 90 d, expiry at 366 d (old versions 1 day later) |
| S3 other buckets | `safety-lake-lake-local`, `-athena-local`, `-artifacts-local` | empty until later steps, except the CloudTrail logs in artifacts; Athena results deleted after 7 d |
| All four buckets | | KMS-encrypted with the project key, all public access blocked |
| Firehose + IAM role | `safety-lake-raw`, `safety-lake-firehose-delivery` | stream to `raw/YYYY/MM/DD/HH/` (UTC arrival time), failures to `errors/`; buffer 60 s locally, use 900 s on AWS |
| CloudTrail | `safety-lake-audit` | management events + S3 data events on the raw bucket; KMS-encrypted, log file validation |

LocalStack persistence is off, so after a restart run `cd infra && tflocal apply` to rebuild.

**Event generator** (`generator/generate.py`): simulates 200 cameras (~20 events/s, partition key `camera_id`), batches
with `put_records` and resends only failed records. Options include `--weapon-rate`, `--late-percent`, `--dry-run`.

```bash
source .venv/bin/activate && source generator/localstack.env
pytest -q generator
python generator/generate.py --duration 60    # sent=1200 failed=0
```

1. Requirements and this document (done)
2. Terraform skeleton against LocalStack
3. Event generator (`--cameras 200`, unique `event_id`) and Kinesis
4. Real-time path: Lambda filter and failure settings, DynamoDB dedupe (publish then record), SNS, on-failure queue
5. Batch path: Firehose, `raw/` with Object Lock, lifecycle (verify Object Lock first)
6. Glue ETL into Iceberg `curated/` with `quarantine/`; Athena queries
7. Step Functions + Scheduler, `reports/`, `ops-alerts`
8. Alarms, dashboard (Grafana)
9. Load test at 1,000 cameras; EMR Serverless backfill exercise
10. One deploy to real AWS with the same Terraform
