import asyncio
import logging

from apps import configs
from apps.core import state
from apps.endpoints.v1.stream.generator import Generator
from apps.endpoints.v1.transactions import service as transactions

generator = Generator()
status = {"running": False, "generated": 0, "interval_seconds": configs.STREAM_INTERVAL_SECONDS}
_tasks = {}


def load_history():
    for txn in generator.history():
        state.card_history.setdefault(txn["card_id"], []).append(txn)


async def run():
    while status["running"]:
        txn = generator.next_transaction()
        try:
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
    task = _tasks.pop("stream", None)
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    return status
