"""Numbers shown on the About page. Everything is read from the engine output of the current run."""
import pandas as pd


def _amount(series):
    return round(float(pd.to_numeric(series, errors="coerce").fillna(0).sum()), 2)


def live_counts(out):
    """Counts and rupee amounts per outcome / bank bucket, keyed by workflow branch id."""
    if not out:
        return None
    res, bb = out["res"], out["bb"]
    c = {}

    def pay(key, mask, unit="payments"):
        sub = res[mask]
        c[key] = dict(count=int(len(sub)), amount=_amount(sub["amount"]), unit=unit)

    pay("b_matched", res["status"] == "matched")
    pay("b_missing", res["outcome"] == "missing")
    pay("b_mismatch", res["outcome"] == "amount_mismatch")
    pay("b_referred", res["outcome"] == "referred")
    pay("b_settle", res["outcome"] == "settlement_mismatch")
    for key, bucket in (("b_orphan", "orphan"), ("b_dup", "duplicate"), ("b_unexp", "unexplained_settlement")):
        sub = bb[bb["bucket"] == bucket]
        c[key] = dict(count=int(len(sub)), amount=_amount(sub["amount"]), unit="bank rows")
    return c


def overview_metrics(out):
    if not out:
        return None
    res, km = out["res"], out.get("km")
    return dict(payments=int(len(out["pay"])), bank=int(len(out["bank"])),
                matched=int((res["status"] == "matched").sum()),
                open_exceptions=int((res["status"] == "exception").sum()),
                accuracy=(km["accuracy"] if km else None), seconds=float(out["t_total"]))


def ground_truth(out):
    """Part A: matching correctness against the answer key. None when no key was uploaded."""
    km = out.get("km") if out else None
    if not km:
        return None
    j = km["joined"]
    m, e = j["status"] == "matched", j["status"] == "exception"
    em, ee = j["expected"] == "matched", j["expected"] == "exception"
    true_m, wrong, missed = int((m & em).sum()), int((m & ee).sum()), int((e & em).sum())
    ok_exc = int((e & ee).sum())
    return dict(
        true_matches=true_m, wrong_matches=wrong, missed_matches=missed, correct_exceptions=ok_exc,
        match_precision=true_m / max(true_m + wrong, 1), match_recall=true_m / max(true_m + missed, 1),
        exception_precision=km["precision"], exception_recall=km["recall"], accuracy=km["accuracy"],
        definitions=dict(
            accuracy="Share of payments where the app's matched / exception decision agrees with the answer key "
                     "(the key marks categories missing and big_diff as exceptions, everything else as matched).",
            match_precision="True matches / (true matches + wrong matches).",
            match_recall="True matches / (true matches + missed matches).",
            exception_precision="Correct exceptions / all exceptions the app reported (from engine.key_metrics).",
            exception_recall="Correct exceptions / all exceptions the key expects (from engine.key_metrics)."))


def structural_summary(out):
    """Part B facts and exception accounting (does not need a key)."""
    res, bb = out["res"], out["bb"]
    exc = res[res["status"] == "exception"]
    by = (exc.groupby("outcome").agg(count=("payment_id", "size"), amount=("amount", "sum")).reset_index()
          if len(exc) else pd.DataFrame(columns=["outcome", "count", "amount"]))
    by["amount"] = by["amount"].round(2)
    orphan = bb[bb["bucket"].isin(["orphan", "unexplained_settlement"])]
    return dict(unmatched_payments=int(len(exc)), unmatched_payment_amount=_amount(exc["amount"]),
                unmatched_bank=int(len(orphan)), unmatched_bank_amount=_amount(orphan["amount"]),
                duplicates=int((bb["bucket"] == "duplicate").sum()), by_outcome=by)
