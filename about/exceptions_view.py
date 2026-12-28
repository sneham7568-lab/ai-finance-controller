"""Exception explorer data: why records could not be reconciled. Everything comes from out['res'] / out['bb']."""
import re

import numpy as np
import pandas as pd

PAYMENT_KINDS = [
    ("missing", "Missing in bank", "red", "No bank credit with this reference and no candidate with id evidence."),
    ("amount_mismatch", "Amount mismatch", "red", "The bank row with this reference is outside the fee limit or date window."),
    ("referred", "Referred to a person", "amber", "Tied id evidence: the system will not guess."),
    ("settlement_mismatch", "Failed settlement", "red", "A settlement group did not add up to its bank credit.")]
BANK_KINDS = [
    ("orphan", "Unmatched bank entries", "amber", "Bank rows no payment was matched to."),
    ("duplicate", "Duplicate bank rows", "amber", "Repeated bank references, kept out of matching."),
    ("unexplained_settlement", "Unexplained settlement credits", "amber", "Settlement-style credits with no settlement report.")]


def category_table(out):
    res, bb = out["res"], out["bb"]
    rows = []
    for key, label, col, why in PAYMENT_KINDS:
        sub = res[res["outcome"] == key]
        rows.append(dict(key=key, label=label, side="payments", color=col, count=len(sub), amount=round(float(sub["amount"].sum()), 2), why=why))
    for key, label, col, why in BANK_KINDS:
        sub = bb[bb["bucket"] == key]
        rows.append(dict(key=key, label=label, side="bank rows", color=col, count=len(sub), amount=round(float(sub["amount"].sum()), 2), why=why))
    return pd.DataFrame(rows)


def _pattern(text):
    return re.sub(r"\d[\d,\.]*", "#", str(text))


def missing_subreasons(out):
    """Group 'missing' payments by the sentence the engine wrote for them."""
    res = out["res"]
    sub = res[res["outcome"] == "missing"].copy()

    def grp(r):
        if "verifier rejected" in r:
            return "A bank row fit on amount and date; the verifier rejected it (amount and date alone are not evidence)"
        if "bank rows fit on amount and date" in r:
            return "Several bank rows fit on amount and date, but none carries id evidence"
        if "only bank row with id evidence" in r:
            return "Its only id-evidence bank row belongs to a stronger match"
        return "No bank row with this reference or a close one, and nothing fits on amount and date"
    sub["why"] = sub["reason"].apply(grp)
    return sub


def detail(out, key):
    """(DataFrame for the table, DataFrame for the chart, chart kind, note) for one exception category."""
    res, bb, p = out["res"], out["bb"], out["params"]
    ent = out["entries"].set_index("item")["suggested_entry"]
    if key in ("missing", "amount_mismatch", "referred", "settlement_mismatch"):
        sub = res[res["outcome"] == key].copy()
        sub["suggested_entry"] = sub["payment_id"].map(ent)
        if key == "amount_mismatch":
            sub["shortfall_rs"] = (sub["amount"] - sub["bank_amount"]).round(2)
            sub["shortfall_pct"] = (100 * sub["shortfall_rs"] / sub["amount"]).round(2)
            sub["limit_pct"] = p["fee_pct"]
            sub["days_apart"] = (sub["date"] - sub["bank_date"]).abs().dt.days
            chart = sub[["payment_id", "shortfall_pct", "limit_pct"]]
            note = (f"Each bar is how far the bank credit falls short of the payment. The fee limit is {p['fee_pct']}%; "
                    "every bar beyond it cannot be explained as a fee.")
            return (sub[["payment_id", "amount", "bank_amount", "shortfall_rs", "shortfall_pct", "days_apart", "reason", "suggested_entry"]],
                    chart, "mismatch", note)
        if key == "missing":
            sm = missing_subreasons(out)
            sm["suggested_entry"] = sm["payment_id"].map(ent)
            as_of = max(out["pay"]["date"].max(), out["bank"]["date"].max())
            sm["age_days"] = (as_of - sm["date"]).dt.days
            chart = sm["why"].value_counts().rename_axis("why").reset_index(name="count")
            note = f"{len(sm):,} payments have no matching credit. Age is measured to {as_of.date()}, the latest date in your files."
            return sm[["payment_id", "amount", "date", "age_days", "why", "suggested_entry"]], chart, "missing", note
        return (sub[["payment_id", "amount", "date", "reason", "suggested_entry"]], pd.DataFrame(), "table",
                "Records in this category are listed with the engine's own explanation.")
    sub = bb[bb["bucket"] == key].copy()
    sub["suggested_entry"] = sub.apply(lambda r: ent.get(f"BANK#{int(r['row_id'])} {r['payment_id']}", ""), axis=1)
    if key == "duplicate":
        firsts = bb[~bb["dup"]].set_index("payment_id")["row_id"]
        sub["repeats_row"] = sub["payment_id"].map(firsts)
    chart = pd.DataFrame()
    return sub[[c for c in ["row_id", "payment_id", "amount", "date", "repeats_row", "suggested_entry"] if c in sub.columns]], chart, "table", \
        "Bank-side records with the journal entry the engine suggests (a person reviews it; nothing is posted)."
