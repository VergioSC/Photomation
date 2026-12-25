#!/usr/bin/env python3
"""Lambda entrypoint: an SQS-triggered Lambda, one of the two worker variants.

Lambda delivers a batch of SQS records in `event["Records"]`; each record's
body is an S3 event. We score every object, and use partial-batch-response
(reporting only the message ids that failed) so a single bad message is retried
without replaying the whole batch. The scoring core is shared with the Fargate
poller, so the two are a fair comparison in Phase 4.

Configured by environment variables (set by Terraform):
    PHOTOMATION_SCORES_TABLE, PHOTOMATION_BATCHES_TABLE, PHOTOMATION_UPLOADS_PREFIX
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cloud.worker import handler as core        # noqa: E402
from cloud.worker.events import records_from_s3_event  # noqa: E402

# Built once per container, reused across invocations (Lambda keeps a warm
# container between calls), so the boto3 clients and the ONNX model (if the ML
# scorer is used) are not rebuilt on every message.
_CLIENTS = None


def _clients():
    global _CLIENTS
    if _CLIENTS is None:
        import boto3
        s3 = boto3.client("s3")
        dynamodb = boto3.resource("dynamodb")
        _CLIENTS = {
            "s3": s3,
            "scores": dynamodb.Table(os.environ["PHOTOMATION_SCORES_TABLE"]),
            "batches": dynamodb.Table(os.environ["PHOTOMATION_BATCHES_TABLE"]),
            "prefix": os.environ.get("PHOTOMATION_UPLOADS_PREFIX", "uploads/"),
        }
    return _CLIENTS


def lambda_handler(event, context=None):
    """SQS -> Lambda entrypoint. Returns partial-batch-response failures."""
    clients = _clients()
    failures = []
    for record in event.get("Records", []):
        message_id = record.get("messageId")
        try:
            for bucket, key in records_from_s3_event(record.get("body", "")):
                core.process_object(
                    bucket, key,
                    s3_client=clients["s3"],
                    scores_table=clients["scores"],
                    batches_table=clients["batches"],
                    uploads_prefix=clients["prefix"])
        except Exception as exc:                 # infra error: let SQS retry it
            core.log(event="error", message_id=message_id, error=str(exc))
            if message_id:
                failures.append({"itemIdentifier": message_id})
    # SQS partial batch response: only these messages are retried.
    return {"batchItemFailures": failures}
