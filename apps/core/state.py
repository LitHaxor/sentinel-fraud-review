import logging

# Everything lives in memory: a restart starts from an empty screen.
transactions = {}
card_history = {}
clients = set()


async def broadcast(kind, data):
    message = {"type": kind, "data": data}
    for websocket in list(clients):
        try:
            await websocket.send_json(message)
        except Exception:
            logging.info("dropping a closed websocket")
            clients.discard(websocket)


def reset():
    transactions.clear()
    card_history.clear()
