#!/usr/bin/env python3
"""The compute-agnostic worker core: score ONE S3 object, idempotently.

This is the function both entrypoints call - the SQS poller (Fargate) and the
Lambda handler - so the two run identical logic and Phase 4 can compare them
fairly. It does exactly five things for one object:

  1. download that single object from S3,
  2. score it with the SAME pure scorer the local app uses (scoring.py),
  3. write the result to DynamoDB with a CONDITIONAL write, so a redelivery
     (SQS is at-least-once) writes the item at most once - processing is
     idempotent,
  4. atomically increment the batch's done-counter,
  5. return a small result dict and emit one structured JSON log line.

It never raises for a photo that will not decode: that is a result with a
load_error, written like any other, so one bad image does not fail the batch.
It DOES raise for infrastructure failures (S3/DynamoDB errors), so the message
goes back on the queue and, after enough tries, to the DLQ.

Clients (s3, dynamodb table resources) are passed in, so the tests drive it
with moto and nothing talks to real AWS.
"""

from __future__ import annotations

import json
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scoring     # noqa: E402  the Phase 0 pure core


def _num(value):
    """DynamoDB rejects Python floats; it wants Decimal. Convert via str so the
    Decimal matches the rounded value exactly rather than the float's binary
    tail (Decimal(0.1) is long and ugly; Decimal("0.1") is not)."""
    return Decimal(str(value))


def log(**fields):
    """One structured JSON log line. CloudWatch indexes the fields.

    Always includes a timestamp; callers add batch_id, photo_key, duration_ms,
    etc. Printed to stdout, which both Fargate and Lambda ship to CloudWatch.
    """
    fields.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    print(json.dumps(fields, default=str), flush=True)


def batch_id_for(key, uploads_prefix="uploads/"):
    """Derive the batch id from an object key.

    Keys look like  uploads/<batch_id>/<filename>. The batch id is the first
    path segment after the prefix, so every photo of one shoot shares it. A key
    that does not fit that shape has no batch, and is reported rather than
    guessed at.
    """
    rest = key[len(uploads_prefix):] if key.startswith(uploads_prefix) else key
    parts = rest.split("/", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None, None
    return parts[0], parts[1]       # (batch_id, filename)


def process_object(bucket, key, *, s3_client, scores_table, batches_table,
                   uploads_prefix="uploads/"):
    """Score one S3 object and record it. Returns a result dict.

    Raises only on infrastructure errors (download or DynamoDB failures), so
    the message is retried; a photo that merely fails to decode is recorded as
    a result with load_error and is NOT retried.
    """
    start = time.perf_counter()
    batch_id, filename = batch_id_for(key, uploads_prefix)
    if batch_id is None:
        log(event="skip", reason="key not in uploads/<batch>/<file> shape", key=key)
        return {"status": "skipped", "key": key, "reason": "bad key shape"}

    # 1. Download this one object's bytes.
    obj = s3_client.get_object(Bucket=bucket, Key=key)
    data = obj["Body"].read()

    # 2. Score with the identical pure core the local app uses.
    result = scoring.score_photo(data, name=filename)
    verdict_fields = {
        # DynamoDB stores numbers as Decimal, not float.
        "blur": _num(round(result.blur, 4)),
        "width": int(result.width),
        "height": int(result.height),
        "signature": result.signature_hex,
        "black": _num(round(result.black, 4)),
        "blown": _num(round(result.blown, 4)),
        "decode": result.decode,
        "load_error": result.load_error,
    }

    # 3. Conditional write: only if this (batch, photo) has no result yet.
    #    A redelivery hits the condition and is a harmless no-op, so the counter
    #    (step 4) is only ever incremented once per photo.
    already_done = _put_if_absent(scores_table, batch_id, key, verdict_fields)

    if already_done:
        log(event="duplicate", batch_id=batch_id, photo_key=key,
            duration_ms=round((time.perf_counter() - start) * 1000, 1))
        return {"status": "duplicate", "batch_id": batch_id, "key": key}

    # 4. Atomically bump the batch's done-counter, and read the new totals.
    done, total = _increment_done(batches_table, batch_id)

    duration_ms = round((time.perf_counter() - start) * 1000, 1)
    log(event="scored", batch_id=batch_id, photo_key=key,
        blur=verdict_fields["blur"], load_error=result.load_error,
        done=done, total=total, duration_ms=duration_ms)

    return {
        "status": "scored",
        "batch_id": batch_id,
        "key": key,
        "done": done,
        "total": total,
        "complete": total is not None and done >= total,
        "duration_ms": duration_ms,
    }


def _put_if_absent(scores_table, batch_id, photo_key, fields):
    """Write the score item only if it is not already there.

    Returns True when the item ALREADY existed (a duplicate delivery), False
    when this call wrote it. The conditional expression is what makes the whole
    worker idempotent under SQS's at-least-once delivery.
    """
    from botocore.exceptions import ClientError
    item = {"batch_id": batch_id, "photo_key": photo_key,
            "scored_at": int(time.time()), **fields}
    try:
        scores_table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(photo_key)")
        return False
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return True
        raise


def _increment_done(batches_table, batch_id):
    """Atomically add 1 to the batch's done counter. Returns (done, total).

    ADD is atomic in DynamoDB, so two workers finishing at the same moment both
    count - the counter cannot lose an increment. total is whatever the batch
    was created with (None if the batch item has no total yet).
    """
    resp = batches_table.update_item(
        Key={"batch_id": batch_id},
        UpdateExpression="SET done = if_not_exists(done, :zero) + :one",
        ExpressionAttributeValues={":one": 1, ":zero": 0},
        ReturnValues="ALL_NEW")
    attrs = resp.get("Attributes", {})
    done = int(attrs.get("done", 0))
    total = int(attrs["total"]) if "total" in attrs and attrs["total"] is not None else None
    return done, total
