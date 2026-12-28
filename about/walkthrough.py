"""Follow one payment through the real engine output of the current run (no re-matching here)."""
import pandas as pd

from .graphs import OUTCOME_BRANCH, code_path, workflow_path

SCENARIOS = [
    ("Correct match", ["exact", "tolerant"]),
    ("Fuzzy id match", ["fuzzy_id"]),
    ("Missing bank entry", ["missing"]),
    ("Amount mismatch", ["amount_mismatch"]),
    ("Duplicate bank transaction", None),
    ("Referred to a person", ["referred"]),
    ("Settlement match", ["settlement"]),
]


def find_examples(out, limit=200):
    """Payment ids that exist in the loaded data for each scenario."""
    res, bank = out["res"], out["bank"]
    ex = {}
    for name, outcomes in SCENARIOS:
        if outcomes is None:
            dup_ids = set(bank.loc[bank["dup"], "payment_id"])
            ids = [p for p in res["payment_id"] if p in dup_ids]
        else:
            ids = list(res.loc[res["outcome"].isin(outcomes), "payment_id"])
        if ids:
            ex[name] = ids[:limit]
    return ex


def _bank_row(bank, row_id):
    r = bank.loc[bank["row_id"] == int(row_id)]
    return None if r.empty else r.iloc[0]


def trace_payment(out, pid):
    res, bank, props, checks = out["res"], out["bank"], out["props"], out["checks"]
    row = res.loc[res["payment_id"] == pid]
    if row.empty:
        return None
    r = row.iloc[0]
    fee_pct, win = out["params"]["fee_pct"], out["params"]["day_window"]
    matched_bank = _bank_row(bank, r["bank_row"]) if pd.notna(r["bank_row"]) else None

    same_id = bank[bank["payment_id"] == pid]
    prop_rows = props[props["payment_ids"].apply(lambda s: pid in str(s).split(","))]
    candidates = []
    for _, p in prop_rows.iterrows():
        b = _bank_row(bank, p["bank_row"])
        candidates.append(dict(proposal=p["proposal_id"], kind=p["kind"], confidence=float(p["confidence"]),
                               verdict=p["verdict"], reason=p["reason"], evidence=p["evidence"],
                               bank_row=int(p["bank_row"]),
                               bank_id=None if b is None else b["payment_id"],
                               bank_amount=None if b is None else float(b["amount"]),
                               bank_date=None if b is None else str(b["date"].date())))
    if matched_bank is not None and not any(c["bank_row"] == int(matched_bank["row_id"]) for c in candidates):
        candidates.append(dict(proposal="-", kind=r["outcome"], confidence=None, verdict="linked row", reason="",
                               evidence="", bank_row=int(matched_bank["row_id"]), bank_id=matched_bank["payment_id"],
                               bank_amount=float(matched_bank["amount"]), bank_date=str(matched_bank["date"].date())))

    comparison = []
    if matched_bank is not None and r["outcome"] == "settlement" and out.get("settle") is not None:
        from engine import D
        sid = r["settlement_id"]
        lines = out["settle"][out["settle"]["settlement_id"] == sid]
        net = sum((D(a) - D(f) for a, f in zip(lines["amount"], lines["fee"])), D(0))
        days = abs((r["date"] - matched_bank["date"]).days)
        diff = net - D(matched_bank["amount"])
        comparison = [
            dict(field="Reference", payment=f"{pid} (listed under {sid})", bank=matched_bank["payment_id"],
                 result=f"settlement report lists {len(lines)} payments under this id", ok=matched_bank["payment_id"] == sid),
            dict(field="Amount", payment=f"net of {len(lines)} payments Rs {net:,.2f}", bank=f"{matched_bank['amount']:,.2f}",
                 result=f"difference Rs {diff:,.2f} (settlement maths: sum of amount minus fee)", ok=diff == 0),
            dict(field="Date", payment=str(r["date"].date()), bank=str(matched_bank["date"].date()),
                 result=f"{days} day(s) apart", ok=True)]
    elif matched_bank is not None:
        gap = round(float(r["amount"]) - float(matched_bank["amount"]), 2)
        days = abs((r["date"] - matched_bank["date"]).days)
        limit = round(fee_pct / 100 * float(r["amount"]), 2)
        from engine import id_dist
        dist = id_dist(pid, matched_bank["payment_id"])
        comparison = [
            dict(field="Reference", payment=pid, bank=matched_bank["payment_id"],
                 result="identical" if dist == 0 and pid == matched_bank["payment_id"] else f"{dist} edit(s) apart",
                 ok=dist <= 2),
            dict(field="Amount", payment=f"{r['amount']:,.2f}", bank=f"{matched_bank['amount']:,.2f}",
                 result=f"gap Rs {gap:,.2f} (limit Rs {limit:,.2f})", ok=0 <= gap <= limit),
            dict(field="Date", payment=str(r["date"].date()), bank=str(matched_bank["date"].date()),
                 result=f"{days} day(s) apart (window {win})", ok=days <= win)]

    competing = []
    if r["outcome"] == "referred":
        from engine import id_dist
        bb = out["bb"]
        for _, b in bb[(bb["bucket"] == "orphan") & (~bb["dup"])].iterrows():
            gap = float(r["amount"]) - float(b["amount"])
            if 0 <= gap <= fee_pct / 100 * float(r["amount"]) and abs((r["date"] - b["date"]).days) <= win and id_dist(pid, b["payment_id"]) <= 2:
                competing.append(dict(row_id=int(b["row_id"]), bank_id=b["payment_id"], amount=float(b["amount"]),
                                      date=str(b["date"].date()), edits=id_dist(pid, b["payment_id"])))

    failed_in = [c["check"] for _, c in checks.iterrows() if pid in str(c.get("failed", "")).split(",")]
    entry = out["entries"].loc[out["entries"]["item"] == pid, "suggested_entry"]
    outcome = r["outcome"]
    return dict(
        payment_id=pid, amount=float(r["amount"]), date=str(r["date"].date()), status=r["status"], outcome=outcome,
        reason=r["reason"], confidence=None if pd.isna(r["confidence"]) else float(r["confidence"]),
        evidence=r["evidence"], matched_bank=None if matched_bank is None else dict(
            row_id=int(matched_bank["row_id"]), payment_id=matched_bank["payment_id"],
            amount=float(matched_bank["amount"]), date=str(matched_bank["date"].date())),
        bank_rows_same_id=[dict(row_id=int(b["row_id"]), amount=float(b["amount"]), date=str(b["date"].date()),
                                duplicate=bool(b["dup"])) for _, b in same_id.iterrows()],
        candidates=candidates, comparison=comparison, competing=competing,
        validation=dict(status=out["status"], n_checks=int(len(checks)), n_pass=int((checks["status"] == "PASS").sum()),
                        failed_checks_naming_payment=failed_in),
        report=dict(in_transactions=True, in_exceptions=r["status"] == "exception",
                    suggested_entry=None if entry.empty else entry.iloc[0]),
        workflow_path=workflow_path(outcome), branch=OUTCOME_BRANCH.get(outcome),
        has_duplicate_bank_row=any(b["dup"] for _, b in same_id.iterrows()))


def path_for_graph(out, trace, scan, mode):
    if mode == "workflow":
        p = list(trace["workflow_path"])
        if trace["has_duplicate_bank_row"]:
            p = p[:p.index("classify") + 1] + ["b_dup"] + p[p.index("final_val"):]
        return p
    return code_path(scan, trace["outcome"])
