"""Write-through persistence to DynamoDB.

Memory (apps.core.state) stays the working copy the app reads from. With STORE=dynamodb,
every change is also written to DynamoDB, and on startup memory is refilled from it, so a
restart of the app keeps the feed, the decisions and the chats.
"""

import json
import logging

import boto3
from boto3.dynamodb.conditions import Key

from apps import configs
from apps.core import state

HISTORY_PER_CARD = 300


def enabled():
    return configs.STORE == "dynamodb"


def table(name):
    # Created on every call, so tests that fake AWS see the fake.
    return boto3.resource("dynamodb", region_name=configs.AWS_REGION).Table(name)


def save_record(record):
    if not enabled():
        return
    item = {
        "txn_id": record["txn_id"],
        "card_id": record["card_id"],
        "time": record["time"],
        "feed": "all",
        # Stored as JSON text, so floats need no conversion to Decimal.
        "record": json.dumps(record),
    }
    try:
        table(configs.TABLE_TRANSACTIONS).put_item(Item=item)
    except Exception:
        logging.exception("could not save transaction %s", record["txn_id"])


def save_history(txn):
    if not enabled():
        return
    item = {
        "card_id": txn["card_id"],
        "sort": f"{txn['time']}#{txn['txn_id']}",
        "txn": json.dumps(txn),
    }
    try:
        table(configs.TABLE_HISTORY).put_item(Item=item)
    except Exception:
        logging.exception("could not save history for transaction %s", txn["txn_id"])


def newest_records():
    """The newest records, newest first, at most MAX_TRANSACTIONS."""
    records = []
    query = {
        "IndexName": "recent",
        "KeyConditionExpression": Key("feed").eq("all"),
        "ScanIndexForward": False,
    }
    while len(records) < configs.MAX_TRANSACTIONS:
        page = table(configs.TABLE_TRANSACTIONS).query(**query)
        for item in page["Items"]:
            records.append(json.loads(item["record"]))
        if "LastEvaluatedKey" not in page:
            break
        query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return records[: configs.MAX_TRANSACTIONS]


def all_history():
    items = []
    scan = {}
    while True:
        page = table(configs.TABLE_HISTORY).scan(**scan)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            break
        scan["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return items


def load():
    if not enabled():
        return

    records = newest_records()
    records.reverse()  # memory keeps the oldest first
    state.transactions.clear()
    for record in records:
        state.transactions[record["txn_id"]] = record

    items = all_history()
    items.sort(key=lambda item: item["sort"])
    state.card_history.clear()
    for item in items:
        txn = json.loads(item["txn"])
        state.card_history.setdefault(txn["card_id"], []).append(txn)
    for card_id in state.card_history:
        state.card_history[card_id] = state.card_history[card_id][-HISTORY_PER_CARD:]


def check_tables():
    if not enabled():
        return
    client = boto3.client("dynamodb", region_name=configs.AWS_REGION)
    for name in [configs.TABLE_TRANSACTIONS, configs.TABLE_HISTORY, configs.TABLE_META]:
        try:
            client.describe_table(TableName=name)
        except client.exceptions.ResourceNotFoundException:
            raise RuntimeError(f"missing DynamoDB table: {name}") from None
