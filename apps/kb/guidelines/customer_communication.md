# Customer Communication for Held Transactions

_Fictional guideline for a demo. Not real bank policy._

## What the customer is told during a hold
- Tell the customer the payment is on hold, not declined, and that their card is not blocked.
- Tell them what we need: confirmation of whether they made the transaction.
- Tell them how: in the secure app, or on the verification page with an OTP sent to their registered phone.
- Tell them the time limit: 24 hours. After that the held payment is declined and they can try the purchase again.
- Say the payment looked unusual for their card. Do not share the model score or the exact reasons it was flagged.

## Wording to use
- "We've paused a payment on your card to check it was you."
- "Please confirm in the app whether you made this payment: [merchant], [amount], [date and time]."
- "Your card is not blocked."
- "If you don't recognize this payment, tap 'No, not me' and we'll block the card and send you a new one."
- "We will never ask for your full card number, PIN, CVV, OTP or passwords."
- Use short sentences, the exact merchant name and the exact amount.

## Wording to avoid
- "Your card has been flagged for fraud" or "suspicious activity on your account". This alarms or blames the customer.
- "Our AI decided...". The AI only recommends; a person reviews every hold.
- Thresholds or rules, such as "anything over 5 times your average is held". Fraudsters can use them.
- Promises we cannot keep, such as "the money will be back today".
- Any request for the full card number, PIN, CVV or OTP, in any message or call.
- Links to anything other than the secure app or the official verification page.

## Message templates
- Verification request: "We paused a payment of [amount] at [merchant] on [date, time] on your card ending [last 4]. Was this you? Please answer in the app within 24 hours."
- Released: "Thanks for confirming. Your payment of [amount] at [merchant] has been approved."
- Card blocked: "We've blocked your card ending [last 4] to protect you. A new card is on its way. We'll contact you about any payments you didn't make."
- No response: "We didn't hear back, so the payment of [amount] at [merchant] was declined. Your card still works and you can try the purchase again."

## When a customer calls about a held transaction
- Verify identity before you discuss any transaction details: OTP to the phone on file, or a call-back (see kyc_verification.md).
- Do not confirm the merchant or amount to an unverified caller.
- Once verified, take their answer, record it in the case note, then release or block.
- If the customer is upset about the delay, explain that the hold protects them and that most holds are reviewed within 2 hours.

## Disputes: the customer did not make a transaction
- This applies when a transaction was already released or paid and the customer says it was not them.
- Verify identity first, then block the card and order a replacement.
- Review the last 72 hours on the card. Fraud usually comes in a burst of about 10 transactions over 1 to 3 days.
- Go through every unrecognized transaction with the customer and open one dispute that covers them all.
- Escalate to the fraud team if the unrecognized total is above $2,000.

## Merchant disputes and refunds
- If the customer made the purchase but has a problem (item not received, wrong amount, refund not received), it is a merchant dispute, not fraud. Do not block the card.
- Ask the customer to contact the merchant first and request a refund.
- If the refund has not arrived 15 days after the customer asked the merchant, open a merchant dispute.
- Never file a fraud chargeback for a transaction the customer confirmed as theirs.

## Chargebacks
- A chargeback reverses a card transaction through the card network after a dispute.
- File a fraud chargeback for each unrecognized transaction once the card is blocked.
- The customer must report the transaction within 120 days of the transaction date.
- Give a provisional credit within 10 business days while the chargeback is reviewed.
- Tell the customer the final outcome can take up to 60 days.
- Record the chargeback reference in the case note.
