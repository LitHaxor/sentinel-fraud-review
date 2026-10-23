# False Positives: Releasing Legitimate Activity

_Fictional guideline for a demo. Not real bank policy._

## Why legitimate transactions get held
- Fraud is only about 0.5% of card transactions, so many held transactions are legitimate.
- The model flags patterns that fraud shares with normal life: night spend, large amounts, online shopping and new merchants.
- A quick, correct release matters. Long holds cause failed purchases and complaints.
- Fast release is only for cases with no strong signal: 5 or more transactions in 1 hour, an amount above 10 times the 30-day average spend, or a card testing pattern.

## Travel
- Signs: transactions in a new city or country, spend in the travel category such as flights and hotels, and night spend caused by a time zone change.
- Small travel charges of $8 to $25 at unknown merchants can be card testing, not a trip. Check high_risk_patterns.md.
- Check: a travel note on the card, earlier travel bookings on the card, or confirmation from the customer.
- Release when the customer confirms or a travel note covers the dates and place.
- After release, add a travel note for the trip dates plus 3 days, covering the destination.

## Holiday shopping in December
- In December many customers spend more, shop online (shopping_net) and shop late in the evening.
- Amounts of 5 to 10 times the 30-day average can be normal for gifts.
- Check: has the card used this retailer before, and is the spend in line with the card's spend last December?
- Release a hold with one moderate signal at a known retailer without a verification request.
- Still request verification for amounts above 10 times the average or for 5 or more transactions in 1 hour. These stay strong signals in December.
- After release, add a holiday note that expires on January 5.

## Large planned purchase
- Examples: electronics, furniture, a holiday booking, a deposit.
- Signs: one large transaction at a well-known merchant, in the daytime, with no small purchases before it.
- Check: did the customer tell us in advance or confirm in the app? Is there no card testing in the last 24 hours?
- Release on customer confirmation with a passed identity check. For $2,500 or more, complete the document check first (see kyc_verification.md).
- After release, add a planned purchase note for that merchant, for amounts up to 10% above the confirmed amount, for 7 days. A second or split payment is then not held again.

## New merchant
- Signs: the first purchase at a merchant, often online (shopping_net or misc_net).
- A new merchant alone is never a reason to block a card.
- Check: is the amount close to the card's normal, and is it daytime? Are there other new merchants in the last hour (velocity)?
- Release when the amount is under 5 times the 30-day average and there is no other signal.
- After release, add a new merchant note for 90 days.

## Regular night-time spenders
- Some customers, such as night-shift workers, spend regularly between 22:00 and 03:59.
- Check: the card has night transactions on several days in the last 90 days, at similar merchants and amounts.
- Release night spend that matches this history when there is no other signal.
- After release, add a night spend note for 90 days, so night transactions in the same categories are not held again.

## Fast release checklist
1. Confirm there is no strong signal: fewer than 5 transactions in 1 hour, an amount at or below 10 times the 30-day average, and no small-then-large card testing pattern.
2. Find the legitimate reason: travel, December shopping, a planned purchase, a new merchant, or night spend history.
3. Request verification from the customer if the reason is not already on file.
4. Release the held transaction.
5. Add a false positive note and record it in the case note.

## Adding a false positive note
- A false positive note marks a pattern as expected for this card, so the same pattern is not held again.
- Every note has a type (travel, holiday, planned purchase, new merchant, night spend), a scope (place, merchant, category or amount) and an expiry date.
- Expiry: travel lasts the trip dates plus 3 days; holiday lasts until January 5; planned purchase lasts 7 days; new merchant and night spend last 90 days.
- Add a note only after a customer confirmation or when the card's history is clear. Never add one on a merchant's request.
- Record the note, its scope and its expiry in the case note.

## What a false positive note never covers
- 5 or more transactions in 1 hour (velocity).
- Amounts above 10 times the 30-day average, except a planned purchase note for that exact merchant and amount.
- Card testing: small purchases of $8 to $25 followed by large ones.
- Any transaction after the customer's contact details changed in the last 30 days.
These still go on hold, and a person must review them.
