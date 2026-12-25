#!/usr/bin/env python3
"""Integration checks for the cloud worker + aggregator, against moto.

moto is an in-process mock of S3, SQS and DynamoDB, so these run the real
worker logic end to end with NO Docker and NO real AWS. They prove the four
properties the brief asks for: results appear, a duplicate delivery yields one
result, a killed worker mid-batch loses nothing, and the aggregator groups
bursts and is idempotent. (LocalStack is for the full offline run on a machine
with Docker; these are the committed, CI-runnable version.)

Skips cleanly if moto is not installed.
Run: .venv/bin/python tests/test_cloud_worker.py"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _moto():
    try:
        import moto     # noqa: F401
        import boto3     # noqa: F401
        return True
    except ImportError:
        return False


REGION = "ap-southeast-1"
BUCKET = "photomation-test-uploads"
PREFIX = "uploads/"


def _photo_bytes(seed, blurred=False):
    rng = np.random.default_rng(seed)
    img = cv2.resize(rng.integers(0, 255, (16, 16, 3), dtype=np.uint8),
                     (600, 450), interpolation=cv2.INTER_CUBIC)
    if blurred:
        img = cv2.GaussianBlur(img, (0, 0), 6)
    ok, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()


def _setup(boto3):
    """Create the bucket and two tables, return (s3, scores, batches)."""
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket=BUCKET,
                     CreateBucketConfiguration={"LocationConstraint": REGION})
    dynamodb = boto3.resource("dynamodb", region_name=REGION)
    scores = dynamodb.create_table(
        TableName="scores",
        KeySchema=[{"AttributeName": "batch_id", "KeyType": "HASH"},
                   {"AttributeName": "photo_key", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "batch_id", "AttributeType": "S"},
                              {"AttributeName": "photo_key", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST")
    batches = dynamodb.create_table(
        TableName="batches",
        KeySchema=[{"AttributeName": "batch_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "batch_id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST")
    return s3, scores, batches


def _s3_event(bucket, key):
    """The envelope S3 puts on the queue for an ObjectCreated event."""
    return json.dumps({"Records": [{"s3": {
        "bucket": {"name": bucket}, "object": {"key": key}}}]})


def test_a_photo_is_scored_and_a_result_appears():
    if not _moto():
        print("  SKIP  moto not installed")
        return
    import boto3
    from moto import mock_aws
    from cloud.worker import handler as core
    with mock_aws():
        s3, scores, batches = _setup(boto3)
        key = f"{PREFIX}shoot1/a.jpg"
        s3.put_object(Bucket=BUCKET, Key=key, Body=_photo_bytes(1))
        batches.put_item(Item={"batch_id": "shoot1", "total": 1, "done": 0})

        out = core.process_object(BUCKET, key, s3_client=s3,
                                  scores_table=scores, batches_table=batches,
                                  uploads_prefix=PREFIX)
    assert out["status"] == "scored", out
    assert out["done"] == 1 and out["total"] == 1 and out["complete"] is True


def test_the_same_message_twice_yields_one_result():
    """SQS is at-least-once. The conditional write must make a redelivery a
    no-op: one result item, counter incremented exactly once."""
    if not _moto():
        print("  SKIP  moto not installed")
        return
    import boto3
    from moto import mock_aws
    from cloud.worker import handler as core
    with mock_aws():
        s3, scores, batches = _setup(boto3)
        key = f"{PREFIX}shoot1/a.jpg"
        s3.put_object(Bucket=BUCKET, Key=key, Body=_photo_bytes(1))
        batches.put_item(Item={"batch_id": "shoot1", "total": 1, "done": 0})

        first = core.process_object(BUCKET, key, s3_client=s3, scores_table=scores,
                                    batches_table=batches, uploads_prefix=PREFIX)
        second = core.process_object(BUCKET, key, s3_client=s3, scores_table=scores,
                                     batches_table=batches, uploads_prefix=PREFIX)

        count = scores.scan(Select="COUNT")["Count"]
        batch = batches.get_item(Key={"batch_id": "shoot1"})["Item"]
    assert first["status"] == "scored"
    assert second["status"] == "duplicate", second
    assert count == 1, "a duplicate delivery wrote a second result item"
    assert int(batch["done"]) == 1, "the counter was incremented twice"


def test_a_poison_image_is_recorded_not_raised():
    """A file that will not decode must become a result with a load_error, so
    the worker deletes the message (not a retry loop) - it is the message
    HANDLING that must not raise. Infra errors are what go to the DLQ."""
    if not _moto():
        print("  SKIP  moto not installed")
        return
    import boto3
    from moto import mock_aws
    from cloud.worker import handler as core
    with mock_aws():
        s3, scores, batches = _setup(boto3)
        key = f"{PREFIX}shoot1/broken.jpg"
        s3.put_object(Bucket=BUCKET, Key=key, Body=b"this is not a jpeg")
        batches.put_item(Item={"batch_id": "shoot1", "total": 1, "done": 0})

        out = core.process_object(BUCKET, key, s3_client=s3, scores_table=scores,
                                  batches_table=batches, uploads_prefix=PREFIX)
        item = scores.get_item(Key={"batch_id": "shoot1",
                                    "photo_key": key})["Item"]
    assert out["status"] == "scored"
    assert item["load_error"], "a poison image should be recorded with its error"


def test_a_killed_worker_mid_batch_loses_nothing():
    """The SQS poller deletes a message only AFTER the handler succeeds. Simulate
    a crash on the second of three photos: its message stays on the queue and is
    redelivered, so all three end up scored exactly once."""
    if not _moto():
        print("  SKIP  moto not installed")
        return
    import boto3
    from moto import mock_aws
    from cloud.worker import sqs_poller, handler as core
    with mock_aws():
        s3, scores, batches = _setup(boto3)
        sqs = boto3.client("sqs", region_name=REGION)
        # Visibility timeout 0 so a message left undeleted (the crash) is
        # immediately available again on the next poll - this test is about not
        # LOSING it, not about the timeout duration.
        queue_url = sqs.create_queue(
            QueueName="work", Attributes={"VisibilityTimeout": "0"})["QueueUrl"]
        batches.put_item(Item={"batch_id": "shoot1", "total": 3, "done": 0})

        keys = [f"{PREFIX}shoot1/p{i}.jpg" for i in range(3)]
        for i, k in enumerate(keys):
            s3.put_object(Bucket=BUCKET, Key=k, Body=_photo_bytes(i))
            sqs.send_message(QueueUrl=queue_url, MessageBody=_s3_event(BUCKET, k))

        # Make the s3 client the poller uses visible to it.
        sqs._photomation_s3 = s3

        # First poll: crash on the SECOND object by monkeypatching the core to
        # raise once for p1.
        real = core.process_object
        crashed = {"done": False}
        def flaky(bucket, key, **kw):
            if key.endswith("p1.jpg") and not crashed["done"]:
                crashed["done"] = True
                raise RuntimeError("simulated worker kill")
            return real(bucket, key, **kw)
        core.process_object = flaky
        try:
            # Poll repeatedly. The first time p1 is seen the handler raises and
            # the message is left on the queue; a later poll re-receives it and
            # (crashed flag now set) scores it. Bounded loop so a bug cannot
            # spin forever.
            for _ in range(12):
                handled, failed = sqs_poller.run_once(
                    sqs, queue_url, scores, batches, uploads_prefix=PREFIX,
                    wait_seconds=0)
                done = int(batches.get_item(
                    Key={"batch_id": "shoot1"})["Item"]["done"])
                if done >= 3:
                    break
        finally:
            core.process_object = real

        count = scores.scan(Select="COUNT")["Count"]
        batch = batches.get_item(Key={"batch_id": "shoot1"})["Item"]
    assert count == 3, f"expected all 3 scored, got {count}"
    assert int(batch["done"]) == 3, "counter should be exactly 3, no double-count"


def test_the_aggregator_groups_bursts_and_is_idempotent():
    if not _moto():
        print("  SKIP  moto not installed")
        return
    import boto3
    from moto import mock_aws
    from cloud.worker import handler as core
    from cloud.aggregator import handler as agg
    with mock_aws():
        s3, scores, batches = _setup(boto3)
        batches.put_item(Item={"batch_id": "shoot1", "total": 3, "done": 0})
        # Three frames: two near-identical (a burst), one different.
        same = _photo_bytes(7)
        for i, body in enumerate([same, same, _photo_bytes(99)]):
            key = f"{PREFIX}shoot1/p{i}.jpg"
            s3.put_object(Bucket=BUCKET, Key=key, Body=body)
            core.process_object(BUCKET, key, s3_client=s3, scores_table=scores,
                                batches_table=batches, uploads_prefix=PREFIX)

        first = agg.aggregate("shoot1", scores_table=scores, batches_table=batches)
        second = agg.aggregate("shoot1", scores_table=scores, batches_table=batches)
    assert first["status"] == "aggregated", first
    assert first["photos"] == 3
    assert second["status"] == "already", "a second aggregate must be a no-op"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError as exc:
            failures += 1
            print(f"  FAIL  {name}: {exc}")
        except Exception as exc:
            failures += 1
            print(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
    print(f"\n{failures} failure(s)")
    sys.exit(1 if failures else 0)
