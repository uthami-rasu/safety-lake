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


def camera_id(n):
    return f"CAM-{n:03d}"


def site_for(n):
    return f"site-{(n - 1) // CAMERAS_PER_SITE + 1:02d}"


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
def to_record(event):
    return {
        "Data": (json.dumps(event) + "\n").encode("utf-8"),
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