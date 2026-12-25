"""Receipt record building for the receipt-processor Lambda."""

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from structured_logging import logger


def _normalize_receipt_date(raw: str) -> str | None:
    """Return the first YYYY-MM-DD or MM/DD/YYYY date in raw as YYYY-MM-DD, else None."""
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if m:
        year, month, day = m.groups()
    else:
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw)
        if not m:
            return None
        month, day, year = m.groups()
    try:
        return datetime(int(year), int(month), int(day)).strftime("%Y-%m-%d")
    except ValueError:
        return None


def build_dynamodb_item(
    bucket: str, key: str, receipt: Dict[str, Any], object_attrs: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Build a plain Python dict for the receipt returned by process_receipt_with_textract().
    object_attrs is the S3 event data (eTag, size, eventTime, versionId) stored as
    objectMetadata. Pass the result to put_item(), which serializes it.

    Table keys: receiptId (partition, S) and receiptDate (sort, S, YYYY-MM-DD).
    receiptId holds the receipt number. If none was found, a generated UUID is used
    because DynamoDB rejects empty key values. If no usable date is found on the
    receipt, the processing date (UTC) is used.
    """
    attrs = receipt["attributes"]
    receipt_number = attrs.get("receipt_number", "")
    if not receipt_number:
        receipt_number = str(uuid.uuid4())
        logger.warning("No receipt number on %s/%s; generated one", bucket, key)
    receipt_date = _normalize_receipt_date(attrs.get("date", ""))
    if receipt_date is None:
        receipt_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        logger.warning("No usable date on %s/%s; using processing date", bucket, key)

    # storeAddress holds the address followed by the phone and website, if found
    store_address = ", ".join(
        part
        for part in (
            attrs.get("store_address", ""),
            attrs.get("store_phone", ""),
            attrs.get("store_website", ""),
        )
        if part
    )

    document = {
        "receiptNo": receipt_number,
        "receiptDate": receipt_date,
        "storeName": attrs.get("store_name", ""),
        "storeAddress": store_address,
        "cashier": attrs.get("cashier", ""),
        "register": attrs.get("register", ""),
        "subtotal": attrs.get("subtotal", ""),
        "salesTax": attrs.get("sales_tax", ""),
        "total": attrs.get("total", ""),
        "changeDue": attrs.get("change_due", ""),
        "lineItems": [
            {
                "item": li.get("item", ""),
                "quantity": li.get("quantity", ""),
                "unitPrice": li.get("unit_price", ""),
                "amount": li.get("amount", ""),
            }
            for li in receipt["line_items"]
        ],
        "s3Path": f"s3://{bucket}/{key}",
        "objectMetadata": {
            "s3Uri": f"s3://{bucket}/{key}",
            "eTag": object_attrs.get("eTag", ""),
            "size": object_attrs.get("size", 0),
            "eventTime": object_attrs.get("eventTime", ""),
            "versionId": object_attrs.get("versionId", ""),
            "extractedAt": datetime.now(timezone.utc).isoformat(),
        },
    }
    return document
