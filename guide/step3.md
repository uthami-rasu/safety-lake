# Step 3: event generator (detailed, with code)

**Goal:** a Python program that acts like 200 cameras and sends their events into `safety-lake-events`.
**Time:** about 2 hours. **Tested:** this exact code works against your LocalStack (11/12/2026):
200 cameras × 60 s → `sent=1200 failed=0`, 1,200 records read back, 7 tests pass.

## Where you are on the map

You build the **200 cameras**: a Python program that sends events into the Kinesis stream from step 2.

![Architecture diagram with red boxes round the 200 cameras](images/step3.png)

In the Razz hotel story, this program is **all the waiters**: each camera is a waiter writing an order slip (event)
every 10 seconds and pinning it on the rail (stream) chosen by its table number (partition key = `camera_id`).

```
generator/
├── localstack.env      NEW: 4 environment variables (dummy keys, LocalStack endpoint)
├── generate.py         NEW: the fake camera fleet
└── test_generate.py    NEW: pytest tests (no LocalStack needed)
```

No Terraform this step: the stream from Step 2 is all you need.

---

## 3.0 Before you start

```bash
bash guide/prereqs.sh                     # every line OK (starts LocalStack, checks .venv)
cd infra && tflocal plan && cd ..         # "No changes." If it wants to add 3: run tflocal apply first
source .venv/bin/activate                 # boto3 + pytest live here
python -c "import boto3; print(boto3.__version__)"   # 1.x
```

> **In one sentence:** Start LocalStack, check that the stream exists, and switch on the project's Python.

If `tflocal plan` says `connection refused` on `localhost:4566`: LocalStack is down. Start it first.

---

## 3.1 `generator/localstack.env`: new file

```bash
# Point boto3 at LocalStack. Load with: source generator/localstack.env
export AWS_ENDPOINT_URL=http://localhost:4566
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export AWS_DEFAULT_REGION=us-east-1
```

> **In one sentence:** Tell Python to talk to LocalStack on your laptop, not to real AWS.

Why:
- **No endpoint in the code.** boto3 (1.28+) reads `AWS_ENDPOINT_URL` by itself. On real AWS you simply don't set it,
  and the same `generate.py` runs unchanged. This is the habit interviewers look for: *config in the environment,
  not in the code.*
- `test` / `test` are dummy keys: LocalStack accepts anything. Safe to commit; real keys never go in a file in the repo.
- **Warning:** if you forget to `source` this file, boto3 talks to **real AWS**. With the dummy keys AWS answers
  `UnrecognizedClientException: The security token included in the request is invalid` (nothing is sent).
  That error almost always means "you forgot the endpoint".

---

## 3.2 `generator/generate.py`: new file

Type it in the 5 parts below, in this order, into one file.

### Part 1: imports and constants

```python
"""Fake camera fleet: sends safety events into the Kinesis stream."""
import argparse
import json
import random
import time
import uuid
from datetime import datetime, timedelta, timezone

import boto3

CAMERAS_PER_SITE = 20
NORMAL_TYPES = ["ppe_violation", "person_count"]
MAX_BATCH = 500  # put_records limit per call
```

> **In one sentence:** Load the tools we need, and give names to the fixed numbers (20 cameras per site, 500 events per call).

- The first line is the **docstring**; `argparse` shows it in `--help`.
- Standard library first, then third-party (`boto3`), separated by a blank line (PEP 8).
- Constants in CAPITALS: numbers with a meaning get a name, never appear as a bare `20` or `500` in the code.
- `MAX_BATCH = 500`: AWS rejects a `put_records` call with more than 500 records (or more than 5 MB).

### Part 2: numbering cameras and sites

```python
def camera_id(n):
    return f"CAM-{n:03d}"


def site_for(n):
    return f"site-{(n - 1) // CAMERAS_PER_SITE + 1:02d}"
```

> **In one sentence:** Turn a camera number into its name (`CAM-021`) and its site (`site-02`).

- `{n:03d}`: pad with zeros to 3 digits → `CAM-001`, `CAM-042`, `CAM-200`. Zero-padding makes text sort correctly
  (`CAM-010` after `CAM-009`; without padding `CAM-10` would sort before `CAM-9`).
- `(n - 1) // 20 + 1`: cameras 1–20 → 1, 21–40 → 2, …, 181–200 → 10. The `- 1` is the classic off-by-one fix:
  without it camera 20 would be `20 // 20 = 1` → site-02. The tests check exactly this edge.

### Part 3: one event

```python
def make_event(n, now, weapon_rate=0.001, late_percent=0.0, rng=random):
    if rng.random() < weapon_rate:
        event_type = "weapon"
    else:
        event_type = rng.choice(NORMAL_TYPES)

    ts = now
    if rng.random() * 100 < late_percent:
        ts = now - timedelta(hours=rng.uniform(1, 72))

    return {
        "event_id": str(uuid.uuid4()),
        "camera_id": camera_id(n),
        "site": site_for(n),
        "type": event_type,
        "confidence": round(rng.uniform(0.5, 0.99), 2),
        "ts": ts.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }
```

> **In one sentence:** Invent one camera event: pick a type, sometimes make it late, and give it a unique ID.

- `now` is **passed in**, not read inside. All events of one tick share one time, and tests can pass a fixed time.
- `rng=random`: by default the normal `random` module; a test can pass `random.Random(42)` to get the same "random"
  numbers every run (deterministic tests).
- `rng.random() < weapon_rate`: `random()` gives 0.0–1.0, so with 0.001 about 1 event in 1,000 is a weapon.
- **Late events:** with `--late-percent 5`, 5 % of events get a `ts` between 1 and 72 hours in the past, but they
  *arrive* now. Step 7 needs this: Firehose files events by **arrival** time, the ETL must put them in the right
  **event** day. Real cameras do this after a network outage.
- `event_id = uuid4`: a random, globally unique ID. Step 7 MERGEs on it, so a duplicate send never becomes a
  duplicate row.
- `ts`: ISO-8601 in UTC with a `Z` (`2026-12-11T08:52:52.271Z`). Always UTC in data: sites in different time zones
  and summer time would otherwise break every daily report.

### Part 4: turning events into Kinesis records, and sending them

```python
def to_record(event):
    return {
        "Data": json.dumps(event).encode("utf-8"),
        "PartitionKey": event["camera_id"],
    }


def send(client, stream, records, max_attempts=5):
    """Send records, resending only the failed ones. Returns how many never got in."""
    lost = 0
    for start in range(0, len(records), MAX_BATCH):
        pending = records[start:start + MAX_BATCH]
        for attempt in range(max_attempts):
            resp = client.put_records(StreamName=stream, Records=pending)
            if resp["FailedRecordCount"] == 0:
                pending = []
                break
            # results come back in the same order as the records we sent
            pending = [rec for rec, res in zip(pending, resp["Records"]) if "ErrorCode" in res]
            time.sleep(0.1 * 2 ** attempt)  # back off: 0.1 s, 0.2 s, 0.4 s ...
        lost += len(pending)
    return lost
```

> **In one sentence:** Turn events into bytes, send them in groups of up to 500, and send again only the ones that failed.

`to_record`:
- Kinesis stores **bytes**: dict → JSON text (`json.dumps`) → bytes (`.encode`). The Lambda in Step 4 does the reverse.
- `PartitionKey = camera_id`: Kinesis hashes it to choose the shard. Same camera → same shard → **its events stay in
  order**. Step 4's "one alert per camera per 5 minutes" depends on that.

`send` is the most important function of this step:
- `range(0, len(records), 500)`: slices the list into chunks of at most 500 (0–499, 500–999, …).
- **A `put_records` call can partly fail and still return HTTP 200.** No exception is raised. Some records come back with
  an `ErrorCode` (usually `ProvisionedThroughputExceededException`: the shard is full this second). If you only look
  for exceptions, you silently lose those events. This is a classic interview question.
- `resp["Records"]` has one result **per record, in the same order**, so `zip` pairs each record with its result,
  and we keep only the failed ones for the next attempt. We do **not** resend the successful ones (that would create
  duplicates).
- **Exponential backoff:** wait 0.1, 0.2, 0.4, 0.8 s between attempts. Retrying instantly into a full shard just
  fails again.
- It returns how many records were still failing after 5 attempts, so `main` can report it. (A real producer would
  also log them or write them to a file to resend later.)

### Part 5: the clock and the command line

```python
def cameras_due(tick, cameras, interval):
    return [n for n in range(1, cameras + 1) if n % interval == tick % interval]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stream", default="safety-lake-events")
    p.add_argument("--cameras", type=int, default=200)
    p.add_argument("--interval", type=int, default=10, help="seconds between events of one camera")
    p.add_argument("--weapon-rate", type=float, default=0.001)
    p.add_argument("--late-percent", type=float, default=0.0)
    p.add_argument("--duration", type=int, default=300, help="seconds to run")
    p.add_argument("--dry-run", action="store_true", help="print events, send nothing")
    args = p.parse_args()

    client = None if args.dry_run else boto3.client("kinesis")
    sent = failed = weapons = 0
    start = time.monotonic()

    for tick in range(args.duration):
        now = datetime.now(timezone.utc)
        events = [make_event(n, now, args.weapon_rate, args.late_percent)
                  for n in cameras_due(tick, args.cameras, args.interval)]
        weapons += sum(e["type"] == "weapon" for e in events)
        if args.dry_run:
            for e in events:
                print(json.dumps(e))
        elif events:
            lost = send(client, args.stream, [to_record(e) for e in events])
            failed += lost
            sent += len(events) - lost
        time.sleep(max(0, start + tick + 1 - time.monotonic()))

    print(f"sent={sent} failed={failed} weapons={weapons}")


if __name__ == "__main__":
    main()
```

> **In one sentence:** Every second, let about 20 cameras send one event each, and print the totals at the end.

- **`cameras_due`: spread the load.** One tick = 1 second. At tick 0, cameras 10, 20, 30, … send; at tick 1, cameras
  1, 11, 21, …; and so on. Each camera sends once every 10 s, and every second ~20 cameras send. If all 200 sent at
  the same moment, you would get a burst of 200 and then 9 quiet seconds: real cameras are not synchronised.
- **The count:** 200 cameras ÷ 10 s = 20 events/s, × 60 s = **1,200 events**. Your architecture's "~20 events/s".
- `--weapon-rate` becomes `args.weapon_rate`: argparse turns `-` into `_`.
- `boto3.client("kinesis")`: no endpoint, no keys in the code (they come from `localstack.env`).
- `datetime.now(timezone.utc)`: always time-zone aware. A plain `datetime.now()` is local time with no zone, a common
  bug in data pipelines.
- **The sleep:** `time.monotonic()` is a clock that never jumps (unlike wall-clock time). Sleeping until
  `start + tick + 1` instead of `sleep(1)` stops drift: if sending took 0.2 s, we sleep only 0.8 s, so 60 ticks
  really take 60 s.
- `--dry-run` prints events and does not create a client: useful to check the output with no LocalStack at all.
- `if __name__ == "__main__":` runs `main()` only when you start the file, not when the tests `import` it.

---

## 3.3 `generator/test_generate.py`: new file

```python
from datetime import datetime, timezone
import json
import random

from generate import camera_id, cameras_due, make_event, send, site_for, to_record

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)


def test_event_has_all_fields():
    e = make_event(1, NOW)
    assert set(e) == {"event_id", "camera_id", "site", "type", "confidence", "ts"}
    assert e["type"] in {"ppe_violation", "person_count", "weapon"}
    assert 0 <= e["confidence"] <= 1
    assert e["ts"].endswith("Z")


def test_camera_and_site_numbering():
    assert camera_id(1) == "CAM-001"
    assert camera_id(200) == "CAM-200"
    assert site_for(1) == "site-01"
    assert site_for(20) == "site-01"
    assert site_for(21) == "site-02"
    assert site_for(200) == "site-10"


def test_weapon_rate_one_means_all_weapons():
    assert all(make_event(n, NOW, weapon_rate=1)["type"] == "weapon" for n in range(1, 50))


def test_late_events_are_older():
    e = make_event(1, NOW, late_percent=100, rng=random.Random(42))
    ts = datetime.fromisoformat(e["ts"].replace("Z", "+00:00"))
    assert ts < NOW


def test_each_camera_sends_once_per_interval():
    sent = [n for tick in range(10) for n in cameras_due(tick, 200, 10)]
    assert sorted(sent) == list(range(1, 201))


def test_record_uses_camera_as_partition_key():
    rec = to_record(make_event(7, NOW))
    assert rec["PartitionKey"] == "CAM-007"
    assert json.loads(rec["Data"])["camera_id"] == "CAM-007"


class FlakyKinesis:
    """First call: record 0 fails. Second call: everything works."""
    def __init__(self):
        self.calls = []

    def put_records(self, StreamName, Records):
        self.calls.append(Records)
        if len(self.calls) == 1:
            results = [{"ErrorCode": "ProvisionedThroughputExceededException"}] + \
                      [{"SequenceNumber": "1"}] * (len(Records) - 1)
            return {"FailedRecordCount": 1, "Records": results}
        return {"FailedRecordCount": 0, "Records": [{"SequenceNumber": "2"}] * len(Records)}


def test_only_failed_records_are_resent():
    fake = FlakyKinesis()
    records = [to_record(make_event(n, NOW)) for n in (1, 2, 3)]
    assert send(fake, "s", records) == 0
    assert len(fake.calls) == 2
    assert fake.calls[1] == [records[0]]
```

> **In one sentence:** Check the event shape, the camera numbering and the resending, without needing AWS.

- **No LocalStack needed:** every test runs on pure functions. Tests that need a server are slow and break when the
  server is down; keep those few.
- **Edge cases, not random cases:** camera 20 and 21 are the boundary of the `(n - 1) // 20` formula. Off-by-one
  bugs live at boundaries.
- `weapon_rate=1` and `late_percent=100` turn "random" into "always", so the test is not flaky.
- `test_each_camera_sends_once_per_interval`: over 10 ticks, every camera 1–200 sends exactly once.
- **`FlakyKinesis` is a fake:** an object with the same `put_records` method as the boto3 client. `send` cannot tell the
  difference (duck typing). LocalStack never throttles your 20 records/s, so a fake is the only practical way to test the
  partial-failure path. The last assert checks that **only record 0** was resent.

---

## 3.4 Run it (from the project root)

| # | Command | You should see |
|---|---|---|
| 1 | `pytest -q generator` | `7 passed` |
| 2 | `python generator/generate.py --dry-run --duration 1 --cameras 20` | 2 JSON lines (CAM-010, CAM-020) and `sent=0 failed=0 weapons=0` |
| 3 | `source generator/localstack.env` | nothing |
| 4 | `python generator/generate.py --duration 60 --weapon-rate 0.01 --late-percent 5` | after 60 s: `sent=1200 failed=0 weapons=` about 12 |

Step 4 takes exactly one minute: the program waits between ticks on purpose. With `--weapon-rate 0.01` you get ~12
weapons out of 1,200 (the default 0.001 would give ~1).

---

## 3.5 Read the events back

One record, decoded:

```bash
IT=$(awsl kinesis get-shard-iterator --stream-name safety-lake-events \
  --shard-id shardId-000000000000 --shard-iterator-type TRIM_HORIZON \
  --query ShardIterator --output text)
awsl kinesis get-records --shard-iterator "$IT" --limit 1 \
  --query 'Records[0].Data' --output text | base64 -d; echo
```

> **In one sentence:** Read the oldest event in the stream and show it as normal text.

You see one event, e.g.
`{"event_id": "dbc7…", "camera_id": "CAM-010", "site": "site-01", "type": "person_count", "confidence": 0.81, "ts": "2026-12-11T08:52:52.271Z"}`

Count them all:

```bash
IT=$(awsl kinesis get-shard-iterator --stream-name safety-lake-events \
  --shard-id shardId-000000000000 --shard-iterator-type TRIM_HORIZON \
  --query ShardIterator --output text)
TOTAL=0
while :; do
  OUT=$(awsl kinesis get-records --shard-iterator "$IT" --limit 10000 --output json)
  N=$(echo "$OUT" | jq '.Records | length'); TOTAL=$((TOTAL + N))
  BEHIND=$(echo "$OUT" | jq '.MillisBehindLatest')
  IT=$(echo "$OUT" | jq -r '.NextShardIterator')
  [ "$N" -eq 0 ] && [ "$BEHIND" -eq 0 ] && break
done
echo "total=$TOTAL"
```

> **In one sentence:** Keep reading, page after page, until nothing is left, and count the events.

`total=1200` if this was your only run since LocalStack started (more if you ran it twice, or sent the Step 2 test
record: Kinesis keeps everything for 7 days and **reading does not delete**).

Only the weapons (jq can decode base64 itself):

```bash
awsl kinesis get-records --shard-iterator "$IT0" --limit 10000 --output json \
  | jq -r '.Records[].Data | @base64d | fromjson | select(.type == "weapon") | "\(.camera_id) \(.ts)"'
```

> **In one sentence:** Show only the weapon events, with their camera and time.

(Set `IT0` with the same `get-shard-iterator` command first: the loop above moved `IT` forward to the end of the
stream. An iterator can be reused, but it expires after 5 minutes.)

What you learn here:
- **`NextShardIterator`**: every `get-records` returns the bookmark for the next call. That is how a consumer walks
  through a shard. The Lambda in Step 4 does this for you (the event source mapping).
- **`MillisBehindLatest`**: how far behind the newest record you are. `0` = caught up. In production this is the
  number you alarm on ("the consumer is falling behind").
- **An empty answer does not mean the end.** Kinesis can return 0 records while you are still behind, which is why the
  loop also checks `MillisBehindLatest`.

---

## 3.6 Break it on purpose

Do these in a `python` shell after `source generator/localstack.env`:
`import boto3; c = boto3.client("kinesis")`.

**A. Forget the encoding.** `c.put_records(StreamName="safety-lake-events", Records=[{"Data": {"a": 1}, "PartitionKey": "k"}])`.
Who rejects it: boto3 or Kinesis?

<details><summary>Answer</summary>

`ParamValidationError: Invalid type for parameter Records[0].Data, value: {'a': 1}, type: <class 'dict'>, valid types: <class 'bytes'>, …`
**boto3** rejects it on your machine, before anything is sent. boto3 knows every AWS API's shape, like the Terraform
provider checked `retention_period` in Step 2. That is why `to_record` does `json.dumps(...).encode()`.
</details>

**B. Wrong stream name.** Same call with `StreamName="nope"` and `"Data": b"x"`.

<details><summary>Answer</summary>

`ResourceNotFoundException: Stream nope under account 000000000000 not found.` This time **Kinesis** answers (the
request was valid, the stream does not exist). Streams are never auto-created, unlike some Kafka setups.
</details>

**C. Too big a batch.** `c.put_records(StreamName="safety-lake-events", Records=[{"Data": b"x", "PartitionKey": "k"}] * 501)`.

<details><summary>Answer</summary>

`ValidationException: 1 validation error detected: … Member must have length less than or equal to 500`.
The **whole call** is rejected, nothing is written. That is why `send` slices into chunks of `MAX_BATCH = 500`.
None of A, B, C wrote anything, so your stream still holds only real generator events.
</details>

**D. Think (no code):** you change the partition key to a fixed `"all"` for every event. What happens with 1 shard?
And with 4 shards?

<details><summary>Answer</summary>

With 1 shard: nothing visible, everything goes to the one shard anyway. With 4 shards: **every** record still hashes
to the same single shard. 3 shards sit idle, the busy one hits its 1,000 records/s limit 4× sooner, and `put_records`
starts returning `ProvisionedThroughputExceededException`. This is a **hot shard**. A good key has many values
(200 cameras) so the load spreads, while still keeping each camera's events in order.
</details>

---

## 3.7 Commit

```bash
git status          # generator/ is new; no __pycache__ (it is in .gitignore)
git add generator/
git commit -m "step 3: camera event generator with batching, retries and tests"
```

> **In one sentence:** Check what is new, then save the generator in git.

---

## 3.8 Write in `guide/notes.md`

1. Why is `camera_id` the partition key? What would a bad key be?
2. `put_records` returned HTTP 200 but some events are missing. How can that happen, and how does `send` handle it?
3. Why 1,200 events in 60 s? Show the calculation.
4. Why do late events exist, and which step needs them?
5. Why is there no endpoint URL in `generate.py`?
6. Your answers to A, B, C, D.

**Done when:**
- `pytest -q generator` → `7 passed`.
- `--duration 60` prints `sent=1200 failed=0`, and the count loop gives 1,200 (plus any earlier records).
- You decoded one event with `base64 -d` and listed the weapons with jq.
- `notes.md` has your answers, and the commit exists.

Then say **"review step 3"**. Next (data first): Step 5, Firehose takes these same events and writes them to S3.

---

## If something goes wrong

| Error | Fix |
|---|---|
| `UnrecognizedClientException: The security token … is invalid` | You are talking to **real AWS**: `source generator/localstack.env` |
| `NoRegionError: You must specify a region` | same: the env file was not loaded in this terminal |
| `Could not connect to the endpoint URL: http://localhost:4566/` | LocalStack is down: `bash guide/prereqs.sh` |
| `ResourceNotFoundException: Stream safety-lake-events … not found` | LocalStack restarted (persistence off): `cd infra && tflocal apply` |
| `ModuleNotFoundError: No module named 'boto3'` | `source .venv/bin/activate` |
| `ModuleNotFoundError: No module named 'generate'` in pytest | run `pytest generator` from the project root, test file next to `generate.py` |
| `jq: command not found` | `sudo apt install jq` |
| count is 0 | your iterator points to the end of the stream (after the loop, or `LATEST`): get a new `TRIM_HORIZON` iterator |
