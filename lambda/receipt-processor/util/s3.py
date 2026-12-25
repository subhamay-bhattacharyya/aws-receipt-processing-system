"""S3 helpers for the receipt-processor Lambda."""

from typing import Any

from structured_logging import logger


class ObjectAccessError(Exception):
    """Raised when the S3 object referenced by an event cannot be verified."""


def verify_object(client: Any, bucket: str, key: str) -> None:
    """
    Confirm the S3 object exists and is readable with a HeadObject call.

    Args:
        client: A boto3 S3 client (boto3.client("s3")), reused across invocations.
        bucket: Bucket name from the S3 event.
        key:    Object key from the S3 event (already URL-decoded).

    Raises:
        ObjectAccessError: If HeadObject fails for any reason.
    """
    try:
        client.head_object(Bucket=bucket, Key=key)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Object verification failed: %s", exc)
        raise ObjectAccessError(
            f"Unable to access object {key} in bucket {bucket}: {exc}"
        ) from exc
    logger.info("Object verification successful: %s/%s", bucket, key)
