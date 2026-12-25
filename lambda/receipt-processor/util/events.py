"""S3 event parsing for the receipt-processor Lambda."""

import json
import urllib.parse
from typing import Any

from structured_logging import logger


def _response(status_code: int, body: dict) -> dict:
    """Build an API Gateway-compatible proxy response."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def process_event(event: Any, context: Any) -> Any:
    """
    Core logic. Receives the raw event exactly as Lambda delivers it.
    TODO: parse the event shape you expect and do the work.

    Return any JSON-serializable value. Raise an exception to signal failure;
    the invoking service decides what to do with it (retry, DLQ, or error).
    """
    try:
        # ---- Logic to process the event (SQS-triggered) ----
        s3_object_attributes = None
        for record in event["Records"]:
            body = record["body"]
            # The SQS body is a JSON string containing the S3 notification
            if isinstance(body, str):
                body = json.loads(body)

            # Not every message is an S3 notification. S3 sends an
            # "s3:TestEvent" when event notifications are first configured.
            if "Records" not in body:
                logger.info(
                    "Skipping non-S3 message: %s", body.get("Event", list(body.keys()))
                )
                continue

            for s3_record in body["Records"]:
                bucket = s3_record["s3"]["bucket"]["name"]
                key = urllib.parse.unquote_plus(s3_record["s3"]["object"]["key"])
                # Not every S3 notification carries these fields (e.g. versionId
                # is absent when the bucket is unversioned, and deletes have no
                # eTag/size), so read them optionally.
                s3_object = s3_record["s3"]["object"]
                e_tag = s3_object.get("eTag", "")
                version_id = s3_object.get("versionId", "")
                size = s3_object.get("size", 0)
                event_time = s3_record["eventTime"]
                s3_object_attributes = dict(
                    eTag=e_tag,
                    versionId=version_id,
                    bucketName=bucket,
                    objectKey=key,
                    size=size,
                    eventTime=event_time,
                )

            logger.info(
                "Received event with keys: %s",
                (
                    list(s3_object_attributes.keys())
                    if isinstance(s3_object_attributes, dict)
                    else type(s3_object_attributes).__name__
                ),
            )

        if s3_object_attributes is None:
            logger.info("No S3 records to process in this event")
            return _response(200, {"skipped": "no S3 records"})

        return _response(200, s3_object_attributes)

    except ValueError as exc:
        # Expected, client-side problem (bad input).
        logger.warning("Validation error: %s", exc)
        return _response(400, {"error": str(exc)})

    except Exception:  # pylint: disable=broad-exception-caught
        # Unexpected failure: log the full traceback and return a generic 500.
        logger.exception("Unhandled error")
        return _response(500, {"error": "Internal server error"})
