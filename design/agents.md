# How the agents were designed

**Goal:** when the fraud model holds a transaction, explain why to a person, help them check it against written policy, and let them decide. The AI never blocks or releases anything by itself.

There are two LangGraph graphs: a **review graph** that runs once per held transaction, and a **chat graph** for the follow-up conversation. Both live in `apps/endpoints/v1/agent/`.

## The rules the design follows

1. **Facts come from code, not the model.** Distances, ratios, counts and the recommended action are computed in Python. The language model only writes the explanation and the chat replies, so a wrong sentence can't change the facts or the recommendation.
2. **A person decides.** Every action is a decision card in the chat that someone has to press. Nothing happens until they do.
3. **Policy is cited, not remembered.** The agent searches six written guideline documents and shows which sections it used.
4. **Personal data never reaches the model.** The model reads a short transaction description: no name, street, date of birth, job, card number or gender. The merchant names' `fraud_` prefix, which gave away the label in the source data, is stripped.
5. **Small and local.** The agent runs on the same small model as the fraud scorer (Qwen2.5-0.5B). The LoRA adapter is switched on for scoring and off for writing, so one model does both jobs.

## Where the agents sit

```
Faker stream ─> card history features ─> transaction text ─> fraud score (adapter on)
                                                                   │
                                     below 0.55: approved          │ 0.55 or more: held
                                                                   v
                     review graph ─> review message + decision card in the chat
                                                                   │
                     person reads, asks (chat graph), presses an option
                                                                   v
                     release / request verification / block ─> event line in the chat
```

## The review graph

```
START ─> gather_facts ─> find_guidelines ─┬─ strong ─> recommend_block ──┐
                                          └─ weak ───> recommend_verify ─┴─> explain ─> ask_for_decision ─> END
```

| Node | What it does | Code or model |
|---|---|---|
| `gather_facts` | Turns the record into short factual sentences (rules below). | code |
| `find_guidelines` | Searches the guideline sections with the facts plus the category, top 3. | code (TF-IDF) |
| `strength` (the branch) | **Strong** when the risk is 0.9 or more and there are at least 3 facts; otherwise **weak**. | code |
| `recommend_block` | "Block the card and re-verify the customer's identity (KYC) before any new transaction." | code |
| `recommend_verify` | "Ask the customer to confirm this transaction, and release it if they do." | code |
| `explain` | Writes 3 to 5 sentences explaining the hold, from the facts and guideline excerpts only. | **model** (adapter off) |
| `ask_for_decision` | Builds the decision card: recommended action first, then the others. | code |

Facts and when they appear:

| Fact | Appears when |
|---|---|
| "The fraud model gave 0.97; transactions at or above 0.55 are held." | always |
| "The amount $829.19 is 15.9x the card's 30-day mean ($52.10)." | the amount is 3× the card's 30-day mean or more |
| "It happened at night, at 23:00 hours." | 22:00 to 03:59 |
| "Category shopping_net is high-risk: 1.6% of its transactions were fraud." | category fraud rate 1% or more (from training labels) |
| "The card made 3 transactions in the hour before." | 2 or more in the previous hour |
| "A small amount on a busy card can be a card-testing charge." | under $25 with 3 or more transactions in 24 hours |

The review prompt tells the model it is a fraud review assistant at a card issuer. It gives the model:
- the transaction text;
- the facts;
- the guideline excerpts;
- the recommended next step.

It asks for 3 to 5 sentences, says to use only those inputs and not to invent numbers, and to end with the recommended step. The prompt also states that the AI never blocks a card; a person decides.

## The chat graph

```
START ─> retrieve ─> respond ─┬─ asked for an action on an open case ─> offer_card ─> END
                              └─ otherwise ─────────────────────────────────────────> END
```

| Node | What it does |
|---|---|
| `retrieve` | Searches the guidelines with the question plus the category, top 2. |
| `respond` | The model answers in at most 5 short sentences. It sees the transaction, what the fraud model decided (why it was held, or that it went through below the hold line), the guideline excerpts and the last 6 chat messages. It names the guideline it follows, says which button to press when asked to act, and never asks for a card number, PIN or CVV. |
| `offer_card` | When the person asks about an action on an open case, for example "should I block the card?", it attaches a card with that action and "Not now". |

- **Memory:** LangGraph's `InMemorySaver`, with one conversation thread per transaction.
- **Which transactions:** chat works for approved transactions too, so a reviewer can ask why something went through. Decision cards appear only while a case is open.

## Decision cards: the human in the loop

A decision card is a message from the agent with buttons (`apps/endpoints/v1/agent/cards.py`). There are three kinds:

| Card | When | Options |
|---|---|---|
| Review card | ends every review | the recommended action first, then the other two (block, request verification, release) |
| Action card | the person asks about an action in chat | that action, or "Not now" |
| Verification card | after "Request verification" | "Customer confirmed: release" or "Customer denied: block card" |

Pressing a button calls `POST /api/v1/transactions/{id}/chat/{index}/answer`. The server checks the request:

| Request | Response |
|---|---|
| The chat position isn't a card | 404 |
| The card was already answered | 409 |
| The option isn't on the card | 422 |
| A decision on a case that isn't open (dismissing is still allowed) | 409 |

- **A decision:** sets the status, writes the decision with its note, closes every other open card ("Closed: a decision was made"), and adds an event line to the chat, for example "You blocked the card."
- **Always a way to decide:** the review screen also shows a **Decide** bar for any open case, so there is always a place to press even if a card was dismissed.

Detecting "asked about an action" is done with keywords, not by the model:
- release: "release", "unblock", "let it through", "allow it", "approve it";
- verification: "verify", "verification", "otp", "contact the customer";
- block: "block", "freeze", "decline".

The 0.5B model can't be trusted to choose actions reliably, so code makes that call.

## The guidelines (knowledge base)

Six fictional policy documents in `apps/kb/guidelines/`, split into their `##` sections and searched with TF-IDF and cosine similarity (`kb.py`):

| Document | Covers |
|---|---|
| High-Risk Fraud Patterns | night-time spend, amounts far above normal, high-risk categories, velocity and bursts, card testing, signals that lower risk |
| Hold Review and Resolution | how a hold works, the AI recommends and a person decides, review time limits, release, block, request verification, escalation, case notes |
| Confirming a Held Transaction with the Customer | steps, response time limits, accepted and rejected evidence, outcomes |
| KYC and Identity Re-verification | when to re-verify, methods in order (OTP, app confirmation, call-back, documents), pass and fail rules |
| Customer Communication for Held Transactions | what the customer is told, wording to use and avoid, templates, disputes, chargebacks |
| False Positives: Releasing Legitimate Activity | travel, holiday shopping, planned large purchases, new merchants, regular night-time spenders, a fast release checklist |

TF-IDF was chosen over embeddings because six short documents don't need an embedding model or a vector store. It's fast, runs anywhere, and its matches are easy to explain.

## What the reviewer sees

The review screen (`apps/static/public/`):
- a live, searchable, sortable table;
- a risk strip in the header showing the recent stream;
- a chat panel for the selected transaction, showing:
  - the review message, with "Why it was held";
  - the facts computed in code, the cited guidelines and the exact text the model read;
  - the decision card and the chat.

Every note is labelled "Written by a small AI model. Check it against the facts below."

## How well it works

Notebook 4 checked review notes on 12 held cases for two failure types: invented numbers, and calling something "high-risk" without a fact saying so. The table shows the share of notes with each.

| Writer | Prompt | Invented numbers | Unsupported "high-risk" |
|---|---|---|---|
| Qwen2.5-0.5B | the app's prompt | 0% | 50% |
| Qwen2.5-0.5B | stricter prompt | 25% | 0% |
| Qwen2.5-1.5B | the app's prompt | 0% | 17% |
| Qwen2.5-1.5B | stricter prompt | 0% | 42% |

Twelve cases is a small sample, so these are directions, not precise rates. The app keeps the 0.5B model with the prompt that invented no numbers, and shows the code-computed facts next to every note. Writing notes with the 1.5B model is the clearest improvement.

## How it's tested

| What | Where |
|---|---|
| Facts, strong and weak recommendations, guideline search, chat memory, cards in chat, prompts for held and approved transactions | `tests/apps/test_agent.py` |
| Card building and keyword detection | `tests/apps/test_cards.py` |
| Answering cards, dismissing, follow-up verification card, closing open cards, API status codes | `tests/apps/test_transactions.py` |
| The whole flow with real clicks: review card, follow-up question, dismiss, verify, block, chat on an approved transaction | `e2e/browser_check.py` |

The tests swap in a fake model, so they're fast and repeatable. The real model is exercised by `make golden` and the browser check.

## Known limits

- **The 0.5B model invents details in its notes and replies,** for example "held for 2 minutes". The facts beside each note are the source of truth.
- **Action cards come from keywords,** not from the model understanding the request.
- **The chat's memory is in-process.** After a restart the screen still shows the old chat, from DynamoDB in Kubernetes mode, but the agent doesn't remember it.
- **One model, one lock.** Scoring, notes and chat take turns, so a long chat reply delays scoring.
