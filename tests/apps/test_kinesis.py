import asyncio

import boto3
import pytest

from apps import configs
from apps.core import state
from apps.endpoints.v1.stream import kinesis
from apps.endpoints.v1.stream import service as stream_service
from tests.apps.aws_fixtures import REGION, create_meta_table, fake_aws  # noqa: F401


def txn(txn_id, card_id):
    return {"txn_id": txn_id, "card_id": card_id, "time": "2026-12-24T10:00:00", "amount": 10.0}


@pytest.fixture
def stream(fake_aws):  # noqa: F811
    boto3.client("kinesis", region_name=REGION).create_stream(
        StreamName=configs.STREAM_NAME, ShardCount=1
    )
    create_meta_table()
    state.reset()
    yield
    state.reset()


class Recorder:
    def __init__(self, fail_on=None):
        self.seen = []
        self.fail_on = fail_on

    async def __call__(self, txn):
        if txn["txn_id"] == self.fail_on:
            raise ValueError("model error")
        self.seen.append(txn["txn_id"])


def consume(handler):
    return asyncio.run(kinesis.consume_once(handler))


def test_records_come_back_in_order_per_card(stream):
    for txn_id, card_id in [
        ("a1", "card_a"),
        ("b1", "card_b"),
        ("a2", "card_a"),
        ("a3", "card_a"),
        ("b2", "card_b"),
    ]:
        kinesis.put(txn(txn_id, card_id))
    recorder = Recorder()

    handled = consume(recorder)

    assert handled == 5
    card_a = [txn_id for txn_id in recorder.seen if txn_id.startswith("a")]
    card_b = [txn_id for txn_id in recorder.seen if txn_id.startswith("b")]
    assert card_a == ["a1", "a2", "a3"]
    assert card_b == ["b1", "b2"]


def test_checkpoint_resumes_without_reprocessing(stream):
    kinesis.put(txn("a1", "card_a"))
    kinesis.put(txn("a2", "card_a"))
    consume(Recorder())

    kinesis.put(txn("a3", "card_a"))
    recorder = Recorder()
    consume(recorder)

    assert recorder.seen == ["a3"]


def test_redelivered_known_txn_is_skipped(stream):
    state.transactions["a1"] = {"txn_id": "a1"}
    kinesis.put(txn("a1", "card_a"))
    recorder = Recorder()

    handled = consume(recorder)

    assert handled == 0
    assert recorder.seen == []


def test_failing_record_is_skipped_and_checkpointed(stream):
    kinesis.put(txn("bad", "card_a"))
    kinesis.put(txn("good", "card_a"))
    failing = Recorder(fail_on="bad")

    consume(failing)
    assert failing.seen == ["good"]

    again = Recorder()
    consume(again)
    assert again.seen == []


def test_kinesis_mode_producer_puts_instead_of_processing(stream, monkeypatch):
    monkeypatch.setattr(configs, "STREAM_SOURCE", "kinesis")

    async def stop_after_one(seconds):
        stream_service.status["running"] = False

    monkeypatch.setattr(stream_service.asyncio, "sleep", stop_after_one)
    stream_service.status["running"] = True

    asyncio.run(stream_service.run())

    recorder = Recorder()
    consume(recorder)
    assert len(recorder.seen) == 1
    assert state.transactions == {}


def test_bad_payloads_are_skipped_and_checkpointed(stream):
    client = boto3.client("kinesis", region_name=REGION)
    client.put_record(StreamName=configs.STREAM_NAME, Data=b"not json", PartitionKey="card_a")
    client.put_record(StreamName=configs.STREAM_NAME, Data=b'{"x": 1}', PartitionKey="card_a")
    kinesis.put(txn("good", "card_a"))
    recorder = Recorder()

    consume(recorder)
    assert recorder.seen == ["good"]

    again = Recorder()
    assert consume(again) == 0
