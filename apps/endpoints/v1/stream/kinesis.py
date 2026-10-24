"""The transaction stream through Kinesis: the producer puts, the consumer scores.

Records are keyed by card, so each card's charges arrive in order. The consumer saves its
place (the last sequence number per shard) in the meta table after every record, so a
restart carries on where it stopped.
"""

import asyncio
import json
import logging

import boto3

from apps import configs
from apps.core import state
from apps.endpoints.v1.transactions import service as transactions


def kinesis_client():
    return boto3.client("kinesis", region_name=configs.AWS_REGION)


def meta_table():
    return boto3.resource("dynamodb", region_name=configs.AWS_REGION).Table(configs.TABLE_META)


def put(txn):
    kinesis_client().put_record(
        StreamName=configs.STREAM_NAME,
        Data=json.dumps(txn).encode(),
        PartitionKey=txn["card_id"],
    )


def read_checkpoint(shard_id):
    item = meta_table().get_item(Key={"name": f"kinesis:{shard_id}"}).get("Item")
    if item is None:
        return None
    return item["sequence"]


def save_checkpoint(shard_id, sequence):
    meta_table().put_item(Item={"name": f"kinesis:{shard_id}", "sequence": sequence})


def shard_iterator(client, shard_id):
    sequence = read_checkpoint(shard_id)
    if sequence is None:
        response = client.get_shard_iterator(
            StreamName=configs.STREAM_NAME, ShardId=shard_id, ShardIteratorType="TRIM_HORIZON"
        )
    else:
        response = client.get_shard_iterator(
            StreamName=configs.STREAM_NAME,
            ShardId=shard_id,
            ShardIteratorType="AFTER_SEQUENCE_NUMBER",
            StartingSequenceNumber=sequence,
        )
    return response["ShardIterator"]


async def consume_once(handler):
    """Read one batch from every shard and hand each new transaction to the handler."""
    client = kinesis_client()
    shards = await asyncio.to_thread(client.list_shards, StreamName=configs.STREAM_NAME)
    handled = 0
    for shard in shards["Shards"]:
        shard_id = shard["ShardId"]
        iterator = await asyncio.to_thread(shard_iterator, client, shard_id)
        response = await asyncio.to_thread(client.get_records, ShardIterator=iterator, Limit=100)
        for record in response["Records"]:
            # A record that cannot be read or processed is logged and passed over, so the
            # stream never gets stuck on it.
            try:
                txn = json.loads(record["Data"])
                txn_id = txn["txn_id"]
                # Kinesis can deliver a record twice; a transaction we already have is skipped.
                if txn_id not in state.transactions:
                    await handler(txn)
                    handled += 1
            except Exception:
                logging.exception("could not process Kinesis record %s", record["SequenceNumber"])
            await asyncio.to_thread(save_checkpoint, shard_id, record["SequenceNumber"])
    return handled


async def run_consumer():
    while True:
        try:
            handled = await consume_once(transactions.process)
        except Exception:
            logging.exception("could not read from Kinesis")
            handled = 0
        if handled == 0:
            await asyncio.sleep(1)
