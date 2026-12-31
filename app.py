import hashlib
import io
import json
import uuid
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

import audit
import auth
import engine
import ui


st.set_page_config(page_title="AI Finance Controller", page_icon=":material/sync_alt:", layout="wide", initial_sidebar_state="expanded")
ui.inject_css()
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"


def data_file(name):
    """Sample and demo data live in data/. A file left in the project root is still found, so older checkouts keep working."""
    return DATA_DIR / name if (DATA_DIR / name).exists() else ROOT / name


SCENARIOS = {"Clean batch (should certify)": "_ok",
             "Messy batch (needs review)": "_hold",
             "Faulty batch (should be blocked)": "_bad"}
SLOTS = [("payments", "payments.csv", "payment_id, amount, date", True), ("bank", "bank.csv", "payment_id, amount, date", True),
         ("settlement", "Settlement report", "settlement_id, payment_id, amount, fee", False),
         ("balances", "Bank balances", "date, opening_balance, closing_balance", False),
         ("key", "Answer key", "enables accuracy metrics", False)]
DEFAULTS = dict(src_mode="Upload my files", scen=list(SCENARIOS)[0], fee_pct=3.0, day_window=2, sla_days=3, max_unres=0,
                f_status=["matched", "exception"], f_outcome=None, f_date=None, f_search="", page="dashboard", inputs={}, up_gen=0, reviewer="reviewer")
# widget values that must survive moving between pages (Streamlit forgets widgets that are not drawn on the current page)
PERSIST = ["src_mode", "scen", "fee_pct", "day_window", "sla_days", "max_unres", "f_status", "f_outcome", "f_date", "f_search",
           "pk_verdict", "reviewer", "rv_pid", "rv_decision", "au_events", "au_verdict", "au_outcome", "about_scen", "about_pid", "about_n", "about_only", "about_section"]


ss = st.session_state
for k, v in DEFAULTS.items():
    if v is not None:
        ss.setdefault(k, v)
for k in PERSIST:
    if k in ss:
        ss[k] = ss[k]


try:  # keep the page across browser refreshes
    qp = st.query_params.get("page")
    if "page_init" not in ss:
        ss["page_init"] = True
        if qp in ui.PAGES:
            ss["page"] = qp
except Exception:
    pass


def go(pid):
    ss["page"] = pid


# ---------------------------------------------------------------- audit trail helpers
def alog():
    if "audit" not in ss:
        ss["audit"] = audit.Log(audit.default_path(ROOT))
        ss["session_id"] = uuid.uuid4().hex[:8]
        ss["audit"].add("system", "session_started", "", {"app": ui.APP_NAME + " " + ui.APP_VERSION}, ss["session_id"])
    return ss["audit"]


def actor():
    return (ss.get("reviewer") or "").strip() or "reviewer"


def log(who, action, target="", detail=None):
    return alog().add(who, action, target, detail, ss.get("session_id", ""))


def log_export(what):
    log(actor(), "export", what, {"run_id": ss.get("run_id", "")})


def dl(label, data, name, mime, **k):
    """st.download_button that also writes an 'export' event to the audit log."""
    st.download_button(label, data, name, mime, on_click=log_export, args=(name,), **k)


RULE_KEYS = ("fee_pct", "day_window", "sla_days", "max_unres")
ss.setdefault("_rules_logged", {})


def rule_changed(key):
    old, new = ss["_rules_logged"].get(key, DEFAULTS[key]), ss[key]
    if old != new:
        log(actor(), "rules_changed", key, {"from": old, "to": new})
        ss["_rules_logged"][key] = new


def reviewer_changed():
    old, new = ss.get("_reviewer_logged", DEFAULTS["reviewer"]), actor()
    if old != new:
        log(new, "reviewer_changed", "", {"from": old, "to": new})
        ss["_reviewer_logged"] = new


REVIEW = {"Approve suggested entry": "approved", "Reject": "rejected", "Escalate to a senior reviewer": "escalated"}


# ---------------------------------------------------------------- login (prototype)
def can_act():
    return ss.get("user", {}).get("role") in ("admin", "reviewer")


def finish_login(user):
    ss["user"] = user
    ss["reviewer"] = ss["_reviewer_logged"] = user["username"]
    log(user["username"], "login", "", {"role": user["role"]})


def sign_out():
    log(actor(), "logout")
    for k in ("user", "out", "run_id"):
        ss.pop(k, None)
    ss["reviewer"] = DEFAULTS["reviewer"]


def page_login():
    users = auth.Users(ROOT)
    st.markdown("## AI Finance Controller")
    if users.empty():
        st.info("First run: create the administrator account.")
        with st.form("first_admin"):
            u = st.text_input("Administrator username")
            p = st.text_input("Password (8+ characters)", type="password")
            submit = st.form_submit_button("Create administrator", type="primary")
        if submit:
            ok, msg = users.create(u, p, "admin")
            if ok:
                finish_login(dict(username=msg, role="admin"))
                st.rerun()
            st.error(msg)
        return
    t1, t2 = st.tabs(["Sign in", "Create account"])
    with t1:
        with st.form("signin"):
            u = st.text_input("Username")
            p = st.text_input("Password", type="password")
            submit = st.form_submit_button("Sign in", type="primary")
        if submit:
            user, msg = users.sign_in(u, p)
            if user:
                finish_login(user)
                st.rerun()
            log("system", "login_failed", u.strip().lower())
            st.error(msg)
    with t2:
        with st.form("signup"):
            u = st.text_input("Choose a username")
            p = st.text_input("Choose a password (8+ characters)", type="password")
            submit = st.form_submit_button("Create account")
        if submit:
            ok, msg = users.create(u, p, "viewer")
            if ok:
                st.success("Account created with the read-only viewer role. Sign in now.")
            else:
                st.error(msg)


def submit_review(pid, decision, outcome, amount, entry):
    note = (ss.get("rv_note") or "").strip()
    if REVIEW[decision] != "approved" and not note:
        ss["rv_msg"] = "Add a short note: a rejection or escalation needs a reason."
        return
    log(actor(), "exception_review", pid, {"decision": REVIEW[decision], "note": note, "outcome": outcome, "amount": amount,
                                           "suggested_entry": entry, "run_id": ss.get("run_id", "")})
    ss["rv_note"] = ""
    ss["rv_msg"] = f"Recorded: {REVIEW[decision]} for {pid}."


def read_csv(file, name, need):
    df = pd.read_csv(file)
    df.columns = [c.strip().lower() for c in df.columns]
    if not set(need).issubset(df.columns):
        raise ValueError(f"{name} needs columns {need}. Found: {list(df.columns)}")
    return df


def run_summary(out):
    """Whole-run counts for the certification summary (not affected by the filters)."""
    res, pay, bank = out["res"], out["pay"], out["bank"]
    sla = out["params"]["sla_days"]
    pending = res[res["outcome"].isin(["missing", "referred"])]
    as_of = max(pay["date"].max(), bank["date"].max())
    if len(pending):
        age = np.busday_count(pending["date"].values.astype("datetime64[D]"), np.datetime64(as_of, "D"))
        overdue = int((age > sla).sum())
    else:
        overdue = 0
    return dict(total=len(res),
                open=int((res["status"] == "exception").sum()),
                missing=int((res["outcome"] == "missing").sum()),
                mismatch=int((res["outcome"] == "amount_mismatch").sum()),
                referred=int((res["outcome"] == "referred").sum()),
                overdue=overdue, as_of=as_of.date(), sla=sla)


# ---------------------------------------------------------------- running the reconciliation (logic unchanged)
def execute_run():
    """Same steps as before: read the inputs, call engine.run_all, compute key metrics, store the result."""
    mode, inputs = ss["src_mode"], ss["inputs"]
    rules = dict(fee_pct=ss["fee_pct"], day_window=ss["day_window"], sla_days=ss["sla_days"], max_unresolved=int(ss["max_unres"]))
    if mode == "Upload my files" and not ("payments" in inputs and "bank" in inputs):
        log(actor(), "run_blocked", mode, {"reason": "payments.csv and bank.csv were not both loaded"})
        st.error("Upload payments.csv and bank.csv first.")
        return False
    if mode == "Upload my files":
        files = "; ".join(f"{s}={n} (sha256 {hashlib.sha256(b).hexdigest()[:12]}, {len(b):,} bytes)" for s, (n, b) in inputs.items())
    else:
        files = "demo scenario: " + ss["scen"]
    log(actor(), "run_started", mode, dict(rules, files=files))
    with st.status("Running reconciliation", expanded=True) as stt:
        try:
            fb = {}
            st.write("Reading and validating inputs")
            if mode == "Upload my files":
                fb["payments"], fb["bank"] = inputs["payments"][1], inputs["bank"][1]
                pay = read_csv(io.BytesIO(fb["payments"]), "payments.csv", ["payment_id", "amount", "date"])
                bank = read_csv(io.BytesIO(fb["bank"]), "bank.csv", ["payment_id", "amount", "date"])
                st_df = bal = key = None
                if "settlement" in inputs:
                    fb["settlement"] = inputs["settlement"][1]
                    st_df = read_csv(io.BytesIO(fb["settlement"]), "settlement report", ["settlement_id", "payment_id", "amount", "fee"])
                if "balances" in inputs:
                    fb["balances"] = inputs["balances"][1]
                    bal = read_csv(io.BytesIO(fb["balances"]), "balances", ["date", "opening_balance", "closing_balance"])
                if "key" in inputs:
                    key = pd.read_csv(io.BytesIO(inputs["key"][1]))
            else:
                sfx = SCENARIOS[ss["scen"]]
                names = {"payments": f"payments{sfx}.csv", "bank": f"bank{sfx}.csv",
                         "settlement": f"settlement{sfx}.csv", "balances": f"balances{sfx}.csv"}
                for k, n in names.items():
                    fb[k] = open(data_file(n), "rb").read()
                pay, bank = pd.read_csv(data_file(names["payments"])), pd.read_csv(data_file(names["bank"]))
                st_df, bal = pd.read_csv(data_file(names["settlement"])), pd.read_csv(data_file(names["balances"]))
                key = pd.read_csv(data_file(f"answer_key{sfx}.csv"))
            st.write(f"Matching {len(pay):,} payments against {len(bank):,} bank rows, then verifying independently")
            params = dict(rules)
            out = engine.run_all(pay, bank, st_df, bal, params, fb)
            out["km"] = engine.key_metrics(out["res"], key) if key is not None else None
            out["ran_at"] = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")
            ss["out"] = out
            res = out["res"]
            ss["f_status"] = ["matched", "exception"]
            ss["f_outcome"] = sorted(res["outcome"].unique())
            ss["f_date"] = (res["date"].min().date(), res["date"].max().date())
            ss["f_search"] = ""
            mf = out["manifest"]
            ss["run_id"] = mf["certificate_sha256"][:12]
            S0 = run_summary(out)
            log("engine", "run_completed", ss["run_id"], dict(
                records=len(res), matched=int((res["status"] == "matched").sum()), exceptions=S0["open"], certification=out["status"],
                t_match=round(out["t_match"], 3), t_verify=round(out["t_verify"], 3), failed_checks=int((out["checks"]["status"] == "FAIL").sum()),
                result_sha256=mf["result_sha256"][:16], certificate_sha256=mf["certificate_sha256"][:16]))
            stt.write(f"Matching took {out['t_match']:.2f} s, verification {out['t_verify']:.2f} s")
            stt.update(label=f"Reconciliation complete: {len(res):,} records", state="complete", expanded=False)
            ss["flash"] = f"Reconciliation complete: {len(res):,} records processed in {out['t_match'] + out['t_verify']:.2f} s."
            return True
        except Exception as ex:
            log("engine", "run_failed", mode, {"error": str(ex)[:300]})
            stt.update(label="Reconciliation failed", state="error")
            st.error(f"Could not run: {ex}")
            return False


def need_run():
    """The polished empty state; returns the stored run or None."""
    out = ss.get("out")
    if out:
        return out
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        ui.empty_state("No reconciliation yet", "Upload payments.csv and bank.csv, or pick a demo batch, then run the reconciliation. Results appear here.")
        b = st.columns([1, 2, 1])
        b[1].button("Go to Data Upload", key="to_upload", type="primary", on_click=go, args=("upload",), **ui.SW)
    return None


# ---------------------------------------------------------------- filters (apply to the dashboard, results and exceptions pages)
def filters(res):
    outcomes = sorted(res["outcome"].unique())
    dmin, dmax = res["date"].min().date(), res["date"].max().date()
    ss.setdefault("f_outcome", outcomes)
    ss.setdefault("f_date", (dmin, dmax))
    with st.expander("Filters", expanded=False):
        c = st.columns([1.2, 1.6, 1.3, 1.3])
        c[0].multiselect("Status", ["matched", "exception"], key="f_status")
        c[1].multiselect("Outcome", outcomes, key="f_outcome")
        c[2].date_input("Date range", min_value=dmin, max_value=dmax, key="f_date")
        c[3].text_input("Search payment ID", key="f_search")
    v = res[res["status"].isin(ss["f_status"]) & res["outcome"].isin(ss["f_outcome"] or outcomes)]
    d = ss["f_date"]
    if isinstance(d, (tuple, list)) and len(d) == 2:
        v = v[(v["date"].dt.date >= d[0]) & (v["date"].dt.date <= d[1])]
    if ss["f_search"]:
        v = v[v["payment_id"].str.contains(ss["f_search"], case=False, na=False)]
    st.caption(f"Showing {len(v):,} of {len(res):,} records")
    return v


def exception_alert(out, S, res, link=True):
    if not S["open"]:
        return
    at_risk = float(res.loc[res["status"] == "exception", "amount"].sum())
    ex = ('<div class="stat-row">' + f'<span><b>{S["open"]:,}</b>open</span><span><b>Rs {at_risk:,.2f}</b>at risk</span>'
          f'<span><b>{S["overdue"]:,}</b>pending beyond {S["sla"]} business days</span>' + "</div>")
    ui.banner("Exceptions need attention", "These payments could not be matched with proof. They are listed with reasons and suggested entries; nothing is posted automatically.",
              "amber", "!", ex, "exc")
    if link:
        st.button("Review exceptions", key="to_exc", on_click=go, args=("exceptions",))


# ---------------------------------------------------------------- pages
def page_dashboard():
    out = need_run()
    if not out:
        return
    res, props, checks, km = out["res"], out["props"], out["checks"], out["km"]
    S = run_summary(out)
    label, tone, txt = ui.cert_view(out, S["open"])
    ui.banner(f"Certification: {label}", txt, tone, "\u2713" if tone == "green" else "!")
    exception_alert(out, S, res)
    v = filters(res)
    if v.empty:
        st.warning("No records match these filters.")
        return
    m = res[res["status"] == "matched"]
    vol = sum(engine.D(x) for x in m["amount"])
    failed = int((checks["status"] == "FAIL").sum())
    rejected = int((props["verdict"] == "rejected").sum())
    items = [("Transactions processed", f"{len(res):,}", f"{S['open']:,} open exceptions", "blue"),
             ("Automatically matched", f"{len(m):,}", f"{100 * len(m) / len(res):.1f}% of records", "green"),
             ("Verified volume", f"Rs {vol:,.2f}", "matched payments, to the paisa", "green"),
             ("Verification time", f"{out['t_verify']:.2f} s", f"matching took {out['t_match']:.2f} s", "blue"),
             ("Failed checks", f"{failed}", f"{rejected} AI proposals rejected of {len(props)}", "red" if failed else "green")]
    if km:
        items[4:4] = [("Incorrect match rate", f"{100 * km['wrong_rate']:.2f}%", f"{km['wrong']} wrong matches", "amber" if km["wrong"] else "green"),
                      ("Exception precision", f"{100 * km['precision']:.1f}%", "", "blue"), ("Exception recall", f"{100 * km['recall']:.1f}%", "", "blue")]
    ui.kpis(items)
    exc = v[v["status"] == "exception"]
    g1, g2, g3 = st.columns(3)
    with g1, st.container(border=True):
        st.markdown("**Outcome breakdown**")
        br = v["outcome"].value_counts().reset_index()
        br.columns = ["outcome", "count"]
        st.altair_chart(alt.Chart(br).mark_arc(innerRadius=50).encode(
            theta="count:Q", color=alt.Color("outcome:N", legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["outcome:N", "count:Q"]).properties(height=250), **ui.SW)
    with g2, st.container(border=True):
        st.markdown("**Records by day**")
        daily = v.groupby([v["date"].dt.normalize().rename("day"), "status"]).size().reset_index(name="count")
        st.altair_chart(alt.Chart(daily).mark_line(point=True).encode(
            x=alt.X("day:T", title=None), y=alt.Y("count:Q", title=None),
            color=alt.Color("status:N", legend=alt.Legend(orient="bottom", title=None),
                            scale=alt.Scale(domain=["matched", "exception"], range=["#22c55e", "#f59e0b"])),
            tooltip=["day:T", "status:N", "count:Q"]).properties(height=250), **ui.SW)
    with g3, st.container(border=True):
        st.markdown("**Rs at risk by exception**")
        if exc.empty:
            st.info("No exceptions in this selection.")
        else:
            ar = exc.groupby("outcome")["amount"].sum().reset_index()
            st.altair_chart(alt.Chart(ar).mark_bar(color="#f59e0b").encode(
                x=alt.X("outcome:N", title=None), y=alt.Y("amount:Q", title=None), tooltip=["outcome:N", "amount:Q"]).properties(height=250),
                **ui.SW)
    with st.expander("Run summary"):
        render_summary(out, S)


def render_summary(out, S):
    lines = [f"{S['total']:,} transactions processed.", f"{S['open']:,} open exceptions.", f"{S['missing']:,} missing payments.",
             f"{S['overdue']:,} pending payments overdue (older than {S['sla']} business days as of {S['as_of']})."]
    if S["mismatch"]:
        lines.insert(3, f"{S['mismatch']:,} amount mismatches.")
    if S["referred"]:
        lines.insert(3, f"{S['referred']:,} items referred to a person.")
    closing = {"AUTO-CERTIFIED": "Report certified because all required certification checks passed.",
               "UNVERIFIED": "Report not certified because the evidence checks did not pass."}.get(out["status"], "Report blocked because a critical check failed.")
    st.markdown("**For this run:**\n\n" + "\n".join(f"- {x}" for x in lines) + f"\n\n*{closing}*")
    st.caption("Certification proves the report is sound; it does not mean every exception is resolved.")


def page_upload():
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.radio("Source", ["Upload my files", "Demo data"], horizontal=True, key="src_mode")
        if ss["src_mode"] == "Upload my files":
            cols = st.columns(2)
            for i, (slot, title, need, req) in enumerate(SLOTS):
                with cols[i % 2]:
                    f = st.file_uploader(f"{title}{'' if req else ' (optional)'}", type="csv", key=f"up_{slot}_{ss['up_gen']}", help=f"Columns: {need}")
                    if f is not None:
                        ss["inputs"][slot] = (f.name, f.getvalue())
            if ss["inputs"]:
                st.markdown("**Loaded files**")
                for slot, (name, data) in ss["inputs"].items():
                    try:
                        rows = f"{len(pd.read_csv(io.BytesIO(data))):,} rows"
                    except Exception:
                        rows = "unreadable"
                    st.markdown(f'<div class="filechip"><b>{ui.e(slot)}</b> {ui.e(name)} <small>{rows}</small></div>', unsafe_allow_html=True)

                def clear():
                    ss["inputs"] = {}
                    ss["up_gen"] += 1
                st.button("Clear files", on_click=clear)
        else:
            st.selectbox("Scenario", list(SCENARIOS), key="scen")
            st.caption("Demo batches ship with the project and include settlement reports, balances and an answer key.")
    with right, st.container(border=True):
        st.markdown("**Matching rules in force**")
        fee_t = "Fee gap up to %g%%" % ss["fee_pct"]
        day_t = "Date gap up to %d days" % ss["day_window"]
        sla_t = "SLA %d business days" % ss["sla_days"]
        unr_t = "Unresolved allowed %d" % int(ss["max_unres"])
        ui_rules = '<div class="rules">' + "".join(ui.chip(t, "blue") for t in (fee_t, day_t, sla_t, unr_t)) + "</div>"
        st.markdown(ui_rules, unsafe_allow_html=True)
        st.button("Change rules in Settings", on_click=go, args=("settings",))
        st.divider()
        ready = can_act() and (ss["src_mode"] == "Demo data" or ("payments" in ss["inputs"] and "bank" in ss["inputs"]))
        if not can_act():
            st.caption("Your role is read-only, so you can't run reconciliations.")
        elif not ready:
            st.caption("payments.csv and bank.csv are required.")
        clicked = st.button("Run reconciliation", key="run_btn", type="primary", disabled=not ready, **ui.SW)
    if clicked and execute_run():
        go("dashboard")
        st.rerun()


def page_reconciliation():
    out = need_run()
    if not out:
        return
    props = out["props"]
    acc = int((props["verdict"] == "accepted").sum())
    ui.kpis([("Proposals made", f"{len(props):,}", "by the AI agent", "blue"), ("Accepted", f"{acc:,}", "proved by the verifier", "green"),
             ("Rejected", f"{len(props) - acc:,}", "not proved, held back", "amber" if len(props) - acc else "green")])
    t1, t2 = st.tabs(["AI proposals", "Processing replay"])
    with t1:
        st.caption("What the AI agent proposed, how confident it was, and what the verifier decided.")
        pk = st.multiselect("Verdict", ["accepted", "rejected"], default=["accepted", "rejected"], key="pk_verdict")
        pv = props[props["verdict"].isin(pk)]
        st.dataframe(pv[["proposal_id", "kind", "payment_ids", "bank_row", "confidence", "evidence", "verdict", "reason"]],
                     hide_index=True, **ui.SW)
    with t2:
        about_section("Processing Replay", out)


def page_results():
    out = need_run()
    if not out:
        return
    v = filters(out["res"])
    if v.empty:
        st.warning("No records match these filters.")
        return
    show = ["payment_id", "amount", "date", "bank_amount", "bank_date", "status", "outcome", "confidence", "evidence", "reason"]
    st.dataframe(v[show], hide_index=True, **ui.SW)
    dl("Download results", v[show].to_csv(index=False), "results.csv", "text/csv")


def page_exceptions():
    out = need_run()
    if not out:
        return
    res, bb = out["res"], out["bb"]
    S = run_summary(out)
    exception_alert(out, S, res, link=False)
    t1, t2, t3 = st.tabs(["Exceptions", "Explorer", "Bank-side issues"])
    with t1:
        v = filters(res)
        exc = v[v["status"] == "exception"]
        ex2 = exc.merge(out["entries"], left_on="payment_id", right_on="item", how="left")
        rev = alog().reviews(ss.get("run_id", ""))
        ex2["review"] = ex2["payment_id"].map(lambda p: rev[p]["detail"]["decision"] if p in rev else "pending")
        cols = ["payment_id", "amount", "date", "outcome", "reason", "suggested_entry", "review"]
        done = int((res.loc[res["status"] == "exception", "payment_id"].isin(list(rev))).sum())
        st.caption(f"{done:,} of {S['open']:,} exceptions in this run have a recorded review. Reviews are written to the Audit Log.")
        st.dataframe(ex2[cols], hide_index=True, **ui.SW)
        st.caption("Suggested journal entries are proposals for a person to review. Nothing is posted.")
        dl("Download exceptions", ex2[cols].to_csv(index=False), "exceptions.csv", "text/csv")
        with st.expander("Review an exception"):
            if not can_act():
                st.info("Your role is read-only, so you can't record decisions.")
            elif ex2.empty:
                st.info("No exceptions in the current selection.")
            else:
                pid = st.selectbox("Payment", ex2["payment_id"].tolist(), key="rv_pid")
                row = ex2[ex2["payment_id"] == pid].iloc[0]
                st.markdown(f"**{row['outcome']}**: {row['reason']}")
                st.caption(f"Suggested entry: {row['suggested_entry']}")
                decision = st.radio("Decision", list(REVIEW), horizontal=True, key="rv_decision")
                st.text_input("Note (why)", key="rv_note", placeholder="Required for a rejection or escalation")
                st.button("Record decision", key="rv_submit", on_click=submit_review,
                          args=(pid, decision, str(row["outcome"]), float(row["amount"]), str(row["suggested_entry"])))
                if ss.get("rv_msg"):
                    st.info(ss.pop("rv_msg"))
    with t2:
        about_section("Exception Explorer", out)
    with t3:
        for b, title in [("duplicate", "Duplicate bank rows"), ("orphan", "Orphan bank rows (no payment)"),
                         ("unexplained_settlement", "Settlement credits with no settlement report"),
                         ("mismatch", "Bank rows behind amount mismatches")]:
            n = int((bb["bucket"] == b).sum())
            with st.expander(f"{title}: {n}", expanded=bool(n) and b != "mismatch"):
                st.dataframe(bb[bb["bucket"] == b][["row_id", "payment_id", "amount", "date"]], hide_index=True, **ui.SW)


def page_explorer():
    out = need_run()
    if out:
        about_section("Follow the Money", out)


def page_validation():
    out = need_run()
    if not out:
        return
    checks = out["checks"]
    failed = int((checks["status"] == "FAIL").sum())
    ui.kpis([("Checks run", f"{len(checks):,}", "", "blue"), ("Passed", f"{int((checks['status'] == 'PASS').sum()):,}", "", "green"),
             ("Failed", f"{failed:,}", "", "red" if failed else "green"), ("Flagged", f"{int((checks['status'] == 'FLAG').sum()):,}", "", "amber")])
    t1, t2 = st.tabs(["Verification checks", "Pipeline and evidence"])
    with t1:
        st.caption("Independent checks written separately from the matching agent. Decimal arithmetic, to the paisa.")
        st.dataframe(checks[["proof", "check", "severity", "status", "detail", "failed"]].rename(columns={"failed": "failed assertions"}),
                     hide_index=True, **ui.SW)
    with t2:
        about_section("Validation & Certification", out)


def page_certification():
    out = need_run()
    if not out:
        return
    S = run_summary(out)
    label, tone, txt = ui.cert_view(out, S["open"])
    ui.banner(f"Certification: {label}", txt, tone, "\u2713" if tone == "green" else "!")
    mf = out["manifest"]
    with st.container(border=True):
        st.markdown(f"**Audit certificate: {label}**")
        st.code(f"payments      {mf['input_sha256'].get('payments', '-')}\n"
                f"bank          {mf['input_sha256'].get('bank', '-')}\n"
                f"settlement    {mf['input_sha256'].get('settlement', '-')}\n"
                f"balances      {mf['input_sha256'].get('balances', '-')}\n"
                f"rules         {mf['input_sha256']['rules']}\n"
                f"proposals     {mf['proposals_sha256']}\n"
                f"results       {mf['result_sha256']}\n"
                f"certificate   {mf['certificate_sha256']}")
    dl("Download audit certificate (JSON)", json.dumps(mf, indent=2, default=str), "audit_certificate.json", "application/json")


def page_reports():
    out = need_run()
    if not out:
        return
    res = out["res"]
    S = run_summary(out)
    c1, c2 = st.columns([3, 2], gap="large")
    with c1, st.container(border=True):
        render_summary(out, S)
    with c2, st.container(border=True):
        st.markdown("**Downloads (whole run)**")
        show = ["payment_id", "amount", "date", "bank_amount", "bank_date", "status", "outcome", "confidence", "evidence", "reason"]
        dl("All results (CSV)", res[show].to_csv(index=False), "results_all.csv", "text/csv", **ui.SW)
        ex2 = res[res["status"] == "exception"].merge(out["entries"], left_on="payment_id", right_on="item", how="left")
        dl("All exceptions with suggested entries (CSV)", ex2[["payment_id", "amount", "date", "outcome", "reason", "suggested_entry"]].to_csv(index=False),
           "exceptions_all.csv", "text/csv", **ui.SW)
        dl("Audit certificate (JSON)", json.dumps(out["manifest"], indent=2, default=str), "audit_certificate.json", "application/json",
           **ui.SW)


def page_audit():
    log_ = alog()
    log_.refresh()
    ok, msg = log_.verify()
    df = log_.frame()
    sid = ss.get("session_id", "")
    ui.banner("Log integrity: " + ("intact" if ok else "PROBLEM FOUND"), msg + " Tamper-evident: any edit to an earlier line breaks the chain.",
              "green" if ok else "red", "\u2713" if ok else "!")
    if log_.write_error:
        st.warning(f"The log could not be written to disk, so it only lives in this session: {log_.write_error}")
    n_rev = int((df["action"] == "exception_review").sum()) if len(df) else 0
    ui.kpis([("Events logged", f"{len(df):,}", f"{int((df['session'] == sid).sum()) if len(df) else 0} in this session", "blue"),
             ("Runs completed", f"{int((df['action'] == 'run_completed').sum()) if len(df) else 0}", "", "green"),
             ("Failed or blocked runs", f"{int(df['action'].isin(['run_failed', 'run_blocked']).sum()) if len(df) else 0}", "handled and recorded", "amber"),
             ("Exception reviews", f"{n_rev:,}", "human decisions", "blue")])
    t1, t2, t3 = st.tabs(["Activity log", "Decision trail", "Human reviews"])
    with t1:
        if df.empty:
            ui.empty_state("No events yet", "Events are recorded as you run reconciliations, change rules, review exceptions and export files.")
        else:
            c = st.columns([3, 1])
            kinds = sorted(df["event"].unique())
            pick = c[0].multiselect("Event type", kinds, key="au_events")
            only = c[1].checkbox("This session only", key="au_session")
            v = df[df["event"].isin(pick or kinds)]
            if only:
                v = v[v["session"] == sid]
            st.dataframe(v.drop(columns=["action"]).iloc[::-1], hide_index=True, **ui.SW)
            st.caption(f"Stored in {audit.LOG_NAME} next to app.py. Newest first.")
            c2 = st.columns(2)
            with c2[0]:
                dl("Download log (CSV)", df.drop(columns=["action"]).to_csv(index=False), "audit_log.csv", "text/csv", **ui.SW)
            with c2[1]:
                dl("Download full chain (JSON)", json.dumps(log_.events, indent=2, default=str), "audit_log_chain.json", "application/json", **ui.SW)
    with t2:
        out = ss.get("out")
        if not out:
            st.info("Run a reconciliation to see why each payment was matched or held.")
        else:
            tr = audit.decision_trail(out)
            st.caption(f"Run {ss.get('run_id', '')}: one row per payment with the rule that proposed it, the verifier's verdict, the evidence and the reason.")
            c = st.columns(2)
            oc = c[0].multiselect("Outcome", sorted(tr["outcome"].unique()), key="au_outcome")
            vd = c[1].multiselect("Verifier verdict", sorted(tr["verdict"].unique()), key="au_verdict")
            v = tr[tr["outcome"].isin(oc or tr["outcome"].unique()) & tr["verdict"].isin(vd or tr["verdict"].unique())]
            st.dataframe(v, hide_index=True, **ui.SW)
            dl("Download decision trail (CSV)", v.to_csv(index=False), "decision_trail.csv", "text/csv")
    with t3:
        rv = df[df["action"] == "exception_review"] if len(df) else df
        if rv.empty:
            st.info("No exception reviews yet. Use Review an exception on the Exceptions page.")
        else:
            rows = [dict(time=e["ts"], payment_id=e["target"], decision=e["detail"].get("decision"), note=e["detail"].get("note"), reviewer=e["actor"],
                         outcome=e["detail"].get("outcome"), amount=e["detail"].get("amount"), run=e["detail"].get("run_id"))
                    for e in log_.events if e.get("action") == "exception_review"]
            st.dataframe(pd.DataFrame(rows).iloc[::-1], hide_index=True, **ui.SW)


def page_about():
    try:
        from about.page import render_about_page
    except ImportError as e:
        st.error(f"The About & Architecture package could not be loaded: {e}")
        return
    render_about_page(ss.get("out"), ROOT, sections=["Product Overview", "Interactive Workflow", "Code Architecture Explorer"])


def page_settings():
    with st.container(border=True):
        st.markdown("**Matching rules**")
        c = st.columns(2)
        c[0].slider("Max fee gap (%)", 0.0, 10.0, step=0.5, key="fee_pct", on_change=rule_changed, args=("fee_pct",))
        c[0].slider("Max date gap (days)", 0, 7, key="day_window", on_change=rule_changed, args=("day_window",))
        c[1].slider("Settlement SLA (business days)", 1, 10, key="sla_days", on_change=rule_changed, args=("sla_days",))
        c[1].number_input("Unresolved items allowed for certification", 0, 1000, key="max_unres", on_change=rule_changed, args=("max_unres",))
    st.caption("Rules apply the next time you run a reconciliation. The current result is not recomputed. Every change is written to the Audit Log.")

    def reset():
        for k in RULE_KEYS:
            ss[k] = DEFAULTS[k]
            rule_changed(k)
    st.button("Reset to defaults", on_click=reset)
    with st.container(border=True):
        st.text_input("Signed-in reviewer", value=ss["user"]["username"], disabled=True,
                      help="Recorded as the actor on reviews, rule changes and exports. Taken from your login.")


def about_section(name, out):
    try:
        from about.page import render_section
    except ImportError as e:
        st.error(f"The About & Architecture package could not be loaded: {e}")
        return
    render_section(name, out, ROOT)


PAGE_FUNCS = dict(dashboard=page_dashboard, upload=page_upload, reconciliation=page_reconciliation, results=page_results,
                  exceptions=page_exceptions, explorer=page_explorer, validation=page_validation, certification=page_certification,
                  reports=page_reports, audit=page_audit, about=page_about, settings=page_settings)


if "user" not in ss:
    page_login()
    st.stop()

page = ss["page"] if ss["page"] in PAGE_FUNCS else "dashboard"
try:
    if st.query_params.get("page") != page:
        st.query_params["page"] = page
except Exception:
    pass
_ok, _msg = alog().verify()
_n = len(alog().events)
ui.render_sidebar(page, ss.get("out"), ", ".join(s for s in ("payments", "bank") if s in ss["inputs"]) if ss["inputs"] else "", go,
                  (f"{_n} events", "green" if _ok else "red") if _n else ("empty", "grey"))
with st.sidebar:
    st.caption(f"Signed in as {ss['user']['username']} ({ss['user']['role']})")
    st.button("Sign out", key="signout", on_click=sign_out)
ui.header(page, ss.get("out"), ss.pop("flash", None))
PAGE_FUNCS[page]()
