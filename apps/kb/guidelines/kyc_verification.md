# KYC and Identity Re-verification

_Fictional guideline for a demo. Not real bank policy._

## When to re-verify identity (KYC)
Re-verify the customer's identity (KYC) before you act on their answer about a held transaction when any of these apply:
- The customer's phone number, email or address changed in the last 30 days.
- The held amount is $1,000 or more, or more than 10 times the card's 30-day average spend.
- The customer asks to release a held transaction or to unblock a blocked card.
- The answer comes from a new device, or from a phone number or email not on file.
- An earlier OTP or secure-app check on this case failed.

## Identity verification methods, in order
Use the lightest method that fits the case. Step up to the next one if it fails or the risk is high.
1. OTP sent to the registered phone number on file.
2. Confirmation in the secure app on the customer's registered device.
3. Call-back to the phone number on file.
4. Document check, only for high-value cases.
Never verify identity through a channel the customer opened from an unknown number or email.

## OTP to the registered phone
- Send a 6-digit one-time passcode (OTP) by SMS to the phone number on file, never to a number the customer gives you during the contact.
- The OTP is valid for 10 minutes.
- The customer enters the OTP in the secure app or on the verification page. Staff never ask the customer to read an OTP aloud.
- Allow 3 attempts. After 3 wrong entries the OTP check has failed.
- You may resend the OTP once. If the second OTP also expires, step up to a call-back.

## Secure-app confirmation
- The system sends a push request to the secure app on the customer's registered device.
- The request shows the merchant, amount, date and time, and the last 4 digits of the card.
- The customer logs in with their app passcode or biometrics, then taps "Yes, this was me" or "No, not me".
- The request stays open for the 24-hour response window (see transaction_verification.md).
- A confirmation from a device registered in the last 7 days does not verify identity on its own. Add an OTP or a call-back.

## Call-back to the number on file
- Call the phone number on file. Never call a number given in an email, a chat or an inbound call.
- Confirm the customer's full name, date of birth and the amount of one recent transaction they made.
- Then read out the held transaction: merchant, amount, date and time. Ask whether they made it.
- Make 2 attempts at least 30 minutes apart. If neither call is answered, the call-back is inconclusive, not failed.
- Do not leave transaction details on voicemail. Ask the customer to call the number on the back of their card.

## Document check for high-value cases
- Use a document check when the held amount is $2,500 or more, or when the customer failed the OTP or call-back and still wants the transaction released.
- The customer uploads a government photo ID and a live selfie in the secure app. Never accept documents by email or chat.
- The name and date of birth on the ID must match the account, and the selfie must match the ID photo.
- The customer has the same 24-hour window to upload. The transaction stays on hold until then.
- Record the document check result in the case note.

## What counts as passed
Identity is verified (passed) when one of these is true:
- The correct OTP was entered within 10 minutes and within 3 attempts.
- The customer confirmed in the secure app on a device registered more than 7 days ago.
- The customer answered a call-back on the number on file and the identity questions matched.
For high-value cases ($2,500 or more), the document check must also match. Record the method and the time in the case note.

## What counts as failed or inconclusive
- Failed: 3 wrong OTP entries, identity answers that do not match on a call-back, or a document check mismatch.
- Failed: the person asks to change the phone number or email during the same contact, before passing verification.
- Inconclusive: the OTP expired twice, or 2 call-back attempts were not answered.
- After a failed identity check, do not release the held transaction. Block the card if the case also has a strong risk signal; otherwise escalate to the fraud team.
- After an inconclusive check, keep the transaction on hold until the 24-hour response window ends.
- A failed identity check is not proof of fraud. Record it and follow hold_and_resolution.md.

## What never to do
- Never ask for the full card number, the PIN or the CVV. You may ask for the last 4 digits only.
- Never ask for online banking passwords or app passcodes.
- Never ask the customer to read out or forward an OTP.
- Never send an OTP or a verification link to a phone number or email that is not on file.
- Never change contact details and release a held transaction in the same contact.
- Never accept identity confirmation from a third party, including family members. Only the cardholder can verify.
