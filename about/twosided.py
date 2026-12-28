"""Two-sided reconciliation graph: Razorpay payments on the left, bank entries on the right.

Every node and connection is built from the engine output of the current run (out["res"], out["bb"],
out["props"], out["checks"]). Nothing is re-matched here. The result is a graph dict for about.widget.
"""
import pandas as pd

from . import validation_view, walkthrough
from .graphs import COLORS

LEFT_X, RIGHT_X, BOX_W, BOX_H, ROW_H = 190, 760, 290, 44, 58

# outcome -> (category, colour key)
PAY_CAT = {"exact": ("Matched", "green"), "tolerant": ("Matched", "green"), "fuzzy_id": ("Matched", "green"),
           "settlement": ("Matched", "green"), "amount_mismatch": ("Amount mismatch", "red"),
           "missing": ("Missing in bank", "red"), "referred": ("Referred to a person", "amber"),
           "settlement_mismatch": ("Failed settlement", "red")}
BANK_CAT = {"matched": ("Matched", "green"), "settlement": ("Matched", "green"), "mismatch": ("Amount mismatch", "red"),
            "duplicate": ("Duplicate bank row", "amber"), "orphan": ("Unmatched bank entry", "amber"),
            "unexplained_settlement": ("Unmatched bank entry", "amber")}
CAT_COLOR = {"Matched": "green", "Amount mismatch": "red", "Missing in bank": "red", "Referred to a person": "amber",
             "Failed settlement": "red", "Duplicate bank row": "amber", "Unmatched bank entry": "amber", "Streams": "blue"}

# which engine checks cover which outcome (names are matched by substring against out["checks"])
CHECKS_FOR = {
    "exact": ["Every 1:1 match re-checked", "No bank row used by two payments", "Every bank row in exactly one bucket"],
    "tolerant": ["Every 1:1 match re-checked", "No bank row used by two payments", "Every bank row in exactly one bucket"],
    "fuzzy_id": ["Every 1:1 match re-checked", "Every fuzzy match has independent id evidence",
                 "No bank row used by two payments", "Every bank row in exactly one bucket"],
    "settlement": ["Expected settlement", "Every settlement-style bank credit", "Every bank row in exactly one bucket"],
    "amount_mismatch": ["Reported exceptions re-confirmed", "Every bank row in exactly one bucket"],
    "missing": ["Reported exceptions re-confirmed", "Pending items older"],
    "referred": ["Unresolved items", "Pending items older"],
    "settlement_mismatch": ["Expected settlement", "Unresolved items"],
}
ALWAYS = ["Every payment accounted for exactly once", "Payment value = matched", "Bank value across buckets",
          "Re-running everything"]


def checks_for(checks, outcome, duplicate=False):
    """Rows of out["checks"] that cover a payment with this outcome (plus the checks every payment is part of)."""
    keys = list(CHECKS_FOR.get(outcome, [])) + ALWAYS + (["Duplicate bank rows detected"] if duplicate else [])
    seen, rows = set(), []
    for k in keys:
        hit = checks[checks["check"].str.contains(k, regex=False)]
        for _, c in hit.iterrows():
            if c["check"] not in seen:
                seen.add(c["check"]); rows.append(c)
    return pd.DataFrame(rows)


def pick_window(out, n=18, scenario=None, selected=None):
    """Payment ids to draw: the chosen scenario only, or a few of each scenario that exists in the data."""
    ex = walkthrough.find_examples(out, limit=max(n, 20))
    if scenario and scenario in ex:
        ids = list(ex[scenario][:n])
    else:
        per = max(2, n // max(len(ex), 1))
        ids = []
        for name in ex:
            ids += [p for p in ex[name][:per] if p not in ids]
        ids = ids[:n]
    if selected and selected not in ids and selected in set(out["res"]["payment_id"]):
        ids = [selected] + ids[:max(n - 1, 0)]
    return ids


def _money(x):
    return f"Rs {float(x):,.2f}"


def _pathway(t, state, rel):
    steps = [f"Read from payments.csv: {t['payment_id']}, {_money(t['amount'])}, {t['date']}.",
             "Normalised: id trimmed and upper-cased, amount rounded to 2 decimals, date normalised (engine.prepare)."]
    real = [c for c in t["candidates"] if c["verdict"] in ("accepted", "rejected")]
    linked = [c for c in t["candidates"] if c["verdict"] == "linked row"]
    if linked and not real:
        steps.append(f"Exact reference found in the bank file (row {linked[0]['bank_row']}); no match proposal was needed to find it.")
    elif real:
        steps.append("Matcher proposals: " + "; ".join(f"{c['kind']}" + (f" (confidence {c['confidence']:.2f})" if c["confidence"] is not None else "") + f" -> {c['verdict']}" for c in real) + ".")
    else:
        steps.append("Matcher proposals: none (no bank row carried id evidence).")
    if t["comparison"]:
        steps.append("Compared with the bank row: " + "; ".join(f"{c['field'].lower()} {c['result']}" for c in t["comparison"]) + ".")
    else:
        steps.append("No bank counterpart to compare.")
    steps.append(f"Outcome: {t['outcome']} ({t['status']}). {t['reason'] if t['reason'] != 'verified' else 'Accepted by the independent verifier.'}")
    if t["has_duplicate_bank_row"]:
        steps.append("Bank file repeats this id; the extra row is a duplicate and is kept out of matching.")
    steps.append(f"Final validation: {len(rel)} engine checks cover this outcome ("
                 f"{int((rel['status'] == 'PASS').sum()) if len(rel) else 0} pass).")
    steps.append(f"Certification decision for the whole report: {state}.")
    return steps


def build(out, pids, selected=None, orphans=4):
    """Return (graph, path) for about.widget.build_html(mode='flow')."""
    res = out["res"].set_index("payment_id", drop=False)
    bb = out["bb"].set_index("row_id", drop=False)
    checks = out["checks"]
    state = validation_view.STATE_MAP.get(out["status"], out["status"])
    nodes, edges, placed_bank = [], [], {}
    y = 90

    def bank_node(rid, ytop):
        nid = f"b::{int(rid)}"
        if nid in placed_bank:
            return nid
        b = bb.loc[int(rid)]
        cat, col = BANK_CAT.get(b["bucket"], ("Unmatched bank entry", "amber"))
        who = res.index[res["bank_row"] == int(rid)].tolist()
        first = bb[(bb["payment_id"] == b["payment_id"]) & (~bb["dup"])]
        det = [["Bank reference", b["payment_id"]], ["Amount", _money(b["amount"])], ["Date", str(b["date"].date())],
               ["Bucket", b["bucket"]], ["Row number", int(rid)]]
        if who:
            det.append(["Matched to payment", ", ".join(who)])
        elif b["dup"]:
            det.append(["Why it is ignored", f"Repeats the bank reference of row {int(first.iloc[0]['row_id'])}; duplicates are kept out of matching."])
        else:
            det.append(["Why unmatched", "No payment was matched to this row. Amount and date alone are not evidence of a match."])
        nodes.append(dict(id=nid, label=f"{b['payment_id']}  {_money(b['amount'])}", kind="bank", category=cat, color=COLORS[col],
                          x=RIGHT_X, y=ytop, shape="box", w=BOX_W, h=BOX_H, r=12, file="bank.csv", func=b["payment_id"],
                          tip=f"bank row {int(rid)} - {b['bucket']}", details=det))
        placed_bank[nid] = True
        return nid

    for pid in pids:
        t = walkthrough.trace_payment(out, pid)
        r = res.loc[pid]
        rel = checks_for(checks, t["outcome"], t["has_duplicate_bank_row"])
        rows = []
        if pd.notna(r["bank_row"]):
            rows.append(("link", int(r["bank_row"])))
        for c in t["candidates"]:
            if c["verdict"] == "rejected" and ("link", c["bank_row"]) not in rows:
                rows.append(("rejected", c["bank_row"], c["reason"]))
        for b in t["bank_rows_same_id"]:
            if b["duplicate"]:
                rows.append(("dup", b["row_id"]))
        for c in t["competing"]:
            rows.append(("competing", c["row_id"], c["edits"]))
        cat, col = PAY_CAT.get(t["outcome"], ("Unmatched bank entry", "amber"))
        det = [["Payment reference", pid], ["Amount", _money(t["amount"])], ["Date", t["date"]],
               ["Result", f"{t['outcome']} ({t['status']})"]]
        if t["confidence"] is not None:
            det.append(["Confidence", f"{t['confidence']:.2f}"])
        det.append(["Reason", t["reason"] if t["reason"] != "verified" else "Accepted by the independent verifier"])
        if t["evidence"]:
            det.append(["Matcher evidence", t["evidence"]])
        if t["matched_bank"]:
            m = t["matched_bank"]
            det.append(["Bank counterpart", f"row {m['row_id']}: {m['payment_id']}, {_money(m['amount'])}, {m['date']}"])
        elif t["competing"]:
            det.append(["Bank counterpart", "none chosen; competing candidates: " + "; ".join(
                f"row {c['row_id']} {c['bank_id']} ({c['edits']} edit(s))" for c in t["competing"])])
        else:
            det.append(["Bank counterpart", "none"])
        for c in t["comparison"]:
            det.append([c["field"] + " compared", f"{c['payment']}  vs  {c['bank']}  -> {c['result']} ({'within rule' if c['ok'] else 'outside rule'})"])
        for i, s in enumerate(_pathway(t, state, rel), 1):
            det.append([f"Step {i}", s])
        for _, c in rel.iterrows():
            det.append([f"Check {c['status']}", f"{c['check']} - {c['detail']}"])
        if t["report"]["suggested_entry"]:
            det.append(["Suggested entry", t["report"]["suggested_entry"]])
        nodes.append(dict(id=f"p::{pid}", label=f"{pid}  {_money(t['amount'])}", kind="payment", category=cat, color=COLORS[col],
                          x=LEFT_X, y=y, shape="box", w=BOX_W, h=BOX_H, r=12, file="payments.csv", func=pid,
                          tip=f"{pid}: {t['outcome']}", details=det, selected=(pid == selected)))
        slot = max(1, len(rows))
        for i, row in enumerate(rows):
            nid = bank_node(row[1], y + i * ROW_H)
            if row[0] == "link":
                bcol = "green" if t["status"] == "matched" else "red"
                edges.append(dict(source=f"p::{pid}", target=nid, kind="flow", flow=True, color=COLORS[bcol],
                                  explain=f"{pid} -> bank row {row[1]}: {t['outcome']}. " + (t["reason"] if t["reason"] != "verified" else "Accepted by the verifier.")))
            elif row[0] == "rejected":
                edges.append(dict(source=f"p::{pid}", target=nid, kind="reference", flow=False, color=COLORS["red"],
                                  explain=f"Candidate rejected by the verifier: {row[2]}."))
            elif row[0] == "competing":
                edges.append(dict(source=f"p::{pid}", target=nid, kind="reference", flow=False, color=COLORS["amber"],
                                  explain=f"Equally strong id evidence ({row[2]} edit(s) apart); the system will not guess between candidates."))
            else:
                edges.append(dict(source=f"p::{pid}", target=nid, kind="reference", flow=False, color=COLORS["grey"],
                                  explain="Duplicate bank row with the same reference; ignored by the matcher."))
        y += ROW_H * slot + 14

    shown = set(placed_bank)
    extra = bb[(bb["bucket"] == "orphan") & (~bb["row_id"].apply(lambda r: f"b::{int(r)}" in shown))].head(orphans)
    for _, b in extra.iterrows():
        bank_node(b["row_id"], y); y += ROW_H
    n_pay = sum(1 for n in nodes if n["kind"] == "payment")
    counts = pd.Series([n["category"] for n in nodes if n["kind"] == "payment"]).value_counts().to_dict()
    nodes.insert(0, dict(id="h::pay", label="RAZORPAY PAYMENTS", kind="stream", category="Streams", color=COLORS["blue"], x=LEFT_X, y=34,
                         shape="box", w=BOX_W, h=36, r=12, file="payments.csv", func="", tip="payments stream",
                         details=[["Side", "Razorpay payment records (payments.csv)"], ["Shown here", f"{n_pay} of {len(out['res']):,} payments"],
                                  ["Mix shown", ", ".join(f"{k}: {v}" for k, v in counts.items())]]))
    nodes.insert(1, dict(id="h::bank", label="BANK STATEMENT", kind="stream", category="Streams", color="#7dd3fc", x=RIGHT_X, y=34,
                         shape="box", w=BOX_W, h=36, r=12, file="bank.csv", func="", tip="bank stream",
                         details=[["Side", "Bank statement credits (bank.csv)"],
                                  ["Shown here", f"{sum(1 for n in nodes if n['kind'] == 'bank')} of {len(out['bank']):,} bank rows"],
                                  ["Unmatched bank entries listed at the bottom", f"{len(extra)}"]]))
    cats = [dict(name=k, color=COLORS[v]) for k, v in CAT_COLOR.items() if any(n["category"] == k for n in nodes)]
    graph = dict(nodes=nodes, edges=edges, categories=cats,
                 legend=[dict(color=COLORS["green"], label="Matched"), dict(color=COLORS["red"], label="Mismatch / missing / failed"),
                         dict(color=COLORS["amber"], label="Held, duplicate or unmatched bank row"), dict(color=COLORS["blue"], label="Stream")])
    sel = f"p::{selected}" if selected else None
    path = None
    if sel and any(n["id"] == sel for n in nodes):
        tgt = [e["target"] for e in edges if e["source"] == sel and e["kind"] == "flow"]
        path = [sel] + tgt[:1]
    return graph, path
