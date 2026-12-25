"""
AWS Lambda boilerplate template (event-source agnostic).

Entry point : index.handler   (set the handler to "index.handler")
Runtime     : Python 3.12 (standard library + boto3, which the runtime provides)

The handler passes the raw event to process_event() and does not assume a
trigger type. Add parsing for your own event shape inside process_event().
Replace the TODO sections with your business logic.
"""

import json
import os
from typing import Any, Dict

import boto3

from structured_logging import inject_lambda_context, logger
from util import (
    build_dynamodb_item,
    process_event,
    process_receipt_with_textract,
    put_item,
    send_email_notification,
    verify_object,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

# Optional JSON blob in one env var, e.g. APP_CONFIG='{"TABLE_NAME": "my-table"}'
APP_CONFIG: Dict[str, Any] = json.loads(os.environ.get("APP_CONFIG", "{}"))

logger.setLevel(LOG_LEVEL)

# Create SDK clients once per container, outside the handler, so warm
# invocations reuse them.
s3_client = boto3.client("s3")
textract_client = boto3.client("textract")
dynamodb_client = boto3.client("dynamodb")
ses_client = boto3.client("ses")

_environment = json.loads(os.environ["CUSTOM"])
DYNAMODB_TABLE_NAME = _environment["DYNAMODB_TABLE_NAME"]
SES_SENDER_EMAIL = _environment["SES_SENDER_EMAIL"]
SES_RECIPIENT_EMAIL = _environment["SES_RECIPIENT_EMAIL"]


@inject_lambda_context
def handler(event: Any, context: Any) -> Any:
    """
    Lambda entry point. Logs the request ID, delegates to process_event(),
    and lets exceptions propagate so the trigger's normal retry behavior applies.
    """
    request_id = getattr(context, "aws_request_id", "local")
    logger.info("Request %s started", request_id)

    result = process_event(event, context)
    if result["statusCode"] != 200:
        raise RuntimeError(f"Event processing failed: {result['body']}")

    # _response() JSON-encodes the body, so decode it before reading fields
    s3_object_attributes = json.loads(result["body"])
    if "bucketName" not in s3_object_attributes:
        logger.info("Nothing to process; event contained no S3 records")
        return {"skipped": True}
    bucket_name = s3_object_attributes["bucketName"]
    object_key = s3_object_attributes["objectKey"]

    # Verify the object exists before proceeding
    verify_object(s3_client, bucket_name, object_key)

    # Extract invoice/receipt fields with Textract (errors propagate for retry)
    receipt = process_receipt_with_textract(textract_client, bucket_name, object_key)
    item = build_dynamodb_item(bucket_name, object_key, receipt, s3_object_attributes)
    put_item(dynamodb_client, DYNAMODB_TABLE_NAME, item)
    logger.info(
        "Stored receipt %s from %s/%s in %s",
        item["receiptNo"],
        bucket_name,
        object_key,
        DYNAMODB_TABLE_NAME,
    )

    send_email_notification(
        ses_client, SES_SENDER_EMAIL, SES_RECIPIENT_EMAIL, item
    )

    logger.info("Request %s finished", request_id)
    return item
