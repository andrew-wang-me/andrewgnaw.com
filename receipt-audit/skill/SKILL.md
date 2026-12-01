---
name: receipt-audit
description: Audits credit card charges against receipt photos and e-receipts to catch fraud, duplicate charges and wrong tips. Use when someone wants to check their card transactions, verify receipts or tips, or run a regular fraud check.
---

# Receipt Audit

Check the user's recent credit card charges against their receipts and tell them which charges need a look: tips entered wrong, amounts that don't match, possible duplicates, and charges that could be fraud. Matching is done by scripts/match.py so the results are consistent; your job is to gather the inputs, run it, sanity-check what it finds, and report.

This skill only reads. Never change amounts, categories or anything else in the user's accounts, never contact a card issuer or dispute a charge, and never send, label or delete email. If something looks like fraud, tell the user and suggest they call the number on the back of the card.

## 1. Agree on the scope

Ask, or take from the conversation:
- Which cards to audit. Never ask for card numbers or logins; names or last four digits are enough.
- The window. Default to the last 30 days, which overlaps the previous run if they audit every two weeks.
- Where their receipts are: photos they attach, a folder of receipt photos on their computer, and whether they get e-receipts by email.

## 2. Get the charges

Use the first source that works:
1. A finance connector such as Monarch, Personal Finance in Claude, or a bank or card account. Pull every transaction in the window for the chosen cards.
2. A CSV export from the bank or card website that the user uploads.

Write them to transactions.json as a list of objects with id, date (YYYY-MM-DD), merchant, amount and account. Charges are positive amounts; leave refunds and payments negative (the script skips them). If you can, also pull the 6 months before the window into history.json in the same format; it lets the script tell familiar merchants and recurring charges from new ones.

## 3. Read the receipts

Photos: look at each receipt image yourself and record the merchant, the date, the subtotal before tip, the tip and the final total. On restaurant receipts the tip and total are often handwritten: use what the customer wrote. If a photo is blurry or cut off, record what you can and mention it in the report rather than guessing a number.

E-receipts: if an email connector is available, search the window for receipts and order confirmations, starting with the merchants of charges that have no photo (search the merchant name with words like receipt, order or payment). Record the same fields with source "email".

Write all of them to receipts.json as a list of objects with source ("photo" or "email"), file (the photo name or email subject), merchant, date, subtotal, tip and total.

## 4. Run the matcher

python3 scripts/match.py transactions.json receipts.json --history history.json --out results.json --report report.md

Leave out --history if you have no earlier charges. The script matches each receipt to a charge from a similar merchant within 5 days, then marks every charge as one of:
- verified: the charge equals the receipt total
- mismatch: a receipt exists but the amount differs, usually a tip entered wrong or not yet added
- flag: a possible duplicate, a tiny charge from an unfamiliar merchant, a first-time merchant with no receipt, or an amount far above that merchant's usual
- recurring: a familiar merchant at a familiar amount
- no_receipt: nothing to compare against, nothing suspicious

## 5. Check the results

Read results.json before reporting. Drop a flag only when you can see it's harmless (for example a merchant the user already told you about, or a pre-tip amount on a charge that is still pending). If a charge appears twice because a restaurant pre-authorized and then settled it, say so rather than calling it a duplicate. Ask the user about anything you can't explain.

## 6. Report

Lead with how many charges need their attention. Then list each one with date, merchant, amount, card and why, showing receipt total against charged amount for tip problems. Then give one line each for verified, recurring and no-receipt counts, and list receipts that matched no charge. If the user has a place for reports (a folder or document), save report.md there.

## 7. Optional: tag the results

If the finance app supports tags and the user agrees, tag matched charges with a tag such as "Receipt verified" and charges that need attention with "Audit flag", adding the reason as a note. Create the tags only after they say yes. Add tags and notes only.

## 8. Make it regular

If the user wants this on a schedule and you can create scheduled tasks, offer to run it every two weeks with the same scope, and to send just the summary when nothing needs attention.
