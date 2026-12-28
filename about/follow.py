"""Plain-language views for 'Follow the Money': a payment card next to its bank card, the story in one paragraph,
a five-step trail, the checks that cover the payment, and a ledger of payments next to bank entries.

Everything is built from walkthrough.trace_payment() and the engine output of the current run. Functions return HTML strings.
"""
from html import escape

import pandas as pd

from . import twosided, validation_view, walkthrough

GREEN, RED, AMBER, BLUE, GREY = "#22c55e", "#ef4444", "#f59e0b", "#38bdf8", "#64748b"
RESULT = {  # outcome -> (chip text, colour)
    "exact": ("MATCHED", GREEN), "tolerant": ("MATCHED (fee)", GREEN), "fuzzy_id": ("MATCHED (id evidence)", GREEN),
    "settlement": ("MATCHED (settlement)", GREEN), "amount_mismatch": ("AMOUNT MISMATCH", RED), "missing": ("NOT IN BANK", RED),
    "referred": ("REFERRED", AMBER), "settlement_mismatch": ("FAILED SETTLEMENT", RED)}

CSS = """
<style>
.fm-hero{display:grid;grid-template-columns:1fr 190px 1fr;gap:10px;align-items:stretch;margin:6px 0 10px}
.fm-card{background:linear-gradient(160deg,#0f1b33,#0b1220);border:1px solid #1e2a44;border-radius:14px;padding:16px 18px;min-height:150px}
.fm-card.empty{border:2px dashed #475569;background:#0b1220}
.fm-h{font-size:.72rem;letter-spacing:.14em;color:#7dd3fc;font-weight:700}
.fm-ref{font-family:Consolas,monospace;font-size:1.02rem;color:#e2e8f0;margin:6px 0 2px;word-break:break-all}
.fm-amt{font-size:1.9rem;font-weight:700;color:#fff;margin:2px 0}.fm-sub{color:#94a3b8;font-size:.85rem}
.fm-mid{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;text-align:center}
.fm-chip{border:2px solid var(--c);color:var(--c);border-radius:20px;padding:5px 12px;font-weight:700;font-size:.8rem;background:#0b1220}
.fm-arrow{height:3px;width:100%;background:var(--c);position:relative;border-radius:2px}
.fm-arrow:after{content:"";position:absolute;right:-1px;top:-6px;border-left:12px solid var(--c);border-top:7.5px solid transparent;border-bottom:7.5px solid transparent}
.fm-arrow.none{background:repeating-linear-gradient(90deg,var(--c) 0 8px,transparent 8px 14px)}.fm-arrow.none:after{display:none}
.fm-cmp{display:grid;grid-template-columns:110px 1fr 1fr 1.3fr;gap:8px;padding:8px 12px;border-bottom:1px solid #16233f;align-items:center}
.fm-cmp b{color:#94a3b8;font-weight:600}.fm-ok{color:#22c55e;font-weight:700}.fm-bad{color:#ef4444;font-weight:700}
.fm-box{background:#0b1220;border:1px solid #1e2a44;border-radius:12px;overflow:hidden;margin-bottom:10px}
.fm-story{background:#0f1b33;border-left:5px solid var(--c);border-radius:8px;padding:12px 16px;color:#e2e8f0;line-height:1.55;margin:8px 0 12px}
.fm-steps{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:6px 0 12px}
.fm-step{background:#0f1b33;border:1px solid #1e2a44;border-top:4px solid var(--c);border-radius:10px;padding:10px 12px;position:relative;min-height:112px}
.fm-step:not(:last-child):after{content:"";position:absolute;right:-9px;top:50%;border-left:8px solid #38bdf8;border-top:6px solid transparent;border-bottom:6px solid transparent}
.fm-step .n{display:inline-block;width:22px;height:22px;line-height:22px;text-align:center;border-radius:50%;background:var(--c);color:#06101f;font-weight:700;font-size:.8rem;margin-right:6px}
.fm-step b{color:#fff}.fm-step p{margin:6px 0 0;color:#cbd5e1;font-size:.82rem;line-height:1.4}
.fm-checks{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:8px;margin:6px 0}
.fm-check{background:#0f1b33;border:1px solid #1e2a44;border-left:5px solid var(--c);border-radius:8px;padding:8px 12px;font-size:.84rem}
.fm-check span{display:inline-block;border-radius:12px;padding:1px 8px;font-size:.7rem;font-weight:700;background:var(--c);color:#06101f;margin-right:6px}
.fm-check small{display:block;color:#94a3b8;margin-top:3px}
.fm-final{border:2px solid var(--c);border-radius:12px;padding:10px 16px;background:#0f1b33;margin-top:8px}
.fm-led{width:100%;border-collapse:collapse;font-size:.84rem;background:#0b1220;border:1px solid #1e2a44;border-radius:12px;overflow:hidden}
.fm-led th{background:#0f1b33;color:#7dd3fc;text-align:left;padding:8px 10px;font-size:.72rem;letter-spacing:.08em}
.fm-led td{padding:7px 10px;border-top:1px solid #16233f;vertical-align:middle}
.fm-led tr.sel td{background:#13294f;box-shadow:inset 0 0 0 1px #38bdf8}
.fm-led tr.sub td{color:#94a3b8;font-size:.78rem;border-top:none;padding-top:0}
.fm-led .mono{font-family:Consolas,monospace}.fm-led .num{text-align:right;white-space:nowrap}
.fm-led .gap{border-left:2px solid #1e2a44}
.fm-pill{display:inline-block;border-radius:12px;padding:2px 9px;font-size:.7rem;font-weight:700;background:var(--c);color:#06101f;white-space:nowrap}
@media(max-width:900px){.fm-hero{grid-template-columns:1fr}.fm-steps{grid-template-columns:1fr}}
</style>
"""


def _e(x):
    return escape(str(x))


def money(x):
    return f"Rs {float(x):,.2f}"


def _day_text(pay_date, bank_date):
    d = (pd.Timestamp(bank_date) - pd.Timestamp(pay_date)).days
    return "on the same day" if d == 0 else (f"{abs(d)} day(s) later" if d > 0 else f"{abs(d)} day(s) earlier")


def hero_html(t):
    """Razorpay card, result in the middle, bank card."""
    label, col = RESULT.get(t["outcome"], (t["outcome"].upper(), GREY))
    pay = (f'<div class="fm-card"><div class="fm-h">RAZORPAY PAYMENT</div><div class="fm-ref">{_e(t["payment_id"])}</div>'
           f'<div class="fm-amt">{money(t["amount"])}</div><div class="fm-sub">Payment date {_e(t["date"])}</div>'
           f'<div class="fm-sub">Source: payments.csv</div></div>')
    m = t["matched_bank"]
    if m:
        extra = (f'<div class="fm-sub">Bank file repeats this reference; {sum(1 for b in t["bank_rows_same_id"] if b["duplicate"])} extra row(s) ignored</div>'
                 if t["has_duplicate_bank_row"] else "")
        bank = (f'<div class="fm-card"><div class="fm-h">BANK STATEMENT CREDIT</div><div class="fm-ref">{_e(m["payment_id"])}</div>'
                f'<div class="fm-amt">{money(m["amount"])}</div><div class="fm-sub">Credit date {_e(m["date"])} (row {m["row_id"]})</div>'
                f'<div class="fm-sub">Source: bank.csv</div>{extra}</div>')
        arrow = '<div class="fm-arrow"></div>'
    else:
        near = [c for c in t["candidates"] if c["verdict"] == "rejected"]
        hint = (f'<div class="fm-sub" style="margin-top:8px">Closest row considered: {_e(near[0]["bank_id"])}, '
                f'{money(near[0]["bank_amount"])} on {_e(near[0]["bank_date"])} (rejected: amount and date alone are not evidence)</div>'
                if near else "")
        bank = ('<div class="fm-card empty"><div class="fm-h">BANK STATEMENT CREDIT</div>'
                '<div class="fm-amt" style="color:#94a3b8">No bank entry</div>'
                f'<div class="fm-sub">No credit carries this reference.</div>{hint}</div>')
        arrow = '<div class="fm-arrow none"></div>'
    mid = f'<div class="fm-mid" style="--c:{col}"><div class="fm-chip">{label}</div>{arrow}<div class="fm-sub">{_e(t["status"])}</div></div>'
    return f'<div class="fm-hero">{pay}{mid}{bank}</div>'


def compare_html(t):
    """Reference / amount / date, side by side, with a tick or cross."""
    if not t["comparison"]:
        return ""
    rows = ['<div class="fm-box"><div class="fm-cmp" style="color:#7dd3fc;font-size:.72rem;letter-spacing:.08em"><span></span>'
            '<span>RAZORPAY</span><span>BANK</span><span>RESULT</span></div>']
    for c in t["comparison"]:
        mark = '<span class="fm-ok">&#10003;</span>' if c["ok"] else '<span class="fm-bad">&#10007;</span>'
        rows.append(f'<div class="fm-cmp"><b>{_e(c["field"])}</b><span>{_e(c["payment"])}</span><span>{_e(c["bank"])}</span>'
                    f'<span>{mark} {_e(c["result"])}</span></div>')
    rows.append("</div>")
    return "".join(rows)


def story(t, out):
    """What happened, in plain words, using only this payment's real numbers."""
    p, lim = out["params"], out["params"]["fee_pct"]
    m, o = t["matched_bank"], t["outcome"]
    out_s = []
    if o == "exact":
        out_s.append(f"Razorpay and the bank agree to the paisa: {money(t['amount'])} on {t['date']}, with the same reference.")
    elif o == "tolerant":
        fee = t["amount"] - m["amount"]
        out_s.append(f"The bank credited {money(m['amount'])}, which is {money(fee)} ({100 * fee / t['amount']:.2f}%) less than the payment. "
                     f"That is a normal gateway fee, inside the {lim:g}% limit (up to {money(lim / 100 * t['amount'])}). "
                     f"The credit arrived {_day_text(t['date'], m['date'])}, inside the {p['day_window']}-day window.")
    elif o == "fuzzy_id":
        from engine import id_dist
        n = id_dist(t["payment_id"], m["payment_id"])
        out_s.append(f"The bank's reference {m['payment_id']} is not identical to {t['payment_id']}: it differs by {n} edit(s) "
                     f"(a typo, a swapped character or a missing prefix). Nothing else in the bank file fits that closely, the fee gap is "
                     f"{money(t['amount'] - m['amount'])} and the credit came {_day_text(t['date'], m['date'])}, so the verifier accepted the match on ID evidence.")
    elif o == "settlement":
        cmp_ = {c["field"]: c for c in t["comparison"]}
        out_s.append(f"This payment is one of several paid out together in settlement {m['payment_id']}. The bank credited one lump sum; "
                     f"{cmp_['Amount']['payment']} {cmp_['Amount']['result']}.")
    elif o == "amount_mismatch":
        short = t["amount"] - m["amount"]
        out_s.append(f"A bank credit with the same reference exists, but it is {money(abs(short))} ({100 * abs(short) / t['amount']:.1f}%) "
                     f"{'short' if short > 0 else 'over'}. A gateway fee can explain at most {lim:g}% ({money(lim / 100 * t['amount'])}), "
                     "so this cannot be treated as a fee. It is held as an exception: possible partial payment, chargeback or wrong amount.")
    elif o == "missing":
        out_s.append(f"No bank credit carries the reference {t['payment_id']}, and no bank reference is close enough to it.")
        if any(c["verdict"] == "rejected" for c in t["candidates"]):
            out_s.append("One bank row had a similar amount and date, but amount and date alone are not evidence that it belongs to this payment, "
                         "so the verifier rejected it.")
        elif "bank rows fit on amount and date" in t["reason"]:
            out_s.append("Several bank rows fit on amount and date, but none carries any ID evidence, so none was chosen.")
        out_s.append("The payment is most likely not settled yet, failed, or refunded; the receivable stays open.")
    elif o == "referred":
        out_s.append(f"{len(t['competing'])} bank row(s) carry equally strong ID evidence for this payment, or compete for the same row. "
                     "The system will not guess, so a person must choose.")
    else:
        out_s.append(t["reason"])
    if t["has_duplicate_bank_row"]:
        n = sum(1 for b in t["bank_rows_same_id"] if b["duplicate"])
        out_s.append(f"The bank file also repeats this reference {n} more time(s); the repeats are duplicates and were kept out of matching.")
    return " ".join(out_s)


def story_html(t, out):
    col = RESULT.get(t["outcome"], ("", GREY))[1]
    return f'<div class="fm-story" style="--c:{col}"><b>What happened.</b> {_e(story(t, out))}</div>'


def steps(t, out, rel):
    """Five-step trail: (title, text, colour)."""
    col_ok = GREEN if t["status"] == "matched" else (AMBER if t["outcome"] == "referred" else RED)
    real = [c for c in t["candidates"] if c["verdict"] in ("accepted", "rejected")]
    linked = [c for c in t["candidates"] if c["verdict"] == "linked row"]
    s1 = (f"Read {t['payment_id']} for {money(t['amount'])} from payments.csv. The id is trimmed and upper-cased, the amount rounded to the paisa.", BLUE)
    if t["outcome"] == "exact" or t["outcome"] == "tolerant":
        s2 = ("The same reference was found in the bank file, so the pair was proposed with high confidence.", GREEN)
    elif linked and not real:
        s2 = ("The same reference was found in the bank file, but its amount or date is outside the limits.", RED)
    elif t["outcome"] == "fuzzy_id":
        s2 = ("The reference was not found exactly. The nearest bank reference within 2 edits was proposed.", GREEN)
    elif t["outcome"] == "settlement":
        s2 = ("The settlement report lists this payment under a settlement id that the bank credited.", GREEN)
    elif t["outcome"] == "referred":
        s2 = ("Several bank rows had equally strong ID evidence, so no single pair could be proposed.", AMBER)
    else:
        s2 = ("No bank reference matched this payment" + (", and the amount-and-date guess was weak." if real else "."), RED)
    if real:
        v = real[0]
        s3 = (f"The independent verifier {v['verdict']} the proposal" + (f": {v['reason']}." if v["reason"] else " after re-checking amount, fee limit and date window."),
              GREEN if v["verdict"] == "accepted" else RED)
    elif t["status"] == "matched":
        s3 = ("The independent verifier re-checked amount, fee limit and date window.", GREEN)
    else:
        s3 = ("Nothing to accept: this payment is classified as an exception with a stated reason.", col_ok)
    n_pass = int((rel["status"] == "PASS").sum()) if len(rel) else 0
    s4 = (f"{len(rel)} engine checks cover this outcome; {n_pass} pass. The rest are informational flags." if len(rel) else "No separate engine check covers this outcome.",
          GREEN if len(rel) and n_pass == len(rel) else AMBER)
    state = validation_view.STATE_MAP.get(out["status"], out["status"])
    s5 = (("Listed in Transactions" + (" and in Exceptions with a suggested entry" if t["status"] == "exception" else "") + f". Whole report: {state}."), col_ok)
    titles = ["READ", "MATCH", "VERIFY", "VALIDATE", "REPORT"]
    return list(zip(titles, [s1, s2, s3, s4, s5]))


def steps_html(t, out, rel):
    cards = []
    for i, (title, (text, col)) in enumerate(steps(t, out, rel), 1):
        cards.append(f'<div class="fm-step" style="--c:{col}"><span class="n">{i}</span><b>{title}</b><p>{_e(text)}</p></div>')
    return f'<div class="fm-steps">{"".join(cards)}</div>'


def checks_html(rel, out):
    col = {"PASS": GREEN, "FAIL": RED, "FLAG": AMBER, "N/A": GREY}
    cards = []
    for _, c in rel.iterrows():
        cards.append(f'<div class="fm-check" style="--c:{col.get(c["status"], GREY)}"><span>{_e(c["status"])}</span>{_e(c["check"])}'
                     f'<small>{_e(c["detail"])}</small></div>')
    state = validation_view.STATE_MAP.get(out["status"], out["status"])
    scol = {"CERTIFIED": GREEN, "HOLD": AMBER, "FAILED": RED}[state]
    n_open = int((out["res"]["status"] == "exception").sum())
    final = (f'<div class="fm-final" style="--c:{scol}"><b style="color:{scol}">Certification decision: {state}.</b> '
             f'{_e(validation_view.STATE_TEXT[state])}' + (f' {n_open:,} exceptions stay open and visible.' if n_open and state == "CERTIFIED" else "") + "</div>")
    return f'<div class="fm-checks">{"".join(cards)}</div>{final}'


def _pill(text, col):
    return f'<span class="fm-pill" style="--c:{col}">{_e(text)}</span>'


def ledger_html(out, ids, selected=None, orphans=3):
    """Razorpay records on the left, bank credits on the right, one reconciliation row each (like a bank reconciliation sheet)."""
    bb = out["bb"]
    head = ('<table class="fm-led"><tr><th colspan="3">RAZORPAY (payments.csv)</th><th class="gap" colspan="3">BANK (bank.csv)</th>'
            '<th class="gap">DIFFERENCE</th><th>RESULT</th></tr>'
            '<tr><th>Reference</th><th class="num">Amount</th><th>Date</th><th class="gap">Reference</th><th class="num">Credit</th><th>Date</th>'
            '<th class="gap">Payment minus credit</th><th></th></tr>')
    body, shown = [], set()
    for pid in ids:
        t = walkthrough.trace_payment(out, pid)
        label, col = RESULT.get(t["outcome"], (t["outcome"], GREY))
        m = t["matched_bank"]
        if m:
            shown.add(m["row_id"])
            gap = t["amount"] - m["amount"]
            diff = "-" if t["outcome"] == "settlement" else (f"{money(gap)} ({100 * gap / t['amount']:.2f}%)" if gap else "Rs 0.00")
            bcells = (f'<td class="gap mono">{_e(m["payment_id"])}</td><td class="num">{money(m["amount"])}</td><td>{_e(m["date"])}</td>')
        else:
            diff = "-"
            bcells = '<td class="gap" colspan="3" style="color:#94a3b8">no bank entry</td>'
        sel = ' class="sel"' if pid == selected else ""
        body.append(f'<tr{sel}><td class="mono">{_e(pid)}</td><td class="num">{money(t["amount"])}</td><td>{_e(t["date"])}</td>{bcells}'
                    f'<td class="gap">{_e(diff)}</td><td>{_pill(label, col)}</td></tr>')
        for b in t["bank_rows_same_id"]:
            if b["duplicate"]:
                shown.add(b["row_id"])
                body.append(f'<tr class="sub"><td colspan="3"></td><td class="gap">&#8627; duplicate row {b["row_id"]} (ignored)</td>'
                            f'<td class="num">{money(b["amount"])}</td><td>{_e(b["date"])}</td><td class="gap"></td><td>{_pill("DUPLICATE", AMBER)}</td></tr>')
    extra = bb[(bb["bucket"] == "orphan") & (~bb["row_id"].isin(shown))].head(orphans)
    for _, b in extra.iterrows():
        body.append(f'<tr><td colspan="3" style="color:#94a3b8">no payment</td><td class="gap mono">{_e(b["payment_id"])}</td>'
                    f'<td class="num">{money(b["amount"])}</td><td>{_e(str(b["date"].date()))}</td><td class="gap">-</td><td>{_pill("UNMATCHED BANK ENTRY", AMBER)}</td></tr>')
    return head + "".join(body) + "</table>"
