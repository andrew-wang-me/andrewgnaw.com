#!/usr/bin/env python3
"""Match credit card charges to receipts and flag the ones that need a look.

Usage:
  python3 match.py transactions.json receipts.json [--history history.json]
                   [--out results.json] [--report report.md]

transactions.json: list of charges in the audit window, each
  {"id": "...", "date": "YYYY-MM-DD", "merchant": "...", "amount": 42.18, "account": "..."}
  amount is positive for a charge; refunds and credits (negative) are skipped.
receipts.json: list of receipts, each
  {"source": "photo" or "email", "file": "...", "merchant": "...", "date": "YYYY-MM-DD",
   "subtotal": 35.10, "tip": 7.08, "total": 42.18}
  total is the final amount the customer agreed to, including any handwritten tip.
  If total is missing it is subtotal + tip.
history.json (optional): earlier charges in the same format as transactions, used to
  tell familiar merchants and recurring charges from new ones.
"""
import argparse
import datetime as dt
import json
import statistics

NL = chr(10)
NOISE = {"sq", "tst", "sp", "pp", "py", "aplpay", "apple", "pay", "paypal", "toast", "clover",
         "inc", "llc", "ltd", "co", "corp", "the", "and", "of", "www", "com", "store", "shop",
         "restaurant", "nyc", "ny", "usa", "us", "pos", "purchase", "debit", "card"}
ATTENTION = ("mismatch", "flag")


def words(name):
    s = "".join(c if c.isalnum() else " " for c in str(name or "").lower())
    return [w for w in s.split() if w not in NOISE and not w.isdigit() and len(w) > 1]


def similarity(a, b):
    A, B = set(words(a)), set(words(b))
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def day(s):
    return dt.date.fromisoformat(str(s)[:10])


def money(x):
    return "$" + format(float(x), ",.2f")


def receipt_total(r):
    if r.get("total") not in (None, ""):
        return round(float(r["total"]), 2)
    sub = float(r.get("subtotal") or 0)
    tip = float(r.get("tip") or 0)
    return round(sub + tip, 2) if sub else None


def match(transactions, receipts, history):
    charges = [t for t in transactions if float(t.get("amount", 0)) > 0]
    for t in charges:
        t["amount"] = round(float(t["amount"]), 2)
    results = {t["id"]: {"transaction": t, "status": None, "reason": "", "receipt": None} for t in charges}
    used = set()
    unmatched_receipts = []

    def candidates(r):
        rd = day(r["date"])
        out = []
        for t in charges:
            if t["id"] in used:
                continue
            gap = (day(t["date"]) - rd).days
            if -1 <= gap <= 5:
                out.append(t)
        return out

    for r in sorted(receipts, key=lambda x: x.get("date", "")):
        total = receipt_total(r)
        if not r.get("date") or total is None:
            unmatched_receipts.append((r, "couldn't read the date or total"))
            continue
        cands = candidates(r)
        exact = [t for t in cands if abs(t["amount"] - total) <= 0.01]
        best = None
        if exact:
            exact.sort(key=lambda t: (-similarity(t["merchant"], r.get("merchant")), abs((day(t["date"]) - day(r["date"])).days)))
            top = exact[0]
            if similarity(top["merchant"], r.get("merchant")) >= 0.34 or len(exact) == 1:
                best = (top, "verified", "Matches the " + r.get("source", "receipt") + " total of " + money(total))
        if not best:
            near = [t for t in cands if similarity(t["merchant"], r.get("merchant")) >= 0.5]
            if near:
                near.sort(key=lambda t: abs(t["amount"] - total))
                top = near[0]
                diff = round(top["amount"] - total, 2)
                sub = r.get("subtotal")
                if sub not in (None, "") and abs(top["amount"] - float(sub)) <= 0.01 and r.get("tip"):
                    why = "Charged " + money(top["amount"]) + ", which is the pre-tip amount; the receipt shows a " + money(r["tip"]) + " tip. It may still be pending."
                else:
                    why = "Charged " + money(top["amount"]) + " but the receipt total is " + money(total) + " (" + ("+" if diff > 0 else "-") + money(abs(diff)) + ")"
                best = (top, "mismatch", why)
        if best:
            t, status, why = best
            used.add(t["id"])
            results[t["id"]].update(status=status, reason=why, receipt=r)
        else:
            unmatched_receipts.append((r, "no charge of " + money(total) + " from a similar merchant within 5 days"))

    hist = [h for h in (history or []) if float(h.get("amount", 0)) > 0]

    def familiar(t):
        return [h for h in hist if similarity(h.get("merchant"), t["merchant"]) >= 0.5]

    for t in charges:
        res = results[t["id"]]
        if res["status"]:
            continue
        twin = [o for o in charges if o["id"] != t["id"] and abs(o["amount"] - t["amount"]) <= 0.01
                and similarity(o["merchant"], t["merchant"]) >= 0.5 and abs((day(o["date"]) - day(t["date"])).days) <= 2]
        seen = familiar(t)
        if twin:
            res.update(status="flag", reason="Possible duplicate: same merchant and amount within 2 days")
        elif not seen and t["amount"] < 2:
            res.update(status="flag", reason="Tiny charge from an unfamiliar merchant; card testers often start this way")
        elif not seen and hist:
            res.update(status="flag", reason="First charge from this merchant and no receipt found")
        elif seen and any(abs(float(h["amount"]) - t["amount"]) <= max(1.0, 0.1 * t["amount"]) for h in seen):
            res.update(status="recurring", reason="Same merchant and similar amount as before")
        elif seen and len(seen) >= 2 and t["amount"] > 3 * statistics.median(float(h["amount"]) for h in seen):
            res.update(status="flag", reason="Much higher than usual for this merchant (usually about " + money(statistics.median(float(h["amount"]) for h in seen)) + ")")
        else:
            res.update(status="no_receipt", reason="No receipt found")
    return list(results.values()), unmatched_receipts


def row(res):
    t = res["transaction"]
    return "| " + " | ".join([t["date"], str(t["merchant"]).replace("|", "/"), money(t["amount"]), str(t.get("account", "")).replace("|", "/"), res["reason"].replace("|", "/")]) + " |"


def report(results, unmatched, start, end):
    att = [r for r in results if r["status"] in ATTENTION]
    ok = [r for r in results if r["status"] in ("verified", "recurring")]
    none = [r for r in results if r["status"] == "no_receipt"]
    head = "| Date | Merchant | Amount | Card | Why |" + NL + "|---|---|---:|---|---|"
    out = ["# Receipt audit, " + start + " to " + end, ""]
    n = len(att)
    out.append("**" + (str(n) + " charge" + ("s need" if n != 1 else " needs") + " your attention." if n else "Nothing needs your attention.") + "** "
               + str(len(results)) + " charges checked: " + str(sum(r["status"] == "verified" for r in results)) + " matched a receipt, "
               + str(sum(r["status"] == "recurring" for r in results)) + " look like familiar recurring charges, " + str(len(none)) + " had no receipt.")
    out.append("")
    for title, group in (("Needs attention", att), ("No receipt found", none), ("Verified or familiar", ok)):
        if group:
            out += ["## " + title, "", head] + [row(r) for r in sorted(group, key=lambda r: r["transaction"]["date"])] + [""]
    if unmatched:
        out += ["## Receipts with no matching charge", "", "These may still be pending, or were paid with another card.", ""]
        for r, why in unmatched:
            out.append("- " + str(r.get("date", "?")) + ", " + str(r.get("merchant", "?")) + " (" + str(r.get("source", "receipt")) + "): " + why)
        out.append("")
    return NL.join(out)


def main():
    ap = argparse.ArgumentParser(description="Match card charges to receipts.")
    ap.add_argument("transactions")
    ap.add_argument("receipts")
    ap.add_argument("--history")
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--report", default="report.md")
    a = ap.parse_args()
    tx = json.load(open(a.transactions))
    rc = json.load(open(a.receipts))
    hist = json.load(open(a.history)) if a.history else []
    results, unmatched = match(tx, rc, hist)
    dates = sorted(t["date"] for t in tx) or ["?"]
    json.dump({"results": results, "unmatched_receipts": [{"receipt": r, "why": w} for r, w in unmatched]},
              open(a.out, "w"), indent=2, default=str)
    open(a.report, "w").write(report(results, unmatched, dates[0], dates[-1]))
    att = sum(r["status"] in ATTENTION for r in results)
    print(str(att) + " need attention, " + str(len(results)) + " charges checked. Wrote " + a.out + " and " + a.report)


if __name__ == "__main__":
    main()
