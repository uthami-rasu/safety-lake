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



def test_record_ends_with_newline():
    assert to_record(make_event(1, NOW))["Data"].endswith(b"\n")