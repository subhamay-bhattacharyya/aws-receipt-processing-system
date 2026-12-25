"""Textract AnalyzeExpense extraction for the receipt-processor Lambda."""

from typing import Any, Dict

from botocore.exceptions import BotoCoreError, ClientError

from structured_logging import logger


class ReceiptExtractionError(Exception):
    """Raised when Textract AnalyzeExpense fails for a receipt/invoice."""


# Textract SummaryFields type -> receipt attribute name
RECEIPT_FIELD_MAP = {
    "VENDOR_ADDRESS": "store_address",
    "VENDOR_PHONE": "store_phone",
    "VENDOR_URL": "store_website",
    "INVOICE_RECEIPT_ID": "receipt_number",
    "INVOICE_RECEIPT_DATE": "date",
    "SUBTOTAL": "subtotal",
    "TAX": "sales_tax",
    "TOTAL": "total",
}

# Textract reports these as type OTHER; match on the label text instead
RECEIPT_LABEL_MAP = {
    "cashier": "cashier",
    "register": "register",
    "change due": "change_due",
}


def process_receipt_with_textract(
    client: Any, bucket: str, key: str
) -> Dict[str, Any]:
    """
    Extract receipt attributes and line items from a receipt in S3 using
    Textract AnalyzeExpense.

    Returns {"attributes": {...}, "line_items": [...]}, where attributes has
    keys store_name, store_address, store_phone, store_website, receipt_number,
    date, cashier, register, subtotal, sales_tax, total, change_due
    (missing values are omitted) and each line item has item, quantity,
    unit_price, amount. Logs both. Raises ReceiptExtractionError if the
    Textract call fails.
    """
    logger.info("Calling Textract analyze_expense for %s/%s", bucket, key)
    try:
        response = client.analyze_expense(
            Document={"S3Object": {"Bucket": bucket, "Name": key}}
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "Unknown")
        logger.error(
            "Textract analyze_expense failed for %s/%s (%s): %s",
            bucket,
            key,
            code,
            exc,
        )
        raise ReceiptExtractionError(
            f"Textract AnalyzeExpense failed ({code}) for {bucket}/{key}"
        ) from exc
    except BotoCoreError as exc:
        logger.error("Textract analyze_expense failed for %s/%s: %s", bucket, key, exc)
        raise ReceiptExtractionError(
            f"Textract AnalyzeExpense failed for {bucket}/{key}"
        ) from exc

    attributes: Dict[str, str] = {}
    vendor_names: list[str] = []
    items: list[dict[str, str]] = []
    field_map = {
        "ITEM": "item",
        "QUANTITY": "quantity",
        "UNIT_PRICE": "unit_price",
        "PRICE": "amount",
    }

    for expense_doc in response.get("ExpenseDocuments", []):
        # Header attributes (store, receipt number, date, cashier, register)
        for field in expense_doc.get("SummaryFields", []):
            field_type = field.get("Type", {}).get("Text", "")
            value = field.get("ValueDetection", {}).get("Text", "")

            if field_type == "VENDOR_NAME":
                # Collected separately; the store name is chosen after the loop
                vendor_names.append(value)
            elif field_type in RECEIPT_FIELD_MAP:
                attributes.setdefault(RECEIPT_FIELD_MAP[field_type], value)
            elif field_type == "OTHER":
                label = field.get("LabelDetection", {}).get("Text", "")
                label = label.rstrip(":").strip().lower()
                if label in RECEIPT_LABEL_MAP:
                    attributes.setdefault(RECEIPT_LABEL_MAP[label], value)

        # Line items
        for group in expense_doc.get("LineItemGroups", []):
            for line_item in group.get("LineItems", []):
                row: dict[str, str] = {}
                for field in line_item.get("LineItemExpenseFields", []):
                    field_type = field.get("Type", {}).get("Text", "")
                    if field_type in field_map:
                        row[field_map[field_type]] = field.get(
                            "ValueDetection", {}
                        ).get("Text", "")
                if "item" in row:
                    items.append(row)

    # Textract can tag other text (e.g. a footer "Thank you for shopping at X!")
    # as VENDOR_NAME. Prefer the name that matches the first line of the address,
    # otherwise use the first VENDOR_NAME found.
    address_first_line = (
        attributes.get("store_address", "").split("\n")[0].strip().lower()
    )
    store_name = next(
        (n for n in vendor_names if n.strip().lower() == address_first_line),
        vendor_names[0] if vendor_names else None,
    )
    if store_name:
        attributes["store_name"] = store_name

    logger.info("Receipt attributes from %s/%s: %s", bucket, key, attributes)
    logger.info(
        "Extracted %d line items from %s/%s: %s", len(items), bucket, key, items
    )
    return {"attributes": attributes, "line_items": items}
