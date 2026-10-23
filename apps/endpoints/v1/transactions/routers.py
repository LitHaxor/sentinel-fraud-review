from fastapi import APIRouter, HTTPException

from apps.core import state
from apps.endpoints.v1.transactions import service
from apps.endpoints.v1.transactions.schemas import ChatIn, ChatOut, DecisionIn, TransactionIn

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
    if record["status"] == "approved":
        raise HTTPException(status_code=409, detail="only held transactions have a review chat")
    return await service.chat(record, body.message)
