"""Fake AWS for tests: moto, fake credentials, and the app's tables, bucket and stream."""

import boto3
import pytest
from moto import mock_aws

from apps import configs

REGION = "us-east-1"


@pytest.fixture
def fake_aws(monkeypatch):
    # Fake keys, so nothing can ever reach a real account or profile.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.setattr(configs, "AWS_REGION", REGION)
    with mock_aws():
        yield


def create_transactions_table():
    boto3.client("dynamodb", region_name=REGION).create_table(
        TableName=configs.TABLE_TRANSACTIONS,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "txn_id", "KeyType": "HASH"}],
        AttributeDefinitions=[
            {"AttributeName": "txn_id", "AttributeType": "S"},
            {"AttributeName": "feed", "AttributeType": "S"},
            {"AttributeName": "card_id", "AttributeType": "S"},
            {"AttributeName": "time", "AttributeType": "S"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "recent",
                "KeySchema": [
                    {"AttributeName": "feed", "KeyType": "HASH"},
                    {"AttributeName": "time", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            },
            {
                "IndexName": "by_card",
                "KeySchema": [
                    {"AttributeName": "card_id", "KeyType": "HASH"},
                    {"AttributeName": "time", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            },
        ],
    )


def create_history_table():
    boto3.client("dynamodb", region_name=REGION).create_table(
        TableName=configs.TABLE_HISTORY,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[
            {"AttributeName": "card_id", "KeyType": "HASH"},
            {"AttributeName": "sort", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "card_id", "AttributeType": "S"},
            {"AttributeName": "sort", "AttributeType": "S"},
        ],
    )


def create_meta_table():
    boto3.client("dynamodb", region_name=REGION).create_table(
        TableName=configs.TABLE_META,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "name", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "name", "AttributeType": "S"}],
    )


def create_tables():
    create_transactions_table()
    create_history_table()
    create_meta_table()
