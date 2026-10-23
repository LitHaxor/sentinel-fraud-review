# Hold Review and Resolution

_Fictional guideline for a demo. Not real bank policy._

## How a hold works
- The model flags suspicious card transactions and the system places them on HOLD.
- The system never blocks a card by itself. Only an admin can block a card.
- A held transaction is not paid to the merchant until an admin releases it.
- Each hold opens a case. The admin chooses one action: release, block card, request verification, or escalate to the fraud team.

## The AI recommends, a person decides
- The AI assistant summarizes the case, cites these guidelines and recommends an action.
- The admin makes every final decision. The assistant cannot release, block or escalate anything.
- If you disagree with the recommendation, follow the guidelines and your judgement, and write down why in the case note.
- Check the facts yourself (amount, time, category, velocity, history) before you copy anything from the assistant into the case note.

## Review SLAs
- Review every hold within 2 hours of it being placed, 24 hours a day, including nights and weekends.
- Review priority holds within 30 minutes. A hold is priority if it has one strong signal or two or more moderate signals (see high_risk_patterns.md).
- Strong signals: 5 or more transactions in 1 hour, an amount above 10 times the 30-day average spend, or a card testing pattern.
- If a hold is about to miss its SLA, tell the shift lead.
- After a verification request, the customer's 24-hour response time does not count against the review SLA.
- Escalated cases: the fraud team responds within 1 hour and decides within 4 hours.

## Release
Release (approve) the held transaction when:
- The customer confirmed it and passed an identity check (OTP, secure app or call-back).
- Or the card's history clearly explains the flag, such as regular night spend, a travel note or a repeat merchant, and there is no strong signal.
Never release on a merchant's request or on a reply from a contact not on file. After release, add a false positive note if the pattern will repeat (see false_positives.md).

## Block card
Block the card when:
- The customer says "No, not me" to any transaction.
- The case has 2 or more strong signals, even before the customer answers.
- Identity verification failed and the case has a strong signal.
- The 24-hour response window expired and the case has a strong signal.
After you block: order a replacement card, review the last 72 hours of transactions, and mark unrecognized ones for chargeback. Unblocking needs a passed identity check (see kyc_verification.md).

## Request verification
- Use it when the case has a moderate or strong signal and the card's history does not explain it.
- The customer gets a secure-app push and an SMS and has 24 hours to respond (see transaction_verification.md).
- The transaction stays on hold while you wait.
- "Yes" with a passed identity check: release. "No": block the card.
- No response after 24 hours: decline the held transaction and keep the card active. If the case has a strong signal, block the card instead.

## Escalate to the fraud team
Escalate when any of these apply:
- The total unrecognized amount on the card in the last 72 hours is above $2,000.
- A single held transaction is $5,000 or more.
- 3 or more cards have flagged transactions at the same merchant within 24 hours, which may mean a merchant compromise.
- Identity verification failed with no strong signal, or the evidence conflicts.
- Contact details changed in the last 30 days and a transaction of $1,000 or more followed.
The transaction stays on hold while the case is escalated.

## What to record in the case note
- The action taken: release, block card, request verification, escalate, or decline after no response.
- The signals: amount and its ratio to the 30-day average, time of day, category, and the number of transactions in the last hour.
- The customer's answer, the verification method (OTP, secure app, call-back, document) and the time.
- The guideline sections you relied on, and the AI recommendation with your reason if you did not follow it.
- Any false positive note you added and its expiry date.
- Your admin ID and the decision time.

## Changing a decision
- A released transaction cannot be held again. If it later turns out to be fraud, block the card and raise a chargeback.
- If a card was blocked by mistake, unblock it only after the cardholder passes identity verification and confirms the transactions.
- Record every change and its reason in the case note.
