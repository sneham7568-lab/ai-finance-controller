"""Streamlit page: ABOUT & ARCHITECTURE. All numbers come from the current run (st.session_state['out'])."""
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from . import evidence, exceptions_view, follow, graphs, metrics, replay, scanner, twosided, validation_view, walkthrough, widget

SECTIONS = ["Product Overview", "Follow the Money", "Exception Explorer", "Validation & Certification",
            "Processing Replay", "Interactive Workflow", "Code Architecture Explorer"]
STATUS_COLOR = {"PASS": "#22c55e", "HOLD": "#f59e0b", "FAIL": "#ef4444", "UNVERIFIED": "#94a3b8",
                "NOT IMPLEMENTED": "#475569", "CERTIFIED": "#22c55e", "FAILED": "#ef4444"}

CSS = """
<style>
.ab-card{background:linear-gradient(160deg,#0f1b33,#0b1220);border:1px solid #1e2a44;border-radius:14px;padding:18px 20px;height:100%;
 transition:transform .2s,border-color .2s}
.ab-card:hover{transform:translateY(-3px);border-color:#38bdf8}
.ab-card h3{margin:0 0 6px;letter-spacing:.08em;font-size:1.05rem}
.ab-card p{margin:0;color:#94a3b8;font-size:.9rem}
.ab-stat{background:#0f1b33;border:1px solid #1e2a44;border-radius:12px;padding:12px 14px}
.ab-stat b{display:block;font-size:1.5rem;color:#fff}.ab-stat span{color:#94a3b8;font-size:.8rem}
.ab-badge{display:inline-block;border-radius:20px;padding:2px 10px;font-weight:700;font-size:.75rem;color:#06101f}
.ab-step{background:#0f1b33;border:1px solid #1e2a44;border-top:4px solid var(--c);border-radius:10px;padding:10px 12px;min-height:92px}
.ab-step small{color:#94a3b8}
.ab-state{border-radius:12px;padding:12px 16px;border:2px solid var(--c);background:#0f1b33}
.ab-lane{position:relative;height:150px;background:#0b1220;border:1px solid #1e2a44;border-radius:14px;overflow:hidden}
.ab-engine{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);background:#13213d;border:2px solid #38bdf8;border-radius:12px;
 padding:10px 16px;color:#e2e8f0;font-weight:700;z-index:2}
.ab-chip{position:absolute;font-size:.7rem;border-radius:6px;padding:2px 7px;color:#06101f;font-weight:700;opacity:0}
.ab-a{background:#38bdf8;left:2%;animation:inA 5s linear infinite}.ab-b{background:#7dd3fc;right:2%;animation:inB 5s linear infinite}
.ab-g{background:#22c55e;left:50%;animation:outG 5s linear infinite}.ab-r{background:#ef4444;left:50%;animation:outR 5s linear infinite}
.ab-y{background:#f59e0b;left:50%;animation:outY 5s linear infinite}
@keyframes inA{0%{opacity:0;transform:translateX(0)}10%{opacity:1}45%{opacity:1;transform:translateX(38vw)}50%,100%{opacity:0;transform:translateX(38vw)}}
@keyframes inB{0%{opacity:0;transform:translateX(0)}10%{opacity:1}45%{opacity:1;transform:translateX(-38vw)}50%,100%{opacity:0;transform:translateX(-38vw)}}
@keyframes outG{0%,50%{opacity:0;transform:translate(0,0)}55%{opacity:1}100%{opacity:0;transform:translate(26vw,-46px)}}
@keyframes outR{0%,50%{opacity:0;transform:translate(0,0)}55%{opacity:1}100%{opacity:0;transform:translate(26vw,46px)}}
@keyframes outY{0%,50%{opacity:0;transform:translate(0,0)}55%{opacity:1}100%{opacity:0;transform:translate(26vw,0)}}
</style>
"""


@st.cache_data(show_spinner=False)
def _scan(root, signature):
    return scanner.scan_repo(root)


def _signature(root):
    return tuple((p.as_posix(), p.stat().st_mtime_ns) for p in scanner.iter_py(root))


def _badge(text, color=None):
    return f'<span class="ab-badge" style="background:{color or STATUS_COLOR.get(text, "#38bdf8")}">{text}</span>'


def _html(h, height):
    components.html(h, height=height, scrolling=False)


def _dispatch(section, out, scan):
    if section == SECTIONS[0]:
        _overview(out)
    elif section == SECTIONS[1]:
        _follow(out, scan)
    elif section == SECTIONS[2]:
        _exceptions(out)
    elif section == SECTIONS[3]:
        _validation(out)
    elif section == SECTIONS[4]:
        _replay(out)
    elif section == SECTIONS[5]:
        _workflow(out, scan)
    else:
        _explorer(out, scan)


def render_section(section, out, repo_root):
    """Render one section on its own (used by the Transaction Explorer, Exceptions, Validation Centre and Reconciliation pages)."""
    st.markdown(CSS + follow.CSS, unsafe_allow_html=True)
    scan = _scan(str(repo_root), _signature(repo_root))
    if scan["errors"]:
        st.warning("Some files could not be parsed: " + "; ".join(scan["errors"]))
    _dispatch(section, out, scan)


def render_about_page(out, repo_root, sections=None):
    """The About & Architecture page. 'sections' limits which sections are offered (the others live on their own pages)."""
    sections = sections or SECTIONS
    st.markdown(CSS + follow.CSS, unsafe_allow_html=True)
    scan = _scan(str(repo_root), _signature(repo_root))
    section = st.radio("Section", sections, horizontal=True, label_visibility="collapsed", key="about_section")
    if scan["errors"]:
        st.warning("Some files could not be parsed: " + "; ".join(scan["errors"]))
    _dispatch(section, out, scan)


# ------------------------------------------------------------------ 1. overview
def _overview(out):
    st.markdown('<div class="ab-lane"><div class="ab-engine">Matching engine</div>'
                '<span class="ab-chip ab-a" style="top:28px">payment</span><span class="ab-chip ab-a" style="top:62px;animation-delay:1.2s">payment</span>'
                '<span class="ab-chip ab-b" style="top:44px;animation-delay:.6s">bank row</span><span class="ab-chip ab-b" style="top:96px;animation-delay:1.8s">bank row</span>'
                '<span class="ab-chip ab-g" style="top:60px">matched</span><span class="ab-chip ab-r" style="top:60px;animation-delay:1.1s">mismatch</span>'
                '<span class="ab-chip ab-y" style="top:60px;animation-delay:2.1s">held</span></div>', unsafe_allow_html=True)
    st.markdown("<h3 style='text-align:center;margin:6px 0 2px'>Match the money. Explain the differences. Validate the result.</h3>", unsafe_allow_html=True)
    st.write("")
    cols = st.columns(3)
    cards = [("RECONCILE", "#38bdf8", "Match Razorpay payments and settlement records with bank statement entries."),
             ("INVESTIGATE", "#f59e0b", "Identify missing records, unmatched payments, duplicates and amount/date discrepancies."),
             ("VALIDATE", "#22c55e", "Check completeness, financial consistency, record integrity and evidence before generating a certification result.")]
    for col, (t, c, d) in zip(cols, cards):
        col.markdown(f'<div class="ab-card" style="border-top:4px solid {c}"><h3 style="color:{c}">{t}</h3><p>{d}</p></div>',
                     unsafe_allow_html=True)
    st.write("")
    m = metrics.overview_metrics(out)
    if m is None:
        st.info("Run a reconciliation from the Data Upload page to fill in these numbers. Nothing here is hard-coded.")
    acc = "needs answer key" if (m is None or m["accuracy"] is None) else f"{100 * m['accuracy']:.2f}%"
    items = [("Payment records", "-" if m is None else f"{m['payments']:,}"), ("Bank entries", "-" if m is None else f"{m['bank']:,}"),
             ("Matched records", "-" if m is None else f"{m['matched']:,}"), ("Open exceptions", "-" if m is None else f"{m['open_exceptions']:,}"),
             ("Matching accuracy", acc), ("Processing time", "-" if m is None else f"{m['seconds']:.2f} s")]
    for col, (label, val) in zip(st.columns(6), items):
        col.markdown(f'<div class="ab-stat"><b>{val}</b><span>{label}</span></div>', unsafe_allow_html=True)
    st.caption("Accuracy appears only when an answer key is uploaded. Definition: share of payments where the matched / exception "
               "decision agrees with the key. Processing time is the engine's total time for the last run.")


# ------------------------------------------------------------------ 2. workflow
def _workflow(out, scan):
    counts = metrics.live_counts(out)
    g = graphs.workflow_graph(scan, counts)
    st.caption("Two streams enter, flow through the engine, and branch into outcomes. Click a stage to see what it does and which function implements it.")
    _html(widget.build_html(g, "flow", 700), 720)
    rows = [dict(stage=n["label"], implemented_in=next((d[1] for d in n["details"] if d[0] == "Implemented in"), ""),
                 found_in_repo="yes" if n.get("verified", True) else "NO") for n in g["nodes"] if n["kind"] != "outcome"]
    with st.expander("Which code runs each stage"):
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    if counts is None:
        st.info("Run a reconciliation to show live record counts on the outcome branches.")


# ------------------------------------------------------------------ 3. explorer
def _explorer(out, scan):
    c1, c2, c3, c4 = st.columns([2, 1, 1, 2])
    mode = c1.radio("Graph", ["Code Architecture", "Financial Workflow"], horizontal=True, key="about_gmode")
    funcs = c2.checkbox("Functions", True, key="about_funcs")
    data = c3.checkbox("Data files", True, key="about_data")
    pid = st.session_state.get("about_pid") if out else None
    overlay = c4.checkbox("Overlay the payment from Transaction Explorer" if pid else "Overlay a payment path (pick one in Transaction Explorer)",
                          value=False, disabled=not pid, key="about_overlay")
    path, label = None, ""
    trace = walkthrough.trace_payment(out, pid) if (out and pid and overlay) else None
    if mode == "Code Architecture":
        g = graphs.code_graph(scan, include_functions=funcs, include_data=data)
        if trace:
            path = [p for p in walkthrough.path_for_graph(out, trace, scan, "code") if funcs or "::" not in p]
            label = f"Real call order for {pid} ({trace['outcome']})"
    else:
        g = graphs.workflow_graph(scan, metrics.live_counts(out))
        g["nodes"] = [dict(n, shape="circle", r=13) for n in g["nodes"]]
        if trace:
            path = walkthrough.path_for_graph(out, trace, scan, "workflow")
            label = f"Path of {pid} ({trace['outcome']})"
    _html(widget.build_html(g, "force", 720, path=path, path_label=label), 740)
    st.caption(f"Discovered from the repository by Python's ast module: {len(scan['files'])} files, {len(scan['functions'])} functions, "
               f"{len(scan['data'])} data names, {len(scan['edges'])} connections. "
               "Function categories for known engine functions are annotated; other files are categorised from their names (shown as 'inferred' in the panel). The about/ and tests/ folders are left out of the graph.")


# ------------------------------------------------------------------ 2. follow the money
def _follow(out, scan):
    if not out:
        st.info("Run a reconciliation first. This section follows real payments from the current run.")
        return
    st.caption("Pick a payment. See what Razorpay says, what the bank says, what happened, and how it ended up in the certified report.")
    ex = walkthrough.find_examples(out)
    c1, c2 = st.columns([2, 3])
    scen = c1.selectbox("A situation that exists in your data", list(ex), key="about_scen")
    pid = c2.selectbox("Payment reference", ex[scen], key="about_pid")
    t = walkthrough.trace_payment(out, pid)
    rel = twosided.checks_for(out["checks"], t["outcome"], t["has_duplicate_bank_row"])
    st.markdown(follow.hero_html(t) + follow.compare_html(t) + follow.story_html(t, out), unsafe_allow_html=True)
    st.markdown("##### How it got into the report")
    st.markdown(follow.steps_html(t, out, rel), unsafe_allow_html=True)
    st.markdown("##### What the final validation checked for this payment")
    st.markdown(follow.checks_html(rel, out), unsafe_allow_html=True)
    st.markdown("##### In context: the reconciliation ledger")
    c3, c4 = st.columns(2)
    n = c3.slider("Rows shown", 6, 24, 10, key="about_n")
    only = c4.checkbox("Only this situation", False, key="about_only")
    ids = twosided.pick_window(out, n, scen if only else None, pid)
    st.markdown(follow.ledger_html(out, ids, pid), unsafe_allow_html=True)
    missing = [nm for nm, _ in walkthrough.SCENARIOS if nm not in ex]
    if missing:
        gens = [f for f in scan["files"] if Path(f).name.startswith("gen")]
        st.caption("Not present in this data: " + ", ".join(missing) +
                   (f". The generator script(s) {', '.join(gens)} can produce other data sets." if gens else "."))
    with st.expander("Interactive graph of the same rows (drag, zoom, click)"):
        g, path = twosided.build(out, ids, pid)
        intro = ("<h3>Two-sided reconciliation</h3><p class='hint'>Click any payment or bank entry to see the values compared and the checks "
                 "that cover it. Green lines are matches, red lines discrepancies, dashed lines rejected candidates or ignored duplicates.</p>")
        _html(widget.build_html(g, "flow", 720, path=path, path_label=f"Selected: {pid}", intro=intro), 740)
    with st.expander("Where this payment travelled in the architecture"):
        which = st.radio("Animate the path through", ["Financial workflow", "Code architecture"], horizontal=True, key="about_pathon")
        if which == "Financial workflow":
            g = graphs.workflow_graph(scan, metrics.live_counts(out))
            _html(widget.build_html(g, "flow", 640, path=walkthrough.path_for_graph(out, t, scan, "workflow"),
                                    path_label=f"{pid}: {t['outcome']}"), 660)
        else:
            g = graphs.code_graph(scan)
            _html(widget.build_html(g, "force", 680, path=walkthrough.path_for_graph(out, t, scan, "code"),
                                    path_label="Real call order (from the source) for this run"), 700)


# ------------------------------------------------------------------ 3. exception explorer
def _exceptions(out):
    if not out:
        st.info("Run a reconciliation first. This section explains the records that could not be reconciled.")
        return
    ct = exceptions_view.category_table(out)
    col_hex = {"red": "#ef4444", "amber": "#f59e0b"}
    for col, r in zip(st.columns(len(ct)), ct.itertuples()):
        col.markdown(f'<div class="ab-step" style="--c:{col_hex[r.color] if r.count else "#475569"}"><b>{r.label}</b><br>'
                     f'<span style="font-size:1.4rem;color:#fff">{r.count:,}</span><br><small>{r.side} - Rs {r.amount:,.2f}</small></div>',
                     unsafe_allow_html=True)
    st.write("")
    labels = {r.key: f"{r.label}: {r.count:,}" for r in ct.itertuples()}
    nonzero = [r.key for r in ct.itertuples() if r.count] or list(ct["key"])
    key = st.radio("Choose a category to see why these records could not be reconciled", nonzero,
                   format_func=lambda k: labels[k], horizontal=True, key="about_exc")
    row = ct[ct["key"] == key].iloc[0]
    st.markdown(f"**{row['label']}** - {row['why']} Total Rs {row['amount']:,.2f} across {int(row['count']):,} {row['side']}.")
    table, chart, kind, note = exceptions_view.detail(out, key)
    st.caption(note)
    if kind == "mismatch" and len(chart):
        bars = alt.Chart(chart).mark_bar().encode(
            x=alt.X("payment_id:N", sort="-y", axis=None, title="Payments"), y=alt.Y("shortfall_pct:Q", title="Short by (%)"),
            color=alt.condition(alt.datum.shortfall_pct > alt.datum.limit_pct, alt.value("#ef4444"), alt.value("#f59e0b")),
            tooltip=["payment_id", "shortfall_pct", "limit_pct"])
        rule = alt.Chart(chart).mark_rule(color="#22c55e", strokeDash=[6, 4]).encode(y="limit_pct:Q")
        st.altair_chart((bars + rule).properties(height=260), use_container_width=True)
    elif kind == "missing" and len(chart):
        c1, c2 = st.columns(2)
        c1.altair_chart(alt.Chart(chart).mark_bar(color="#ef4444").encode(
            y=alt.Y("why:N", sort="-x", title=None, axis=alt.Axis(labelLimit=420)), x=alt.X("count:Q", title="Payments"),
            tooltip=["why", "count"]).properties(height=200), use_container_width=True)
        c2.altair_chart(alt.Chart(table).mark_bar(color="#f59e0b").encode(
            x=alt.X("age_days:Q", bin=alt.Bin(maxbins=15), title="Days since payment date"), y=alt.Y("count()", title="Payments"),
            tooltip=["count()"]).properties(height=200), use_container_width=True)
    st.dataframe(table, hide_index=True, use_container_width=True)
    sc = {"missing": "Missing bank entry", "amount_mismatch": "Amount mismatch", "referred": "Referred to a person",
          "duplicate": "Duplicate bank transaction"}.get(key)
    ex = walkthrough.find_examples(out)
    if sc and sc in ex and st.checkbox("Show these on the two-sided graph", True, key="about_exc_graph"):
        ids = twosided.pick_window(out, 10, sc, None)
        g, _ = twosided.build(out, ids, None, orphans=2)
        _html(widget.build_html(g, "flow", 640, intro="<h3>Exceptions in context</h3><p class='hint'>Click a payment to see why it could not be reconciled.</p>"), 660)


# ------------------------------------------------------------------ 4. validation & certification
def _validation(out):
    if not out:
        st.info("Run a reconciliation first. This page shows the evidence from the current run.")
        return
    state = validation_view.STATE_MAP.get(out["status"], out["status"])
    n_open = int((out["res"]["status"] == "exception").sum())
    col = STATUS_COLOR.get(state, "#38bdf8")
    extra = f" {n_open:,} exceptions remain open and visible." if state == "CERTIFIED" and n_open else ""
    st.markdown(f'<div class="ab-state" style="--c:{col}"><h3 style="margin:0;color:{col}">{state}</h3>'
                f'<span>{validation_view.STATE_TEXT[state]}{extra} Engine status: {out["status"]}.</span></div>', unsafe_allow_html=True)
    if out["reasons"]:
        st.caption("Reasons: " + "; ".join(out["reasons"]))
    t_pipe, t_evid, t_audit, t_truth = st.tabs(["Decision pipeline (B)", "Evidence inspector", "Audit trail", "Matching correctness (A)"])
    with t_pipe:
        _pipeline(out, state)
    with t_evid:
        _evidence(out)
    with t_audit:
        _audit(out)
    with t_truth:
        _truth(out)


def _pipeline(out, state):
    st.subheader("B. Structural and accounting validation")
    rows = validation_view.pipeline_rows(out["checks"])
    pid = st.session_state.get("about_pid")
    overlay = st.checkbox(f"Show the decision path for payment {pid} (chosen in Transaction Explorer)" if pid else
                          "Show the decision path for a payment (choose one in Transaction Explorer)",
                          value=False, disabled=not pid, key="about_val_overlay")
    steps, label = None, ""
    if pid and overlay:
        t = walkthrough.trace_payment(out, pid)
        if t:
            rel = twosided.checks_for(out["checks"], t["outcome"], t["has_duplicate_bank_row"])
            steps = [i for i, r in enumerate(rows) if set(r["checks"]) & set(rel["check"])]
            label = f"{pid} ({t['outcome']}) is covered by {len(steps)} pipeline steps"
    g, path = graphs.validation_graph(rows, out, state, validation_view.STATE_TEXT[state], steps)
    intro = ("<h3>How the decision was reached</h3><p class='hint'>Each box is one validation step, coloured by its result. "
             "Click a step to see the exact evidence behind it, or click the gate to see the rule that decides.</p>")
    _html(widget.build_html(g, "flow", 520, path=path, path_label=label, intro=intro), 540)
    with st.expander("Evidence behind each step", expanded=False):
        for r in rows:
            st.markdown(f"**{r['step']}** - {r['status']}")
            for line in r["evidence"]:
                st.text(line)
            if r["note"]:
                st.caption(r["note"])
    other = validation_view.unmapped_checks(out["checks"])
    if len(other):
        st.caption("Other engine checks: " + "; ".join(other["check"]))
    s = metrics.structural_summary(out)
    cc = st.columns(4)
    cc[0].metric("Unmatched payments (open exceptions)", f"{s['unmatched_payments']:,}", f"Rs {s['unmatched_payment_amount']:,.2f}", delta_color="off")
    cc[1].metric("Unmatched bank entries", f"{s['unmatched_bank']:,}", f"Rs {s['unmatched_bank_amount']:,.2f}", delta_color="off")
    cc[2].metric("Duplicate bank rows", f"{s['duplicates']:,}")
    cc[3].metric("Processing time", f"{out['t_total']:.2f} s")
    if len(s["by_outcome"]):
        st.dataframe(s["by_outcome"].rename(columns={"outcome": "exception category", "amount": "amount (Rs)"}),
                     hide_index=True, use_container_width=True)


def _evidence(out):
    ev = evidence.evidence(out)
    st.subheader("Evidence inspector")
    st.caption("Everything the certification decision rests on, taken from this run's certificate.")
    a, b = st.columns(2)
    a.markdown("**File and result fingerprints (SHA-256)**")
    a.dataframe(pd.DataFrame(ev["hashes"], columns=["item", "SHA-256"]), hide_index=True, use_container_width=True)
    b.markdown("**Record counts**")
    b.dataframe(pd.DataFrame(ev["counts"], columns=["item", "count"]), hide_index=True, use_container_width=True)
    b.markdown("**Totals (Decimal arithmetic, to the paisa)**")
    b.dataframe(pd.DataFrame([(k, f"Rs {v:,.2f}") for k, v in ev["totals"]], columns=["item", "amount"]), hide_index=True, use_container_width=True)
    st.markdown("**Check your own file against the certificate (Windows PowerShell)**")
    st.code("Get-FileHash .\\payments.csv -Algorithm SHA256\nGet-FileHash .\\bank.csv -Algorithm SHA256", language="powershell")
    st.caption("The hashes are of the uploaded file bytes. If a file changes by even one character, its hash changes and the certificate no longer matches.")
    t = ev["tally"]
    st.write("Checks: " + ", ".join(f"{k} {v}" for k, v in t.items()) + f". Rules used: fee limit {ev['rules']['fee_pct']}%, "
             f"date window {ev['rules']['day_window']} days, SLA {ev['rules']['sla_days']} business days, unresolved allowed {ev['rules']['max_unresolved']}.")
    if st.button("Re-run the matcher on the same inputs and compare", key="about_recompute"):
        r = evidence.recompute(out)
        (st.success if r["same"] else st.error)(
            f"Re-run result hash {r['hash'][:16]}... {'matches' if r['same'] else 'DOES NOT match'} the certificate "
            f"({r['expected'][:16]}...). Took {r['seconds']:.2f} s.")
    st.download_button("Download audit certificate (JSON)", json.dumps(out["manifest"], indent=2, default=str),
                       "audit_certificate.json", "application/json", key="about_dl_cert")


def _audit(out):
    st.subheader("Audit trail")
    df = evidence.audit_events(out)
    ran = out.get("ran_at")
    st.caption(f"Run started from the dashboard at {ran}." if ran else "The run time was not recorded for this session.")
    st.dataframe(df.drop(columns=["run_time"]).rename(columns={"event": "event", "evidence": "evidence produced", "code": "code responsible",
                                                           "duration": "measured time"}), hide_index=True, use_container_width=True)
    st.caption("Events are listed in the order the engine performs them. The engine measures only the matching step (events 3 to 5) and the "
               "verification step (event 6); the other events have no separate timestamp, so none is shown.")


def _truth(out):
    st.subheader("A. Matching correctness against synthetic ground truth")
    gt = metrics.ground_truth(out)
    if gt is None:
        st.info("No answer key was uploaded for this run, so correctness cannot be measured. Structural validation does not need a key.")
    else:
        k = st.columns(4)
        k[0].metric("True matches", f"{gt['true_matches']:,}")
        k[1].metric("Wrong matches", f"{gt['wrong_matches']:,}")
        k[2].metric("Missed matches", f"{gt['missed_matches']:,}")
        k[3].metric("Matching accuracy", f"{100 * gt['accuracy']:.2f}%")
        k = st.columns(4)
        k[0].metric("Match precision", f"{100 * gt['match_precision']:.2f}%")
        k[1].metric("Match recall", f"{100 * gt['match_recall']:.2f}%")
        k[2].metric("Exception precision", f"{100 * gt['exception_precision']:.2f}%")
        k[3].metric("Exception recall", f"{100 * gt['exception_recall']:.2f}%")
        with st.expander("Exact definitions"):
            for name, text in gt["definitions"].items():
                st.markdown(f"**{name.replace('_', ' ')}**: {text}")
    st.caption("A structurally certified report proves the books are consistent and reproducible. It does not prove that every match is correct; "
               "that is measured only against a ground-truth key, and only on synthetic data here.")


# ------------------------------------------------------------------ 5. processing replay
def _replay(out):
    if not out:
        st.info("Run a reconciliation first. The replay plays back the stored result of that run.")
        return
    res = out["res"]
    total = len(res)
    n = total if total <= 100 else st.slider("Payments to replay", 100, min(total, 1000), min(400, total), step=50, key="about_replay_n")
    items = list(zip(res["payment_id"].head(n), res["outcome"].head(n)))
    note = (f"This replays the stored outcome of the first {n:,} payments (file order) from the last run. The engine itself processes the whole "
            f"batch at once in {out['t_match']:.2f} s; nothing is re-matched here.")
    st.caption(note)
    _html(replay.build_html(items, 470, note), 490)
