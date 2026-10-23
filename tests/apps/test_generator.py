from datetime import datetime

from apps.endpoints.v1.stream.generator import LARGE_FRAUD, SMALL_FRAUD, Generator

START = datetime(2026, 1, 1, 21, 30)


def test_history_gives_every_card_legit_spending_before_the_stream():
    generator = Generator(seed=1, customers=5, start=START)
    past = generator.history(per_customer=10)
    assert len(past) == 50
    assert len({txn["card_id"] for txn in past}) == 5
    for txn in past:
        assert txn["injected_fraud"] is False
        assert txn["time"] < START.isoformat()


def test_same_seed_gives_the_same_stream():
    first = Generator(seed=7, start=START)
    second = Generator(seed=7, start=START)
    for _ in range(30):
        assert first.next_transaction() == second.next_transaction()


def test_fraud_comes_in_bursts_of_known_patterns():
    generator = Generator(seed=3, start=START)
    stream = [generator.next_transaction() for _ in range(400)]
    fraud = [txn for txn in stream if txn["injected_fraud"]]

    assert len(fraud) > 0
    assert max(txn["amount"] for txn in fraud) >= 250
    for txn in fraud:
        assert txn["category"] in SMALL_FRAUD or txn["category"] in LARGE_FRAUD


def test_clock_moves_forward():
    generator = Generator(seed=5, start=START)
    times = [generator.next_transaction()["time"] for _ in range(50)]
    assert times == sorted(times)
