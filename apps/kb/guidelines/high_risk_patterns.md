# High-Risk Fraud Patterns

_Fictional guideline for a demo. Not real bank policy._

## How to read risk signals
- Fraud is rare: about 0.5% of all card transactions, or 1 in 200.
- One signal alone usually belongs to a legitimate customer. Look for signals that stack.
- Strong signals: 5 or more transactions in 1 hour (velocity), an amount above 10 times the card's 30-day average spend, or a card testing pattern (small then large).
- Moderate signals: night-time spend (22:00 to 03:59), an amount above 5 times the 30-day average, or a high-risk category.
- One moderate signal: request verification, or release if the card's history explains it.
- Two or more moderate signals, or one strong signal: request verification as a priority hold.
- Two or more strong signals: block the card, then contact the customer.

## Night-time spend (22:00 to 03:59)
- Most fraud happens at night. About 2.6% of transactions between 22:00 and 23:59 are fraud, and about 1.3% between 00:00 and 03:59.
- During the rest of the day (04:00 to 21:59) the fraud rate is about 0.1%.
- Check: does this card normally spend at night? Look at the last 90 days.
- Check the category and amount. Night plus a high-risk category or a large amount is far riskier than night alone.
- Action: night spend that matches the card's history, with no other signal, can be released.
- Action: night spend with no night history means request verification. Night plus another signal means a priority hold.

## Amount far above the card's normal
- Compare the held amount with the card's 30-day average spend per transaction.
- Above 5 times the average, about 10% of transactions are fraud. Above 10 times, about 16%.
- Large fraud amounts are usually $250 to $1,000 or more, mostly in shopping and grocery categories.
- Check for a known reason, such as a planned purchase, travel or December holiday shopping (see false_positives.md).
- Action: above 5 times, request verification. Above 10 times, treat as a strong signal and a priority hold.
- For $2,500 or more, require a document check before release (see kyc_verification.md).

## High-risk categories (online shopping, misc_net, grocery_pos)
- shopping_net (online shopping) has the highest fraud rate, about 1.6%.
- misc_net (other online merchants) and grocery_pos (in-store grocery) come next, about 1.3% each.
- health_fitness and home have the lowest rate, about 0.15%.
- Check: has the card bought from this merchant before? Is the amount far above normal? Is it at night?
- Action: a high-risk category alone is a moderate signal. With night-time spend or an amount above 5 times normal, request verification as a priority hold.

## Velocity and bursts
- Velocity: 5 or more transactions on one card within 1 hour. About 21% of these are fraud.
- Burst: a compromised card is usually hit once, in a burst of about 10 fraudulent transactions over 1 to 3 days.
- Check: count the card's transactions in the last hour and in the last 72 hours. Look for many new merchants, many categories, or repeated amounts.
- Check whether earlier transactions in the burst were already released. They may need a dispute and chargeback.
- Action: 5 or more in 1 hour is a strong signal. Hold, request verification as a priority hold, and block the card if any other strong signal is present.
- Once one transaction in a burst is confirmed as fraud, block the card and review the whole 72-hour window.

## Card testing: small amounts followed by large ones
- Fraudsters often test a stolen card with small purchases of $8 to $25, then make large purchases.
- Small test purchases cluster in gas_transport, misc_pos, grocery_net and travel.
- The large follow-up purchases are usually $250 to $1,000 or more in shopping and grocery categories, such as shopping_net and grocery_pos.
- Check: in the last 24 hours, were there small purchases at merchants the card never used before, followed by a large one?
- Action: this pattern is a strong signal. Hold the large transaction and request verification as a priority hold. Do not release on a "yes" from an unverified channel.
- If the customer does not recognize the small test purchases, block the card and dispute them too.

## Signals that lower risk
- The card has made the same kind of purchase at the same merchant before.
- The category is low risk, such as health_fitness or home (about 0.15% fraud).
- The transaction is in the daytime (04:00 to 21:59), when fraud is about 0.1%.
- A false positive note on the card covers this pattern (see false_positives.md).
- Lower-risk signals never cancel a strong signal. 5 or more transactions in 1 hour still needs review.
