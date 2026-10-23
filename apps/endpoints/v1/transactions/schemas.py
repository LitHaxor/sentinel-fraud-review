from typing import Literal

from pydantic import BaseModel, Field


class TransactionIn(BaseModel):
    txn_id: str
    time: str
    card_id: str
    merchant: str
    category: str
    amount: float = Field(gt=0)
    age: int
    city_pop: int
    injected_fraud: bool | None = None


class DecisionIn(BaseModel):
    action: Literal["release", "block", "request_verification"]
    note: str = ""


class AnswerIn(BaseModel):
    action: Literal["release", "block", "request_verification", "dismiss"]
    note: str = ""


class ChatIn(BaseModel):
    message: str = Field(min_length=1)


class GuidelineOut(BaseModel):
    doc: str
    doc_title: str
    title: str
    text: str
    score: float


class CardOption(BaseModel):
    action: str
    label: str
    recommended: bool


class Card(BaseModel):
    question: str
    options: list[CardOption]


class ChatOut(BaseModel):
    reply: str
    guidelines: list[GuidelineOut]
    card: Card | None = None
