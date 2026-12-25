#!/usr/bin/env python3
"""Fargate entrypoint: a long-running loop that polls SQS, the other variant.

A container that long-polls the work queue, scores each object, and deletes the
message only after the core handler succeeds - so a crash mid-photo leaves the
message on the queue (hidden until the visibility timeout) and nothing is lost.
Infrastructure failures are left undeleted so SQS redelivers and, after enough
tries, routes to the DLQ. The scoring core is shared with the Lambda handler.

Configured by environment variables (set by Terraform):
    PHOTOMATION_QUEUE_URL, PHOTOMATION_SCORES_TABLE, PHOTOMATION_BATCHES_TABLE,
    PHOTOMATION_UPLOADS_PREFIX

run_once() processes one poll and returns how many messages it handled, so a
test can drive it against moto without an infinite loop.
"""

from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cloud.worker import handler as core        # noqa: E402
from cloud.worker.events import records_from_s3_event  # noqa: E402


def run_once(sqs_client, queue_url, scores_table, batches_table,
             uploads_prefix="uploads/", wait_seconds=20, max_messages=10):
    """Poll once, process what came back, delete only what succeeded.

    Returns (handled, failed). A message whose handler raised is NOT deleted,
    so SQS redelivers it after the visibility timeout - the resilience the DLQ
    depends on.
    """
    resp = sqs_client.receive_message(
        QueueUrl=queue_url,
        MaxNumberOfMessages=max_messages,
        WaitTimeSeconds=wait_seconds)
    messages = resp.get("Messages", [])
    handled = failed = 0

    for message in messages:
        try:
            for bucket, key in records_from_s3_event(message.get("Body", "")):
                core.process_object(
                    bucket, key,
                    s3_client=_s3(sqs_client),
                    scores_table=scores_table,
                    batches_table=batches_table,
                    uploads_prefix=uploads_prefix)
            # Only now, after success, remove it from the queue.
            sqs_client.delete_message(QueueUrl=queue_url,
                                      ReceiptHandle=message["ReceiptHandle"])
            handled += 1
        except Exception as exc:                 # leave it for redelivery / DLQ
            core.log(event="error", error=str(exc),
                     message_id=message.get("MessageId"))
            failed += 1
    return handled, failed


# The poller needs an S3 client too; build it lazily and cache on the sqs
# client object so run_once's signature stays about the queue.
def _s3(sqs_client):
    cached = getattr(sqs_client, "_photomation_s3", None)
    if cached is None:
        import boto3
        cached = boto3.client("s3")
        try:
            sqs_client._photomation_s3 = cached
        except (AttributeError, TypeError):
            pass
    return cached


def main():                                      # pragma: no cover - the loop
    import boto3
    queue_url = os.environ["PHOTOMATION_QUEUE_URL"]
    dynamodb = boto3.resource("dynamodb")
    scores = dynamodb.Table(os.environ["PHOTOMATION_SCORES_TABLE"])
    batches = dynamodb.Table(os.environ["PHOTOMATION_BATCHES_TABLE"])
    prefix = os.environ.get("PHOTOMATION_UPLOADS_PREFIX", "uploads/")
    sqs = boto3.client("sqs")

    stopping = {"flag": False}

    def _stop(signum, frame):
        core.log(event="shutdown", signal=signum)
        stopping["flag"] = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    core.log(event="poller_start", queue=queue_url)
    while not stopping["flag"]:
        run_once(sqs, queue_url, scores, batches, uploads_prefix=prefix)
    core.log(event="poller_stop")


if __name__ == "__main__":
    main()
