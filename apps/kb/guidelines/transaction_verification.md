# Confirming a Held Transaction with the Customer

_Fictional guideline for a demo. Not real bank policy._

## Purpose of transaction verification
- Use this guideline to confirm one held transaction with the cardholder: did they make it or not.
- The system puts flagged transactions on HOLD. It never blocks a card by itself.
- An admin reviews the case and decides: release, block the card, request verification, or escalate.
- This file covers the request verification path from start to finish.

## Before you contact the customer
- Read the hold: amount, merchant, category, time, and the reasons the model flagged it.
- Compare the amount with the card's 30-day average spend.
- Check the card's other transactions in the last 72 hours for a burst, high velocity or a card testing pattern.
- Check whether contact details changed in the last 30 days. If they did, identity re-verification (KYC) is required first (see kyc_verification.md).
- If the case has 2 or more strong signals, block the card instead of asking (see high_risk_patterns.md).

## Steps to request verification
1. Choose "Request verification" on the held transaction.
2. The system sends a secure-app push and an SMS to the registered phone. Both show the merchant, amount, date and time, and the card's last 4 digits.
3. The customer answers "Yes, this was me" or "No, not me" in the secure app, or on the verification page, where a fresh OTP is sent to the registered phone.
4. The answer appears on the case. The admin then makes the final decision.
5. If there is no answer after 12 hours, the system sends one reminder.

## Response time limits
- The customer has 24 hours from the first request to respond.
- The transaction stays on hold for the whole 24-hour window. Do not release it early because the merchant is waiting.
- One reminder goes out at 12 hours.
- For a priority hold, also try a call-back to the number on file within 30 minutes of the request.
- When the 24-hour window ends with no answer, the case returns to the admin queue as "verification expired".

## Accepted evidence
These count as the cardholder confirming or denying the held transaction:
- An answer in the secure app from the registered device.
- An answer on the verification page submitted with a valid OTP sent to the phone number on file.
- A verbal answer on a call-back to the number on file, after the identity questions match.
For amounts of $1,000 or more, or above 10 times the 30-day average, the customer may also send a merchant order confirmation, invoice or booking that matches the amount and date. Upload it through the secure app and attach it to the case.

## Evidence that is not accepted
- Replies from an email address or phone number that is not on file.
- Confirmation from anyone other than the cardholder, including family members.
- A merchant calling to ask us to release the transaction.
- Screenshots of a receipt sent without an identity check.
- A "yes" on an inbound call that was not verified with an OTP or call-back.

## Outcome when the customer says yes
- Identity check passed and no other strong signal: release the held transaction.
- Contact details changed in the last 30 days, or the answer came from a new device: complete a call-back to the number on file first, then release.
- Amount of $2,500 or more: complete the document check first (see kyc_verification.md), then release.
- If the pattern will repeat, such as travel or a planned purchase, add a false positive note (see false_positives.md).
- Record "customer confirmed", the verification method and the time in the case note.

## Outcome when the customer says no
- Block the card at once. Do not wait for more checks.
- Review every transaction on the card in the last 72 hours. A compromised card is usually hit in a burst of about 10 transactions over 1 to 3 days.
- Mark each transaction the customer does not recognize for dispute and chargeback.
- Tell the customer a replacement card is on its way and how the dispute works (see customer_communication.md).
- Escalate to the fraud team if the total unrecognized amount is above $2,000.

## Outcome when the customer is unsure
- Give the merchant's full billing name, city and the exact time. A billing name that differs from the store name causes many "unsure" answers.
- Ask whether a family member, a saved card on a website or a subscription could explain it.
- If the customer now recognizes the transaction, treat it as a "yes".
- If they still do not recognize it, treat it as a "no" and block the card.

## Outcome when there is no response
- After 24 hours with no answer, the admin declines the held transaction. The customer can retry the purchase after verifying.
- Block the card instead if the case has a strong signal: 5 or more transactions in 1 hour, an amount above 10 times the 30-day average, or a card testing pattern.
- Otherwise the card stays active.
- Record "no response, 24-hour window expired" in the case note.
