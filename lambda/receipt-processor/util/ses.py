"""SES helpers for the receipt-processor Lambda."""

import html
from typing import Any, Dict

from structured_logging import logger


def _esc(value: Any) -> str:
    """HTML-escape a value. Receipt text is untrusted input."""
    return html.escape(str(value))


def send_email_notification(
    client: Any, sender: str, recipient: str, receipt_data: Dict[str, Any]
) -> None:
    """
    Send an HTML email summarizing a stored receipt.

    Args:
        client:       A boto3 SES client (boto3.client("ses")).
        sender:       Verified SES sender address.
        recipient:    Address that receives the notification.
        receipt_data: Item returned by build_dynamodb_item() in index.py.

    Failures are logged and never raised, so a mail problem does not fail the
    already-stored receipt.
    """
    try:
        total = str(receipt_data.get("total", "")).lstrip("$")

        items_html = ""
        for line in receipt_data.get("lineItems", []):
            name = line.get("item") or "Unknown Item"
            amount = line.get("amount") or "N/A"
            quantity = line.get("quantity") or "1"
            items_html += f"<li>{_esc(name)} - ${_esc(amount)} x {_esc(quantity)}</li>"
        if not items_html:
            items_html = "<li>No items detected</li>"

        html_body = f"""
        <html>
        <body>
            <h2>Receipt Processing Notification</h2>
            <p><strong>Receipt ID:</strong> {_esc(receipt_data.get("receiptNo", ""))}</p>
            <p><strong>Vendor:</strong> {_esc(receipt_data.get("storeName", ""))}</p>
            <p><strong>Date:</strong> {_esc(receipt_data.get("receiptDate", ""))}</p>
            <p><strong>Total Amount:</strong> ${_esc(total)}</p>
            <p><strong>S3 Location:</strong> {_esc(receipt_data.get("s3Path", ""))}</p>

            <h3>Items:</h3>
            <ul>
                {items_html}
            </ul>

            <p>The receipt has been processed and stored in DynamoDB.</p>
        </body>
        </html>
        """

        client.send_email(
            Source=sender,
            Destination={"ToAddresses": [recipient]},
            Message={
                "Subject": {
                    "Data": (
                        f"Receipt Processed: {receipt_data.get('storeName', '')}"
                        f" - ${total}"
                    )
                },
                "Body": {"Html": {"Data": html_body}},
            },
        )
        logger.info("Email notification sent to %s", recipient)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.error("Error sending email notification: %s", exc)
        logger.info("Continuing execution despite email error")
