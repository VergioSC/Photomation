#!/usr/bin/env python3
"""Pull (bucket, key) pairs out of the S3 event an SQS message carries.

S3 sends an ObjectCreated event; SQS wraps it as the message body. The two
entrypoints both need to turn that envelope into the plain (bucket, key) pairs
the core handler wants, so the parsing lives here once. Keys arrive URL-encoded
in S3 events ("a%20b.jpg"), so they are decoded.
"""

import json
import urllib.parse


def records_from_s3_event(body):
    """Yield (bucket, key) from one S3 event body (a dict or a JSON string).

    Tolerates the shapes that actually arrive: a real S3 event with a
    "Records" list, and the S3 test event ("s3:TestEvent") that S3 sends once
    when a notification is first configured, which has no Records and should be
    ignored rather than crash a worker.
    """
    if isinstance(body, (str, bytes)):
        try:
            body = json.loads(body)
        except (ValueError, TypeError):
            return
    if not isinstance(body, dict):
        return
    for record in body.get("Records", []):
        s3 = record.get("s3", {})
        bucket = s3.get("bucket", {}).get("name")
        raw_key = s3.get("object", {}).get("key")
        if not bucket or not raw_key:
            continue
        # S3 URL-encodes keys and turns spaces into '+'.
        key = urllib.parse.unquote_plus(raw_key)
        yield bucket, key
