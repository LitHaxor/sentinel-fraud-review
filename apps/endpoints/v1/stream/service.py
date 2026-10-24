import asyncio
import logging
from datetime import datetime, timedelta

from apps import configs
from apps.core import state, store
from apps.endpoints.v1.stream import kinesis
from apps.endpoints.v1.stream.generator import Generator
from apps.endpoints.v1.transactions import service as transactions

generator = Generator()
status = {"running": False, "generated": 0, "interval_seconds": configs.STREAM_INTERVAL_SECONDS}
_tasks = {}


def load_history():
    for txn in generator.history():
        state.card_history.setdefault(txn["card_id"], []).append(txn)
        store.save_history(txn)


def resume_clock():
    """After a restart, carry on from the newest stored time, so new charges come after old ones."""
    newest = None
    for record in state.transactions.values():
        if newest is None or record["time"] > newest:
            newest = record["time"]
    for history in state.card_history.values():
        for txn in history:
            if newest is None or txn["time"] > newest:
                newest = txn["time"]
    if newest is None:
        return
    latest = datetime.fromisoformat(newest)
    if latest >= generator.clock:
        generator.clock = latest + timedelta(minutes=1)


async def run():
    while status["running"]:
        txn = generator.next_transaction()
        try:
            if configs.STREAM_SOURCE == "kinesis":
                # The consumer picks it up from Kinesis and scores it.
                await asyncio.to_thread(kinesis.put, txn)
            else:
                await transactions.process(txn)
            status["generated"] += 1
        except Exception:
            logging.exception("could not process transaction %s", txn["txn_id"])
        await asyncio.sleep(status["interval_seconds"])


def start():
    if status["running"]:
        return status
    if not state.card_history:
        load_history()
    status["running"] = True
    _tasks["stream"] = asyncio.create_task(run())
    return status


async def stop():
    status["running"] = False
    await cancel("stream")
    return status


def start_consumer():
    if configs.STREAM_SOURCE == "kinesis" and "consumer" not in _tasks:
        _tasks["consumer"] = asyncio.create_task(kinesis.run_consumer())


async def stop_consumer():
    await cancel("consumer")


async def cancel(name):
    task = _tasks.pop(name, None)
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
