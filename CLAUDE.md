# Safety Events Data Lake (learning project)

An AWS data-engineering project built on a local AWS emulator (LocalStack), to learn AWS the way it is done in industry.
Started 09/12/2026.

- Architecture (v3.1, reviewed 5 rounds, approved): `docs/architecture.md`, diagram `docs/architecture.png`
  (render with `cd docs && uv run --with diagrams --with pillow python architecture.py`)
- Learning guide for the user only: `guide/BUILD-GUIDE.md` (steps 0 to 11, each a collapsible `<details>` block:
  keep that format when adding or editing steps) and `guide/notes.md` (the user writes these)
- Prerequisites: `guide/prereqs.sh` checks tools + LocalStack and installs missing user-level tools (tflocal, AWS CLI,
  `.venv`). The user runs it; first thing to suggest when something in the environment seems broken.

## How to work with the user

- **The user types all the code.** By default give hints, not code. When the user asks for a detailed step,
  write `guide/stepN.md` with full code **tested against LocalStack first**, explained line by line, plus
  commands with expected output and break-it exercises (model: `guide/step1.md`). After every code or command block
  add `> **In one sentence:** …` in plain words (no jargon, not for folder trees or expected output).
  Start it with a "Where you are on the map" picture: add the step to `STEPS` in `guide/mark_steps.py` and run it
  (`uv run --with pillow python guide/mark_steps.py`, also after `architecture.png` changes) → `guide/images/stepN.png`.
  Link it from that step in BUILD-GUIDE.
  When stuck they ask for a **hint**: point at the concept, the doc to read or the bug location, not the answer.
  When a step is done they ask for a **review**: review like a senior AWS architect (what is right, what is risky,
  what an interviewer would ask), check the step's "done when" list, then let them fix it.
- Answer as a senior AWS architect: requirements first, trade-offs stated, no service added without a reason.
- Commits: no `Co-Authored-By: Claude` trailer (user preference).

## Keeping the docs updated

Two folders with different jobs. Claude maintains both; the user writes the code (and `guide/notes.md`).

- `docs/`: **project documentation** for anyone reading the project (architecture, diagram, decisions). It describes
  the project as it really is, so it grows as steps are built. `../emulator/docs` is a link to it.
- `guide/`: **the user's learning guide** only (build steps, hints, their notes). No project documentation here.

| When | Update |
|---|---|
| The design changes (a review, a step finding) | `docs/architecture.py` first, re-render `architecture.png`, check the image for overlaps, then `docs/architecture.md` (component tables, decisions, review history). Bump the version (v4 …) and keep the old PNG + script as `architecture-vN.png` / `architecture_vN.py` |
| A step turns out different from the plan (LocalStack limit, better approach) | that step in `guide/BUILD-GUIDE.md` |
| A step is reviewed and done | what was really built, in `docs/` (e.g. a setup / how-to-run section in `docs/architecture.md` or a new doc), and the **Status** section below |
| Never | `guide/notes.md`: the user writes it |

## Local environment

- LocalStack (AWS emulator) lives in `../emulator`, next to this repo (not in it): container `aws-emulator`,
  endpoint `http://localhost:4566`. Start: `(cd ../emulator && docker compose up -d)`.
- Auth token is in `../emulator/.env`. Never print it, copy it or commit it.
- Plan: Ultimate **trial** (Glue, Athena, EMR available until it ends). Persistence is off: state is lost on restart.
- AWS CLI against LocalStack: `awsl` (in `~/.local/bin`, dummy keys, LocalStack endpoint). `awslocal` works but is deprecated.
- Terraform 1.15 is installed; use `tflocal` (from `uv tool install terraform-local`) for LocalStack.
- Web UI: https://app.localstack.cloud → Resource Browser (connects to the local instance).
- Not in LocalStack: QuickSight (use Grafana locally). Partly emulated, verify early: Firehose into an Object Lock
  bucket, Iceberg MERGE / OPTIMIZE, Lake Formation.

## Key design facts (details in docs/architecture.md)

- 200 cameras (10 sites × 20), ~20 events/s, ~0.9 GB/day; weapon alert < 1 min; raw kept 1 year, unchangeable.
- Real-time: Kinesis → Lambda (filter type = weapon, 2 retries, split batch, max age 5 min, SQS on-failure) →
  DynamoDB dedupe (camera + 5 min, TTL) → SNS safety-alerts. Publish first, then record (a lost alert is worse than a duplicate).
- Batch: Firehose (gzip JSON unchanged, arrival-time folders) → S3 raw/ (Object Lock 365 d, Glacier IR at 90 d,
  delete at 366 d) → Glue ETL (last 2 days of arrivals, MERGE on event_id, quarantine/) → Iceberg curated/ →
  Athena → Iceberg reports/ (rewrite affected days) → dashboard.
- Buckets: raw (own bucket, Object Lock) / lake (curated, reports, quarantine: Iceberg) / athena results / artifacts.
  One IAM role per component (table in architecture.md); everything encrypted with KMS `alias/safety-lake`.
- Catalog tables defined in Terraform (no crawlers). Step Functions daily 01:00; failures to SNS ops-alerts, never safety-alerts.

## Status

- Architecture v3.1 approved (09/12/2026). Order of steps: data first (0 1 2 3 5 6 7 4 8 9 10 11).
- Step 0 done, step 1 done (sandbox bucket), step 2 done 11/12 (KMS `alias/safety-lake`, stream `safety-lake-events`;
  built resources listed in `docs/architecture.md` §9). The step 2 notes were written by Claude at the user's request;
  the break-it exercises A/B/C were not run by the user.
- Step 3 code done 12/12 (`generator/`, 7 tests pass, 1,200 events read back). Committed (`1671123`).
- Step 5 done and reviewed 12/12 (buckets, Firehose, CloudTrail; 2,400 events sent and found in S3). Open from the review:
  no lifecycle on the artifacts bucket (CloudTrail logs grow forever).
- Next: step 6 (catalog + first SQL). Step 4 comes after step 7.
