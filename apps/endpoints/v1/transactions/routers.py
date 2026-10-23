from fastapi import APIRouter, HTTPException

from apps.core import state
from apps.endpoints.v1.transactions import service
from apps.endpoints.v1.transactions.schemas import (
    AnswerIn,
    ChatIn,
    ChatOut,
    DecisionIn,
    TransactionIn,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])


def find(txn_id):
    record = state.transactions.get(txn_id)
    if record is None:
        raise HTTPException(status_code=404, detail="transaction not found")
    return record


@router.get("")
async def list_transactions(limit: int = 100):
    return service.newest(limit)


@router.post("")
async def submit_transaction(txn: TransactionIn):
    if txn.txn_id in state.transactions:
        raise HTTPException(status_code=409, detail="transaction already exists")
    return await service.process(txn.model_dump())


@router.get("/{txn_id}")
async def get_transaction(txn_id: str):
    return find(txn_id)


@router.post("/{txn_id}/decision")
async def decide(txn_id: str, decision: DecisionIn):
    record = find(txn_id)
    if record["status"] not in service.OPEN_STATUSES:
        raise HTTPException(status_code=409, detail=f"transaction is {record['status']}")
    return await service.decide(record, decision.action, decision.note)


@router.post("/{txn_id}/chat", response_model=ChatOut)
async def chat(txn_id: str, body: ChatIn):
    record = find(txn_id)
    return await service.chat(record, body.message)


@router.post("/{txn_id}/chat/{index}/answer")
async def answer_card(txn_id: str, index: int, body: AnswerIn):
    record = find(txn_id)
    if index < 0 or index >= len(record["chat"]) or "card" not in record["chat"][index]:
        raise HTTPException(status_code=404, detail="no decision card at this position")

    message = record["chat"][index]
    if message["answer"] is not None:
        raise HTTPException(status_code=409, detail="this card was already answered")

    offered = [option["action"] for option in message["card"]["options"]]
    if body.action not in offered:
        raise HTTPException(status_code=422, detail=f"this card offers {offered}")
    if body.action != "dismiss" and record["status"] not in service.OPEN_STATUSES:
        raise HTTPException(status_code=409, detail=f"transaction is {record['status']}")

    return await service.answer(record, index, body.action, body.note)
