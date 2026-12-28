"""Evidence inspector and audit trail. Every value is read from the engine output of the current run."""
import time
from decimal import Decimal

import pandas as pd


def _sum(series):
    import engine
    return sum((engine.D(x) for x in series), Decimal("0"))


def evidence(out):
    res, bb, bank, pay, m = out["res"], out["bb"], out["bank"], out["pay"], out["manifest"]
    matched, exc = res[res["status"] == "matched"], res[res["status"] == "exception"]
    totals = [("Payment value (all payments)", _sum(pay["amount"])),
              ("  of which matched", _sum(matched["amount"])), ("  of which open exceptions", _sum(exc["amount"])),
              ("Bank statement total (all rows)", _sum(bank["amount"]))]
    for b in ("matched", "settlement", "mismatch", "duplicate", "orphan", "unexplained_settlement"):
        sub = bb[bb["bucket"] == b]
        if len(sub):
            totals.append((f"  bank rows in bucket '{b}'", _sum(sub["amount"])))
    counts = [("Payment records", len(pay)), ("Bank rows", len(bank)), ("Matched payments", len(matched)),
              ("Open exceptions", len(exc)), ("Duplicate bank rows", int(bank["dup"].sum())),
              ("AI proposals", len(out["props"])), ("Proposals rejected by verifier", int((out["props"]["verdict"] == "rejected").sum()))]
    ck = out["checks"]
    tally = ck["status"].value_counts().to_dict()
    hashes = [(k, v) for k, v in m["input_sha256"].items()] + [("proposals", m["proposals_sha256"]),
                                                              ("results", m["result_sha256"]), ("certificate", m["certificate_sha256"])]
    return dict(totals=totals, counts=counts, hashes=hashes, tally=tally, status=out["status"], reasons=out["reasons"],
                rules=m["rules"])


def recompute(out):
    """Run the matcher again on the same prepared inputs and compare the result hash with the certificate."""
    import engine
    t0 = time.perf_counter()
    res2 = engine.core(out["pay"], out["bank"], out["settle"], out["params"])[0]
    h = engine.result_hash(res2)
    return dict(hash=h, expected=out["manifest"]["result_sha256"], same=(h == out["manifest"]["result_sha256"]),
                seconds=time.perf_counter() - t0)


def audit_events(out):
    """Sequence of reconciliation, validation and certification events, with the evidence each one produced.

    The engine times only matching and verification, so only those durations are shown; the run
    timestamp comes from the dashboard (out['ran_at']) when available.
    """
    res, props, ck, m, bank = out["res"], out["props"], out["checks"], out["manifest"], out["bank"]
    acc, rej = int((props["verdict"] == "accepted").sum()), int((props["verdict"] == "rejected").sum())
    kinds = props["kind"].value_counts().to_dict()
    tally = ck["status"].value_counts().to_dict()
    ran = out.get("ran_at")
    t_match, t_ver = out["t_match"], out["t_verify"]
    ev = [
        ("Inputs received and fingerprinted", f"{len(out['pay']):,} payment rows, {len(bank):,} bank rows; "
         + ", ".join(f"{k} {v[:10]}..." for k, v in m["input_sha256"].items()), "app.py -> read_csv(); engine.py -> sha()", None),
        ("Inputs normalised", f"ids trimmed and upper-cased, amounts rounded, dates normalised; {int(bank['dup'].sum())} duplicate bank rows flagged",
         "engine.py -> prepare()", None),
        ("AI layer made proposals", f"{len(props):,} proposals: " + ", ".join(f"{k} {v}" for k, v in kinds.items()), "engine.py -> propose()", t_match),
        ("Verifier decided each proposal", f"{acc:,} accepted, {rej:,} rejected" + (
            "; rejection reasons: " + ", ".join(f"{k} ({v})" for k, v in props[props['verdict'] == 'rejected']['reason'].value_counts().items()) if rej else ""),
         "engine.py -> verify_proposals()", None),
        ("Report assembled", f"{int((res['status'] == 'matched').sum()):,} matched, {int((res['status'] == 'exception').sum()):,} exceptions; "
         "every bank row placed in one bucket", "engine.py -> assemble(), bucket_bank()", None),
        ("Independent checks run", f"{len(ck)} checks: " + ", ".join(f"{k} {v}" for k, v in tally.items()),
         "engine.py -> verification_suite()", t_ver),
        ("Certification gate decided", f"{out['status']}" + (f" ({'; '.join(out['reasons'])})" if out["reasons"] else " (no failing required check)"),
         "engine.py -> certify()", None),
        ("Certificate sealed", f"certificate SHA-256 {m['certificate_sha256'][:16]}...", "engine.py -> run_all()", None)]
    rows = [dict(step=i + 1, event=e, evidence=d, code=c,
                 duration=("-" if t is None else f"{t:.2f} s"),
                 run_time=(str(ran) if (i == 0 and ran is not None) else "")) for i, (e, d, c, t) in enumerate(ev)]
    return pd.DataFrame(rows)
