"""Verifier-first reconciliation engine.

AI layer      : propose()          -> proposed matches with confidence + evidence
Verifier      : verify_proposals() + verification_suite()  (Decimal arithmetic, own rules)
Gate          : certify()          -> decides from the checks only; the AI cannot override it
"""
import hashlib
import json
import time
from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd

DEFAULTS = dict(fee_pct=3.0, day_window=2, sla_days=3, settle_prefix="SETL", max_unresolved=0)


def D(x):
    return Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def df_hash(df):
    return sha(df.sort_index(axis=1).to_csv(index=False).encode())


# ---------------------------------------------------------------- 2. preprocessing
def prepare(pay, bank, settle=None):
    pay = pay.copy()
    pay["payment_id"] = pay["payment_id"].astype(str).str.strip().str.upper()
    pay["amount"] = pay["amount"].astype(float).round(2)
    pay["date"] = pd.to_datetime(pay["date"]).dt.normalize()
    bank = bank.copy()
    bank["payment_id"] = bank["payment_id"].astype(str).str.strip().str.upper()
    bank["amount"] = bank["amount"].astype(float).round(2)
    bank["date"] = pd.to_datetime(bank["date"]).dt.normalize()
    bank["row_id"] = np.arange(len(bank))
    bank["dup"] = bank.duplicated("payment_id", keep="first")
    if settle is not None:
        settle = settle.copy()
        settle["settlement_id"] = settle["settlement_id"].astype(str).str.strip().str.upper()
        settle["payment_id"] = settle["payment_id"].astype(str).str.strip().str.upper()
        settle["amount"] = settle["amount"].astype(float).round(2)
        settle["fee"] = settle["fee"].astype(float).round(2)
    return pay, bank, settle


# ---------------------------------------------------------------- 3. AI reconciliation agent
def osa(a, b):
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            c = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


def canon(s):
    """Id without the gateway prefix, so a dropped 'pay_' is not counted as an edit."""
    return s[4:] if s.startswith("PAY_") else s


def id_dist(a, b):
    return osa(canon(a), canon(b))


def explain(kind, **k):
    """Root-cause text. Deterministic text today; a possible future extension point."""
    if kind == "missing":
        t = "No bank credit with this ID and no candidate with matching evidence. Likely not yet settled, failed, or refunded."
        if k.get("n"):
            t += f" {k['n']} bank rows fit on amount and date, but amount and date alone are not evidence."
        if k.get("lost"):
            t += " The only bank row with id evidence belongs to a stronger match."
        return t
    if kind == "amount_mismatch":
        pct = 100 * abs(k["diff"]) / max(k["amount"], 1)
        side = "short" if k["diff"] > 0 else "over"
        return f"Bank credit is Rs {abs(k['diff']):,.2f} {side} ({pct:.1f}%), beyond the fee limit. Possible partial payment, chargeback or wrong amount."
    if kind == "rejected":
        return "A candidate bank row fits on amount and date, but there is no independent evidence it belongs to this payment."
    if kind == "referred":
        return (f"Referred to a person: {k['n']} bank rows carry equally strong id evidence for this payment "
                "(or compete with another payment for the same row). The system will not guess.")
    if kind == "settlement_mismatch":
        return "Settlement proposal failed the verifier's settlement-mathematics check."
    return ""


def _fee_ok(diff, amount, fee_pct):
    """Fee gap within the limit, in Decimal (same arithmetic as the verifier)."""
    return D(0) <= D(diff) <= D(fee_pct) / 100 * D(amount)


def propose(pay, bank, settle, p):
    fee, win, pre = p["fee_pct"], p["day_window"], p["settle_prefix"]
    props, cls = [], {}
    b = bank[~bank["dup"]]
    by_id = dict(zip(b["payment_id"], b["row_id"]))
    brow = b.set_index("row_id")
    pay_ids = set(pay["payment_id"])
    used_b, claimed = set(), set()

    if settle is not None:
        for sid, g in settle.groupby("settlement_id"):
            if sid in by_id:
                props.append(dict(kind="settlement", payment_ids=list(g["payment_id"]), bank_row=by_id[sid],
                                  settlement_id=sid, confidence=0.99,
                                  evidence=[f"{len(g)} payments listed under {sid} in the settlement report",
                                            "bank credit carries the same settlement id"]))
                used_b.add(by_id[sid]); claimed.update(g["payment_id"])

    pend = []
    for r in pay.itertuples(index=False):
        if r.payment_id in claimed:
            continue
        if r.payment_id in by_id and by_id[r.payment_id] not in used_b:
            rid = by_id[r.payment_id]
            diff = round(r.amount - brow.at[rid, "amount"], 2)
            days = abs((r.date - brow.at[rid, "date"]).days)
            if _fee_ok(diff, r.amount, fee) and days <= win:
                exact = diff == 0 and days == 0
                props.append(dict(kind="id_exact" if exact else "id_tolerant", payment_ids=[r.payment_id],
                                  bank_row=rid, settlement_id="", confidence=0.99 if exact else 0.97,
                                  evidence=["transaction id identical", f"fee gap Rs {diff:.2f}", f"date gap {days}d"]))
                used_b.add(rid)
            else:
                cls[r.payment_id] = ("amount_mismatch", explain("amount_mismatch", diff=diff, amount=r.amount), rid)
                used_b.add(rid)
        else:
            pend.append(r)

    free = b[~b["payment_id"].isin(pay_ids) & ~b["payment_id"].str.startswith(pre) & ~b["row_id"].isin(used_b)]
    fa, fd, fi, fr = (free["amount"].to_numpy(), free["date"].to_numpy("datetime64[D]"),
                      free["payment_id"].to_numpy(), free["row_id"].to_numpy())

    def cands(r):
        dif = np.round(r.amount - fa, 2)
        dd = np.abs((fd - np.datetime64(r.date, "D")).astype(int))
        ok = (dif >= 0) & (dif <= fee / 100 * r.amount + 0.005) & (dd <= win)
        return [(fr[i], fi[i], dif[i], dd[i]) for i in np.flatnonzero(ok)
                if fr[i] not in used_b and _fee_ok(float(dif[i]), r.amount, fee)]

    # 1) every pending payment: which fitting bank rows carry id evidence (<= 2 edits)?
    edges, rest = {}, []
    for r in pend:
        ev = []
        for rid, bid, dif, dd in cands(r):
            d = id_dist(r.payment_id, bid)
            if d <= 2:
                ev.append((d, int(dd), int(rid), bid, float(dif)))
        if ev:
            edges[r.payment_id] = sorted(ev)
        else:
            rest.append(r)

    # 2) resolve competition: accept a pair only when it is the strictly best choice
    #    for the payment AND for the bank row. Repeat, because each accepted pair frees others.
    taken, matched_here = set(), {}
    changed = True
    while changed:
        changed = False
        best_for_bank = {}
        for pid, ev in edges.items():
            if pid in matched_here:
                continue
            for e in ev:
                if e[2] not in taken:
                    best_for_bank.setdefault(e[2], []).append(((e[0], e[1]), pid))
        accept = []
        for pid, ev in edges.items():
            if pid in matched_here:
                continue
            live = [e for e in ev if e[2] not in taken]
            if not live:
                continue
            top = live[0]
            if len(live) > 1 and (live[1][0], live[1][1]) == (top[0], top[1]):
                continue
            comp = sorted(best_for_bank[top[2]])
            if len(comp) > 1 and comp[1][0] == comp[0][0]:
                continue
            if comp[0][1] != pid:
                continue
            accept.append((pid, top))
        for pid, e in accept:
            d, dd, rid, bid, dif = e
            note = ("same id once the gateway prefix is removed" if d == 0
                    else f"bank id {bid} differs from {pid} by {d} edit(s)")
            props.append(dict(kind="fuzzy_id", payment_ids=[pid], bank_row=rid, settlement_id="",
                              confidence=0.93 if d == 0 else (0.9 if d == 1 else 0.8),
                              evidence=[note, f"fee gap Rs {dif:.2f}", f"date gap {dd}d",
                                        "strictly best choice for both the payment and the bank row"]))
            matched_here[pid] = rid; taken.add(rid); used_b.add(rid)
            changed = True

    for pid, ev in edges.items():
        if pid in matched_here:
            continue
        live = [e for e in ev if e[2] not in taken]
        if live:
            cls[pid] = ("referred", explain("referred", n=len(live)), None)
        else:
            cls[pid] = ("missing", explain("missing", lost=True), None)

    # 3) no id evidence at all: amount and date alone are never enough
    for r in rest:
        c = [x for x in cands(r) if x[0] not in used_b]
        if len(c) == 1:
            rid, bid, dif, dd = c[0]
            props.append(dict(kind="fuzzy_amount", payment_ids=[r.payment_id], bank_row=rid, settlement_id="",
                              confidence=0.5,
                              evidence=[f"amount and date fit bank row {bid}", "no id similarity", "no other evidence"]))
        elif len(c) > 1:
            cls[r.payment_id] = ("missing", explain("missing", n=len(c)), None)
        else:
            cls[r.payment_id] = ("missing", explain("missing"), None)
    for i, pr in enumerate(props):
        pr["proposal_id"] = f"PR{i + 1:04d}"
    return props, cls


# ---------------------------------------------------------------- 4. independent verifier
def verify_proposals(props, pay, bank, settle, p):
    fee, win = D(p["fee_pct"]), p["day_window"]
    pay_i = pay.set_index("payment_id")
    bank_i = bank.set_index("row_id")
    used_b, used_p, accepted, out = set(), set(), {}, []
    order = {"settlement": 0, "id_exact": 1, "id_tolerant": 1, "fuzzy_id": 2, "fuzzy_amount": 3}
    for pr in sorted(props, key=lambda x: order[x["kind"]]):
        why = ""
        rid, pids = pr["bank_row"], pr["payment_ids"]
        if rid in used_b or any(x in used_p for x in pids):
            why = "bank row or payment already used by another accepted match"
        elif pr["kind"] == "fuzzy_amount":
            why = "amount and date alone are not evidence"
        elif pr["kind"] == "settlement":
            lines = settle[settle["settlement_id"] == pr["settlement_id"]]
            net = Decimal("0")
            for ln in lines.itertuples(index=False):
                if ln.payment_id not in pay_i.index:
                    why = f"settlement line {ln.payment_id} has no payment"; break
                if D(ln.amount) != D(pay_i.at[ln.payment_id, "amount"]):
                    why = f"line amount differs from payment {ln.payment_id}"; break
                if not (D(0) <= D(ln.fee) <= fee / 100 * D(ln.amount)):
                    why = f"fee on {ln.payment_id} outside limit"; break
                net += D(ln.amount) - D(ln.fee)
            if not why and net != D(bank_i.at[rid, "amount"]):
                why = f"expected net Rs {net} but bank credit is Rs {D(bank_i.at[rid, 'amount'])}"
        else:
            pid = pids[0]
            diff = D(pay_i.at[pid, "amount"]) - D(bank_i.at[rid, "amount"])
            days = abs((pay_i.at[pid, "date"] - bank_i.at[rid, "date"]).days)
            bid = bank_i.at[rid, "payment_id"]
            if not (D(0) <= diff <= fee / 100 * D(pay_i.at[pid, "amount"])):
                why = f"fee gap Rs {diff} outside limit"
            elif days > win:
                why = f"date gap {days}d outside window"
            elif pr["kind"] in ("id_exact", "id_tolerant") and bid != pid:
                why = "ids differ"
            elif pr["kind"] == "fuzzy_id" and id_dist(pid, bid) > 2:
                why = "ids not close enough"
        pr = dict(pr, verdict="rejected" if why else "accepted", reason=why)
        out.append(pr)
        if not why:
            used_b.add(rid); used_p.update(pids)
            for x in pids:
                accepted[x] = pr
    if not out:  # no proposals at all (for example when nothing resembles a match): keep the table's columns
        cols = ["kind", "payment_ids", "bank_row", "settlement_id", "confidence", "evidence", "proposal_id", "verdict", "reason"]
        return accepted, pd.DataFrame(columns=cols)
    props_df = pd.DataFrame(out).sort_values("proposal_id").reset_index(drop=True)
    return accepted, props_df


def assemble(pay, bank, accepted, cls, props_df, settle, p):
    bank_i = bank.set_index("row_id")
    rows = []
    rej = {}
    for pr in props_df[props_df["verdict"] == "rejected"].itertuples(index=False):
        for x in pr.payment_ids:
            rej[x] = (pr.kind, pr.reason)
    net_of = {}
    if settle is not None:
        for ln in settle.itertuples(index=False):
            net_of[ln.payment_id] = (ln.fee, ln.settlement_id)
    omap = {"id_exact": "exact", "id_tolerant": "tolerant", "fuzzy_id": "fuzzy_id", "settlement": "settlement"}
    for r in pay.itertuples(index=False):
        base = dict(payment_id=r.payment_id, amount=r.amount, date=r.date, bank_amount=np.nan, bank_date=pd.NaT,
                    bank_row=np.nan, settlement_id="", confidence=np.nan, evidence="", status="exception",
                    outcome="", reason="")
        if r.payment_id in accepted:
            pr = accepted[r.payment_id]
            rid = pr["bank_row"]
            base.update(status="matched", outcome=omap[pr["kind"]], bank_row=rid, bank_date=bank_i.at[rid, "date"],
                        confidence=pr["confidence"], evidence="; ".join(pr["evidence"]), reason="verified")
            if pr["kind"] == "settlement":
                fee = net_of[r.payment_id][0]
                base.update(bank_amount=round(r.amount - fee, 2), settlement_id=pr["settlement_id"])
            else:
                base.update(bank_amount=bank_i.at[rid, "amount"])
        elif r.payment_id in rej:
            kind, why = rej[r.payment_id]
            if kind == "settlement":
                base.update(outcome="settlement_mismatch", reason=explain("settlement_mismatch") + f" {why}.")
            else:
                base.update(outcome="missing", reason=explain("missing") + " AI proposed a candidate but the verifier rejected it: " + why + ".")
        elif r.payment_id in cls:
            o, why, rid = cls[r.payment_id]
            base.update(outcome=o, reason=why)
            if rid is not None:
                base.update(bank_amount=bank_i.at[rid, "amount"], bank_date=bank_i.at[rid, "date"], bank_row=rid)
        else:
            base.update(outcome="missing", reason=explain("missing"))
        rows.append(base)
    res = pd.DataFrame(rows)
    return res


def bucket_bank(bank, res, settle, p):
    pre = p["settle_prefix"]
    b = bank.copy()
    bucket = np.full(len(b), "orphan", dtype=object)
    m = res[res["status"] == "matched"]
    one = set(m[m["outcome"] != "settlement"]["bank_row"].astype(int))
    sett = set(m[m["outcome"] == "settlement"]["bank_row"].astype(int))
    mism = set(res[res["outcome"] == "amount_mismatch"]["bank_row"].dropna().astype(int))
    for i, r in enumerate(b.itertuples(index=False)):
        if r.dup: bucket[i] = "duplicate"
        elif r.row_id in one: bucket[i] = "matched"
        elif r.row_id in sett: bucket[i] = "settlement"
        elif r.row_id in mism: bucket[i] = "mismatch"
        elif r.payment_id.startswith(pre): bucket[i] = "unexplained_settlement"
    b["bucket"] = bucket
    return b


def core(pay, bank, settle, p):
    props, cls = propose(pay, bank, settle, p)
    accepted, props_df = verify_proposals(props, pay, bank, settle, p)
    res = assemble(pay, bank, accepted, cls, props_df, settle, p)
    bb = bucket_bank(bank, res, settle, p)
    props_df["payment_ids"] = props_df["payment_ids"].apply(lambda x: ",".join(x))
    props_df["evidence"] = props_df["evidence"].apply(lambda x: "; ".join(x))
    return res, bb, props_df


# ---------------------------------------------------------------- journal suggestions
def suggest_entries(res, bank_b):
    out = []
    for r in res[res["status"] == "exception"].itertuples(index=False):
        if r.outcome == "amount_mismatch":
            diff = D(r.amount) - D(r.bank_amount)
            out.append((r.payment_id, f"Dr Bank {D(r.bank_amount)} | Dr Suspense (short settlement) {diff} | Cr Receivable {D(r.amount)}"))
        elif r.outcome == "missing":
            out.append((r.payment_id, "No entry. Hold receivable open and chase gateway if overdue."))
        else:
            out.append((r.payment_id, "No entry until a person resolves the match."))
    for r in bank_b[bank_b["bucket"] == "orphan"].itertuples(index=False):
        out.append((f"BANK#{r.row_id} {r.payment_id}", f"Dr Bank {D(r.amount)} | Cr Unidentified receipts (suspense) {D(r.amount)}"))
    for r in bank_b[bank_b["bucket"] == "duplicate"].itertuples(index=False):
        out.append((f"BANK#{r.row_id} {r.payment_id}", f"Reverse duplicate credit: Dr Suspense {D(r.amount)} | Cr Bank {D(r.amount)} (after bank confirms)"))
    return pd.DataFrame(out, columns=["item", "suggested_entry"])


# ---------------------------------------------------------------- 4b. verification suite
def result_hash(res):
    cols = ["payment_id", "amount", "date", "status", "outcome", "bank_amount", "bank_date", "bank_row", "settlement_id"]
    return df_hash(res[cols].sort_values("payment_id").reset_index(drop=True).astype(str))


def verification_suite(pay, bank, settle, bal, res, bb, props_df, p, rerun_hash, in_hashes):
    ck = []
    def add(proof, name, sev, status, detail, failed=""):
        ck.append(dict(proof=proof, check=name, severity=sev, status=status, detail=detail, failed=failed))

    # Row conservation (proof 2)
    n_ok = len(res) == len(pay) and res["payment_id"].is_unique and set(res["payment_id"]) == set(pay["payment_id"])
    add("2 Row conservation", "Every payment accounted for exactly once", "critical", "PASS" if n_ok else "FAIL",
        f"{len(pay)} in, {len(res)} out")
    ids = bb["row_id"].tolist()
    b_ok = len(ids) == len(bank) and len(set(ids)) == len(bank) and set(ids) == set(bank["row_id"])
    cnt = bb["bucket"].value_counts().to_dict()
    add("2 Row conservation", "Every bank row in exactly one bucket", "critical", "PASS" if b_ok else "FAIL",
        f"{len(bank)} rows: " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())))
    pv = sum(D(x) for x in pay["amount"])
    mv = sum(D(x) for x in res[res["status"] == "matched"]["amount"]) + sum(D(x) for x in res[res["status"] == "exception"]["amount"])
    add("2 Row conservation", "Payment value = matched + exception value (Decimal)", "critical",
        "PASS" if pv == mv else "FAIL", f"Rs {pv:,.2f}")
    bv = sum(D(x) for x in bank["amount"])
    bsum = sum(D(x) for x in bb["amount"])
    add("2 Row conservation", "Bank value across buckets = bank statement total", "critical",
        "PASS" if bv == bsum else "FAIL", f"Rs {bv:,.2f}")

    # Match verification
    bank_i = bank.set_index("row_id")
    m1 = res[(res["status"] == "matched") & (res["outcome"] != "settlement")]
    bad = []
    fee = D(p["fee_pct"])
    for r in m1.itertuples(index=False):
        diff = D(r.amount) - D(bank_i.at[int(r.bank_row), "amount"])
        days = abs((r.date - bank_i.at[int(r.bank_row), "date"]).days)
        if not (D(0) <= diff <= fee / 100 * D(r.amount)) or days > p["day_window"]:
            bad.append(r.payment_id)
    add("Match verification", "Every 1:1 match re-checked: amount, fee limit, date window", "critical",
        "PASS" if not bad else "FAIL", f"{len(m1)} matches checked, {len(bad)} failed", ",".join(bad[:20]))
    reuse = m1["bank_row"].duplicated().sum()
    add("Match verification", "No bank row used by two payments", "critical", "PASS" if reuse == 0 else "FAIL", f"{int(reuse)} reused")
    fz = res[res["outcome"] == "fuzzy_id"]
    badf = [r.payment_id for r in fz.itertuples(index=False)
            if id_dist(bank_i.at[int(r.bank_row), "payment_id"], r.payment_id) > 2]
    add("Match verification", "Every fuzzy match has independent id evidence", "critical",
        "PASS" if not badf else "FAIL", f"{len(fz)} fuzzy matches, {len(badf)} without evidence", ",".join(badf[:20]))
    exc_bad = []
    bank_ids = set(bank[~bank["dup"]]["payment_id"])
    for r in res[res["outcome"] == "missing"].itertuples(index=False):
        if r.payment_id in bank_ids: exc_bad.append(r.payment_id)
    for r in res[res["outcome"] == "amount_mismatch"].itertuples(index=False):
        diff = D(r.amount) - D(r.bank_amount)
        days = abs((r.date - r.bank_date).days)
        if D(0) <= diff <= fee / 100 * D(r.amount) and days <= p["day_window"]: exc_bad.append(r.payment_id)
    add("Match verification", "Reported exceptions re-confirmed (missing really absent, mismatch really outside limits)",
        "critical", "PASS" if not exc_bad else "FAIL", f"{len(exc_bad)} wrongly reported", ",".join(exc_bad[:20]))
    add("Match verification", "Duplicate bank rows detected and kept out of matching", "info", "PASS",
        f"{int(bank['dup'].sum())} duplicate rows, {int((bb['bucket'] == 'orphan').sum())} orphan rows")

    # Settlement mathematics (proof 1)
    sett_rows = bb[bb["bucket"].isin(["settlement", "unexplained_settlement"])]
    if settle is None and len(sett_rows) == 0:
        add("1 Settlement maths", "Expected settlement = bank credit", "critical", "N/A", "no settlement data")
    else:
        failed = []
        if settle is not None:
            pay_i = pay.set_index("payment_id")
            by_id = {r.payment_id: r for r in bank[~bank["dup"]].itertuples(index=False)}
            for sid, g in settle.groupby("settlement_id"):
                if sid not in by_id:
                    failed.append(f"{sid}: no bank credit"); continue
                net = sum(D(a) - D(f) for a, f in zip(g["amount"], g["fee"]))
                if net != D(by_id[sid].amount):
                    failed.append(f"{sid}: expected {net} bank {D(by_id[sid].amount)} (diff {net - D(by_id[sid].amount)})")
                miss = [x for x in g["payment_id"] if x not in pay_i.index]
                if miss: failed.append(f"{sid}: unknown payments {miss[:3]}")
            ns = settle["settlement_id"].nunique()
        else:
            ns = 0
        add("1 Settlement maths", "Expected settlement (sum of amount - fee) = bank credit to the paisa", "critical",
            "PASS" if not failed else "FAIL", f"{ns} settlements checked, {len(failed)} failed", " | ".join(failed[:10]))
        unexp = int((bb["bucket"] == "unexplained_settlement").sum())
        add("1 Settlement maths", "Every settlement-style bank credit is explained by a settlement report", "evidence",
            "PASS" if unexp == 0 else "FAIL", f"{unexp} unexplained credits")

    # Continuity (proof 3)
    if bal is None:
        add("3 Accounting continuity", "Opening + credits = closing; closing(day) = opening(next day)", "critical", "N/A", "no balances file")
    else:
        b = bal.sort_values("date").reset_index(drop=True)
        credits = bank.groupby("date")["amount"].apply(lambda s: sum(D(x) for x in s)).to_dict()
        fails = []
        for i, r in enumerate(b.itertuples(index=False)):
            if D(r.opening_balance) + credits.get(r.date, Decimal("0")) != D(r.closing_balance):
                fails.append(f"{r.date.date()}: opening+credits != closing")
            if i > 0 and D(b.at[i - 1, "closing_balance"]) != D(r.opening_balance):
                fails.append(f"{r.date.date()}: opening != previous closing")
        add("3 Accounting continuity", "Opening + credits = closing; closing(day) = opening(next day)", "critical",
            "PASS" if not fails else "FAIL", f"{len(b)} days checked, {len(fails)} breaks", " | ".join(fails[:10]))
        uncovered = sorted(set(bank["date"]) - set(b["date"]))
        add("3 Accounting continuity", "Balances cover every bank statement date", "evidence",
            "PASS" if not uncovered else "FAIL", f"{len(uncovered)} dates uncovered")

    # SLA aging (proof 4)
    as_of = max(pay["date"].max(), bank["date"].max())
    pending = res[res["outcome"].isin(["missing", "referred"])]
    age = np.busday_count(pending["date"].values.astype("datetime64[D]"), np.datetime64(as_of, "D")) if len(pending) else np.array([])
    over = int((age > p["sla_days"]).sum()) if len(pending) else 0
    add("4 SLA aging", f"Pending items older than {p['sla_days']} business days (as of {as_of.date()})", "info",
        "PASS" if over == 0 else "FLAG", f"{len(pending)} pending, {over} overdue, {len(pending) - over} within SLA")

    # Unresolved items (evidence)
    un = res[res["outcome"].isin(["referred", "settlement_mismatch"])]
    rej = int((props_df["verdict"] == "rejected").sum())
    add("Evidence", f"Unresolved items (referred to a person, failed settlements) <= {p['max_unresolved']}",
        "evidence", "PASS" if len(un) <= p["max_unresolved"] else "FAIL",
        f"{len(un)} unresolved; AI proposals rejected by verifier: {rej}", ",".join(un["payment_id"].head(20)))

    # Crypto (proof 5)
    h1 = result_hash(res)
    add("5 Audit trail", "Re-running everything from the same inputs gives identical output hash", "critical",
        "PASS" if h1 == rerun_hash else "FAIL", f"SHA-256 {h1[:16]}...")
    add("5 Audit trail", "Inputs and rules fingerprinted", "info", "PASS",
        ", ".join(f"{k} {v[:8]}" for k, v in in_hashes.items()))
    return pd.DataFrame(ck)


# ---------------------------------------------------------------- 5. certification gate
def certify(checks):
    crit = checks[(checks["severity"] == "critical") & (checks["status"] == "FAIL")]
    evid = checks[(checks["severity"] == "evidence") & (checks["status"] == "FAIL")]
    if len(crit):
        return "BLOCKED", list(crit["check"])
    if len(evid):
        return "UNVERIFIED", list(evid["check"])
    return "AUTO-CERTIFIED", []


# ---------------------------------------------------------------- pipeline
def run_all(pay_raw, bank_raw, settle_raw, bal_raw, p, file_bytes):
    p = {**DEFAULTS, **p}
    t0 = time.perf_counter()
    pay, bank, settle = prepare(pay_raw, bank_raw, settle_raw)
    bal = None
    if bal_raw is not None:
        bal = bal_raw.copy(); bal["date"] = pd.to_datetime(bal["date"]).dt.normalize()
    t_match0 = time.perf_counter()
    res, bb, props_df = core(pay, bank, settle, p)
    t_match = time.perf_counter() - t_match0
    t_ver0 = time.perf_counter()
    rerun = result_hash(core(pay, bank, settle, p)[0])
    in_hashes = {k: sha(v) for k, v in file_bytes.items()}
    in_hashes["rules"] = sha(json.dumps(p, sort_keys=True).encode())
    checks = verification_suite(pay, bank, settle, bal, res, bb, props_df, p, rerun, in_hashes)
    status, reasons = certify(checks)
    t_ver = time.perf_counter() - t_ver0
    m = res[res["status"] == "matched"]
    manifest = dict(status=status, reasons=reasons, rules=p, input_sha256=in_hashes, result_sha256=result_hash(res),
                    proposals_sha256=df_hash(props_df), counts=dict(payments=len(pay), matched=len(m),
                    exceptions=int((res["status"] == "exception").sum())),
                    checks=checks.to_dict("records"))
    manifest["certificate_sha256"] = sha(json.dumps(manifest, sort_keys=True, default=str).encode())
    return dict(pay=pay, bank=bank, settle=settle, res=res, bb=bb, props=props_df, checks=checks, status=status,
                reasons=reasons, manifest=manifest, entries=suggest_entries(res, bb),
                t_match=t_match, t_verify=t_ver, t_total=time.perf_counter() - t0, params=p)


def key_metrics(res, key):
    k = key.copy(); k.columns = [c.strip().lower() for c in k.columns]
    k["payment_id"] = k["payment_id"].astype(str).str.strip().str.upper()
    j = res.merge(k[["payment_id", "category"]], on="payment_id", how="left")
    j["expected"] = np.where(j["category"].isin(["missing", "big_diff"]), "exception", "matched")
    pm, pe = j["status"] == "matched", j["status"] == "exception"
    em, ee = j["expected"] == "matched", j["expected"] == "exception"
    wrong = int((pm & ee).sum())
    tp = int((pe & ee).sum())
    return dict(wrong=wrong, wrong_rate=wrong / max(int(pm.sum()), 1), precision=tp / max(int(pe.sum()), 1),
                recall=tp / max(int(ee.sum()), 1), accuracy=float((pm == em).mean()), joined=j)
