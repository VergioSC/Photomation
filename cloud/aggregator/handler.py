#!/usr/bin/env python3
"""Aggregate one finished batch: burst groups and batch-relative ranking.

Triggered once the batch's done-counter reaches its total. It reads every
scored photo of the batch from DynamoDB, runs the SAME burst grouping the local
app and dashboard use (scoring.group_bursts), computes each photo's percentile
rank within the batch, and writes the batch-level result back.

Idempotent: it marks the batch "aggregated" with a conditional write, so a
second trigger (the counter can be observed crossing the total more than once)
does the work at most once.

Clients are injected, so the tests drive it with moto.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scoring     # noqa: E402
from cloud.worker.handler import log            # noqa: E402  reuse structured log


def _all_scores(scores_table, batch_id):
    """Every scored item for a batch, as a list, following pagination."""
    from boto3.dynamodb.conditions import Key
    items, kwargs = [], {
        "KeyConditionExpression": Key("batch_id").eq(batch_id)}
    while True:
        resp = scores_table.query(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def aggregate(batch_id, *, scores_table, batches_table):
    """Group bursts and rank one batch. Returns a summary dict.

    Returns {"status": "already"} if the batch was aggregated before, so a
    repeat trigger is a no-op.
    """
    start = time.perf_counter()

    # Claim the batch: set aggregated=true only if it is not already set. A
    # second trigger fails the condition and returns early.
    from botocore.exceptions import ClientError
    try:
        batches_table.update_item(
            Key={"batch_id": batch_id},
            UpdateExpression="SET aggregated = :t",
            ConditionExpression="attribute_not_exists(aggregated) OR aggregated = :f",
            ExpressionAttributeValues={":t": True, ":f": False})
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            log(event="aggregate_skip", batch_id=batch_id, reason="already aggregated")
            return {"status": "already", "batch_id": batch_id}
        raise

    items = _all_scores(scores_table, batch_id)

    # Order by photo_key, the capture order: burst grouping is defined on
    # consecutive frames, so the order has to be stable and meaningful.
    items.sort(key=lambda it: it.get("photo_key", ""))

    # Turn the stored items into the PhotoScore shape group_bursts expects.
    photo_scores, usable = [], []
    for it in items:
        name = it.get("photo_key", "")
        if it.get("load_error"):
            ps = scoring.PhotoScore(name=name, load_error=str(it["load_error"]))
        else:
            ps = scoring.PhotoScore(
                name=name,
                blur=float(it.get("blur", 0) or 0),
                signature=int(it.get("signature", "0") or "0", 16)
                if isinstance(it.get("signature"), str) else int(it.get("signature", 0) or 0),
            )
            usable.append(ps)
        photo_scores.append(ps)

    bursts = scoring.group_bursts(photo_scores)

    # Batch-relative percentile rank on blur: where each keeper sits against the
    # rest of this shoot, which is more useful than an absolute score that
    # varies by camera and lens.
    ranked = sorted(usable, key=lambda p: p.blur)
    n = len(ranked)
    percentile = {}
    for i, ps in enumerate(ranked):
        percentile[ps.name] = round(100.0 * (i + 1) / n, 1) if n else 0.0

    picks = [b.pick for b in bursts]

    result = {
        "batch_id": batch_id,
        "photos": len(photo_scores),
        "usable": len(usable),
        "bursts": len(bursts),
        "burst_picks": picks,
        "duration_ms": round((time.perf_counter() - start) * 1000, 1),
    }

    batches_table.update_item(
        Key={"batch_id": batch_id},
        UpdateExpression=("SET burst_count = :bc, burst_picks = :bp, "
                          "aggregated_at = :ts"),
        ExpressionAttributeValues={
            ":bc": len(bursts),
            ":bp": picks,
            ":ts": int(time.time()),
        })

    log(event="aggregated", **result)
    return {"status": "aggregated", **result,
            "percentiles": percentile,
            "bursts": [{"members": list(b.members), "pick": b.pick} for b in bursts]}
