"""DynamoDB helpers for the receipt-processor Lambda."""

from decimal import Decimal
from typing import Any, Optional

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

from structured_logging import logger

PARTITION_KEY = "term"

_deserializer = TypeDeserializer()
_serializer = TypeSerializer()


def get_item(client: Any, table_name: str, term: str) -> Optional[dict[str, Any]]:
    """
    Fetch a single item by its partition key, `term`.

    Args:
        client:     A boto3 low-level DynamoDB client (boto3.client("dynamodb")),
                    created by the caller and reused across invocations.
        table_name: Name of the DynamoDB table.
        term:       Value of the partition key (string type).

    Returns:
        The item as a plain Python dict (attribute values deserialized), or None
        if no item has this term.

    Raises:
        ValueError: If table_name or term is empty.
        botocore.exceptions.ClientError: If DynamoDB rejects the request.
    """
    if not table_name:
        raise ValueError("table_name is required")
    if not term:
        raise ValueError("term is required")

    response = client.get_item(
        TableName=table_name,
        Key={PARTITION_KEY: {"S": term}},
    )
    item = response.get("Item")
    if item is None:
        return None
    return {name: _deserializer.deserialize(value) for name, value in item.items()}


def _to_decimal(value: Any) -> Any:
    """Recursively convert floats to Decimal, since DynamoDB does not accept floats."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_decimal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_decimal(v) for v in value]
    return value


def serialize_dynamodb_item(item: dict) -> dict:
    """Convert a Python dict into DynamoDB attribute-value format, e.g. {"S": "..."}."""
    return {k: _serializer.serialize(_to_decimal(v)) for k, v in item.items()}


def put_item(client: Any, table_name: str, item: dict) -> None:
    """
    Serialize the item and write it to the DynamoDB table.

    Args:
        client:     A boto3 low-level DynamoDB client (boto3.client("dynamodb")).
        table_name: Name of the DynamoDB table.
        item:       Plain Python dict, e.g. from build_dynamodb_item() in index.py.
    """
    client.put_item(
        TableName=table_name,
        Item=serialize_dynamodb_item(item),
    )
    logger.info("Put item %s into %s", item.get("receiptNo", ""), table_name)
