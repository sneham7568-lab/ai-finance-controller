"""Graph definitions (no UI code). Two graphs are built here:

* code_graph()     - discovered by about.scanner from the real repository.
* workflow_graph() - the financial reconciliation flow. Each stage lists the file/function
                     that implements it, and the scan confirms those functions exist.
"""
from pathlib import Path

from . import scanner

COLORS = dict(bg="#0b1220", blue="#38bdf8", green="#22c55e", amber="#f59e0b", red="#ef4444",
              violet="#a78bfa", teal="#2dd4bf", grey="#64748b", white="#e2e8f0")

CATEGORY_COLORS = {"Data": COLORS["blue"], "Matching": COLORS["teal"], "Validation": COLORS["green"],
                   "Evaluation": COLORS["amber"], "UI": COLORS["violet"], "Other": COLORS["grey"]}

# Purpose lines for known engine/app functions. Only used when the function is found by the scan.
ROLES = {
    "engine.py": {
        "D": ("Validation", "Rounds a value to the paisa with Decimal, so money maths is exact"),
        "sha": ("Validation", "SHA-256 fingerprint of raw bytes"),
        "df_hash": ("Validation", "SHA-256 fingerprint of a results table"),
        "prepare": ("Data", "Normalises ids, amounts and dates; flags duplicate bank rows"),
        "osa": ("Matching", "Edit distance between two ids (counts a swap as one edit)"),
        "canon": ("Matching", "Removes the gateway prefix from an id before comparing"),
        "id_dist": ("Matching", "Edit distance between two ids, ignoring the prefix"),
        "explain": ("Matching", "Writes the root-cause text for an exception"),
        "propose": ("Matching", "AI layer: proposes matches with confidence and evidence"),
        "verify_proposals": ("Validation", "Independent verifier: accepts or rejects each proposal"),
        "assemble": ("Matching", "Builds the per-payment result table"),
        "bucket_bank": ("Matching", "Puts every bank row in exactly one bucket"),
        "core": ("Matching", "Runs propose, verify, assemble and bucket"),
        "suggest_entries": ("Matching", "Suggested journal entries for exceptions"),
        "result_hash": ("Validation", "Fingerprint of the result table, used for the re-run check"),
        "verification_suite": ("Validation", "Runs every independent check on the finished report"),
        "certify": ("Validation", "Certification gate: decides from the checks only"),
        "run_all": ("Matching", "Pipeline: prepare, match, verify, certify, build the manifest"),
        "key_metrics": ("Evaluation", "Scores the result against an answer key"),
    },
    "app.py": {
        "read_csv": ("Data", "Reads an uploaded CSV and checks the required columns"),
        "run_summary": ("UI", "Whole-run counts shown under the certification banner"),
    },
}

FILE_HINTS = [("app", "UI"), ("streamlit", "UI"), ("dashboard", "UI"), ("engine", "Matching"),
              ("match", "Matching"), ("gen", "Data"), ("data", "Data"), ("eval", "Evaluation"),
              ("metric", "Evaluation"), ("valid", "Validation"), ("verif", "Validation"),
              ("certif", "Validation"), ("check", "Validation")]
FUNC_HINTS = [("valid", "Validation"), ("verif", "Validation"), ("check", "Validation"),
              ("certif", "Validation"), ("eval", "Evaluation"), ("metric", "Evaluation"),
              ("score", "Evaluation"), ("match", "Matching"), ("propose", "Matching")]


def categorize(rel, func=None):
    """Category for a file or function. Known functions use ROLES; others are inferred from names."""
    base = Path(rel).name
    if func and func in ROLES.get(base, {}):
        return ROLES[base][func][0], "known"
    if func:
        low = func.lower()
        for key, cat in FUNC_HINTS:
            if key in low:
                return cat, "inferred"
    stem = Path(rel).stem.lower()
    for key, cat in FILE_HINTS:
        if key in stem:
            return cat, "inferred"
    return "Other", "inferred"


def _role_text(rel, name, doc):
    r = ROLES.get(Path(rel).name, {}).get(name)
    return doc or (r[1] if r else "")


def code_graph(scan, include_functions=True, include_data=True, include_generators=True):
    nodes, ids = [], set()
    for rel, f in scan["files"].items():
        cat, how = categorize(rel)
        n = dict(id=rel, label=rel, kind="file", category=cat, file=rel, func="", r=14 + min(f["sloc"], 600) ** 0.5 * 0.55,
                 tip=f"{rel} - {cat} - {f['sloc']} lines",
                 details=[["Kind", "Python file"], ["Category", f"{cat} ({how})"], ["Lines of code", f["sloc"]],
                          ["Defines", ", ".join(x.split('::', 1)[1] + "()" for x in f["funcs"]) or "no functions"]])
        if f["doc"]:
            n["details"].insert(2, ["Docstring", f["doc"]])
        nodes.append(n); ids.add(rel)
    if include_functions:
        for fid, fn in scan["functions"].items():
            cat, how = categorize(fn["file"], fn["name"])
            doc = _role_text(fn["file"], fn["name"], fn["doc"])
            nodes.append(dict(id=fid, label=fn["name"] + "()", kind="function", category=cat, file=fn["file"],
                              func=fn["name"], r=6 + min(fn["sloc"], 120) ** 0.5 * 0.5,
                              tip=f"{fn['name']}() - {cat} - {fn['file']}:{fn['line']}",
                              details=[["Kind", "Function"], ["Defined in", f"{fn['file']} line {fn['line']}"],
                                       ["Category", f"{cat} ({how})"], ["Lines of code", fn["sloc"]],
                                       ["Arguments", ", ".join(fn["args"]) or "none"], ["Purpose", doc or "no docstring"]]))
            ids.add(fid)
    if include_data:
        for did, d in scan["data"].items():
            if not include_generators and d["exists"] and not any(e["target"] == did or e["source"] == did and e["kind"] != "write" for e in scan["edges"]):
                continue
            note = "template name, resolved at run time" if d["template"] else ("on disk" if d["exists"] else "not on disk")
            nodes.append(dict(id=did, label=d["name"], kind="data", category="Data", file="", func="", r=9,
                              tip=f"{d['name']} - data ({note})",
                              details=[["Kind", "Data file / upload"], ["State", note]] +
                                      ([["Size", f"{d['size']:,} bytes"]] if d["size"] else [])))
            ids.add(did)
    edges = []
    for e in scan["edges"]:
        if e["source"] in ids and e["target"] in ids:
            if e["kind"] == "contains" and not include_functions:
                continue
            edges.append(dict(source=e["source"], target=e["target"], kind=e["kind"], explain=e["detail"],
                              flow=e["kind"] in ("read", "write", "upload", "download"),
                              len=45 if e["kind"] == "contains" else 90))
    return dict(nodes=nodes, edges=edges, categories=[dict(name=c, color=CATEGORY_COLORS[c]) for c in
                ("Data", "Matching", "Validation", "Evaluation", "UI") if any(n["category"] == c for n in nodes)],
                legend=[dict(color=CATEGORY_COLORS[c], label=c) for c in ("Data", "Matching", "Validation", "Evaluation", "UI")],
                edge_styles={"contains": "faint", "import": "dashed", "call": "solid", "reference": "dashed"})


def code_path(scan, outcome=None):
    """Real execution order of one reconciliation, taken from the call lines in the source."""
    order = []
    if "app.py::read_csv" in scan["functions"]:
        order.append("app.py::read_csv")
    run = next((f for f in scan["functions"] if f.endswith("::run_all")), None)
    if run:
        for f in scanner.exec_order(scan, run, max_depth=2):
            if f.split("::", 1)[1] in ("result_hash", "df_hash", "sha"):
                continue
            order.append(f)
    if outcome in ("exact", "tolerant", "fuzzy_id", "settlement"):
        order = [f for f in order if not f.endswith("::suggest_entries")]
    return order


# ------------------------------------------------------------------ financial workflow
STAGES = [
    # id, label, kind, x, y, purpose, input, processing, output, impl, next
    ("src_pay", "Razorpay payments", "source", 70, 190,
     "Payment / settlement records the merchant expects to see in the bank (Stream A).",
     "payments.csv with payment_id, amount, date (uploaded, or demo files).", "None yet.",
     "Raw payment rows.", [("app.py", "<module>")], ["ingest"]),
    ("src_bank", "Bank statement", "source", 70, 450,
     "Credits that actually arrived in the bank account (Stream B).",
     "bank.csv with payment_id, amount, date (uploaded, or demo files).", "None yet.",
     "Raw bank rows.", [("app.py", "<module>")], ["ingest"]),
    ("ingest", "Data Ingestion", "stage", 240, 320,
     "Read both streams, plus the optional settlement report and balances.",
     "Uploaded CSV files.", "Reads the CSV, lowercases and trims column names; keeps the raw bytes for fingerprinting.",
     "Payment and bank DataFrames.", [("app.py", "read_csv")], ["normalise"]),
    ("normalise", "Data Normalisation", "stage", 430, 320,
     "Make ids, amounts and dates comparable.",
     "Raw payment and bank DataFrames.",
     "Trims and upper-cases ids, rounds amounts to 2 decimals, normalises dates, numbers bank rows and flags repeated bank ids as duplicates.",
     "Clean payment and bank tables with row_id and dup flags.", [("engine.py", "prepare")], ["validate_in"]),
    ("validate_in", "Input Validation", "stage", 620, 320,
     "Stop bad input early.",
     "Uploaded CSV files.",
     "Missing required columns raise an error in read_csv; values that cannot be read as numbers or dates raise an error in prepare. There is no separate null-count check.",
     "Either clean tables or an error message.", [("app.py", "read_csv"), ("engine.py", "prepare")], ["match"]),
    ("match", "Reconciliation / Matching Engine", "stage", 810, 320,
     "Propose matches, then let an independent verifier accept or reject each one.",
     "Clean payment and bank tables (and the settlement report, if given).",
     "Exact id within the fee and date limits; fuzzy id (up to 2 edits, prefix-aware) accepted only when strictly best; amount-and-date-only proposals are always rejected.",
     "Accepted and rejected proposals with confidence and evidence.",
     [("engine.py", "propose"), ("engine.py", "verify_proposals"), ("engine.py", "core")], ["classify"]),
    ("classify", "Matched Records & Exception Classification", "stage", 1000, 320,
     "Give every payment exactly one outcome and every bank row exactly one bucket.",
     "Accepted proposals and unmatched payments.",
     "Outcome per payment: exact, tolerant, fuzzy_id, settlement, amount_mismatch, missing, referred, settlement_mismatch. Bucket per bank row: matched, settlement, mismatch, duplicate, orphan, unexplained_settlement.",
     "Result table and bank-bucket table.",
     [("engine.py", "assemble"), ("engine.py", "bucket_bank"), ("engine.py", "explain")],
     ["b_matched", "b_missing", "b_mismatch", "b_referred", "b_settle", "b_orphan", "b_dup", "b_unexp"]),
    ("final_val", "Final Validation Engine", "stage", 1470, 250,
     "Re-check the finished report independently of the matcher.",
     "Result table, bank buckets, proposals, hashes.",
     "Row conservation, value totals, every match re-checked, no bank row reused, fuzzy evidence, settlement maths and balance continuity (when files are given), SLA aging, unresolved items, identical re-run hash, input fingerprints.",
     "A table of checks with PASS / FAIL / FLAG / N/A.", [("engine.py", "verification_suite")], ["certify"]),
    ("certify", "Certification Decision", "stage", 1470, 380,
     "Decide from the checks only. The AI cannot override it.",
     "The check table.",
     "Any failed critical check gives BLOCKED; any failed evidence check gives UNVERIFIED; otherwise AUTO-CERTIFIED. The dashboard shows CERTIFIED WITH OPEN EXCEPTIONS when exceptions remain.",
     "Certification status and reasons.", [("engine.py", "certify")], ["report"]),
    ("report", "Reconciliation Report", "stage", 1470, 510,
     "What a finance team reads and downloads.",
     "Result table, checks, status.",
     "Builds the audit manifest and certificate hash, suggested journal entries for exceptions, and the dashboard tabs and downloads.",
     "results.csv, exceptions.csv and audit_certificate.json downloads.",
     [("engine.py", "run_all"), ("engine.py", "suggest_entries"), ("app.py", "<module>")], []),
]

BRANCHES = [
    # id, label, color, y, outcomes / bucket, explanation
    ("b_matched", "Matched records", "green", 60, "Payments whose proposal the verifier accepted (exact, tolerant, fuzzy_id, settlement)."),
    ("b_missing", "Unmatched payments (missing)", "red", 145, "Payments with no bank credit that carries id evidence."),
    ("b_mismatch", "Amount / date mismatches", "red", 230, "Id found in the bank, but the amount or date is outside the limits."),
    ("b_referred", "Referred to a person", "amber", 315, "Tied id evidence: the system will not guess."),
    ("b_settle", "Failed settlements", "red", 400, "A settlement-report group whose maths did not match the bank credit."),
    ("b_orphan", "Unmatched bank entries (orphans)", "amber", 485, "Bank rows with no payment."),
    ("b_dup", "Duplicate bank rows", "amber", 570, "Repeated bank ids, kept out of matching."),
    ("b_unexp", "Unexplained settlement credits", "amber", 655, "Settlement-style credits with no settlement report."),
]


def workflow_graph(scan, counts=None):
    """counts: dict from about.metrics.live_counts (or None before a run)."""
    nodes, edges = [], []
    funcs = scan["functions"]

    def impl_text(impl):
        out, ok_all = [], True
        for f, fn in impl:
            if fn == "<module>":
                present = f in scan["files"]
                out.append(f"{f} (script level)" if present else f"{f} - not found")
            else:
                present = f"{f}::{fn}" in funcs
                out.append(f"{f} -> {fn}()" if present else f"{f} -> {fn}() - NOT FOUND")
            ok_all &= present
        return "; ".join(out), ok_all

    for sid, label, kind, x, y, purpose, inp, proc, outp, impl, nxt in STAGES:
        text, ok = impl_text(impl)
        n = dict(id=sid, label=label, kind=kind, category={"source": "Input", "stage": "Processing"}[kind],
                 x=x, y=y, shape="box", w=150, h=54, file=impl[0][0], func=impl[0][1],
                 tip=label, verified=ok,
                 details=[["Purpose", purpose], ["Input", inp], ["Processing", proc], ["Output", outp],
                          ["Implemented in", text + ("" if ok else "   (not all found in this repository)")],
                          ["Next", ", ".join(x2.replace("_", " ") for x2 in nxt) if nxt else "end of pipeline"]])
        if sid == "final_val":
            n["category"] = "Validation"
        if sid in ("certify", "report"):
            n["category"] = "Validation" if sid == "certify" else "Report"
        nodes.append(n)
        for t in nxt:
            edges.append(dict(source=sid, target=t, kind="flow", flow=True,
                              color=COLORS["blue"], explain=f"{label} passes its output to {t}"))
    colors = {"green": COLORS["green"], "red": COLORS["red"], "amber": COLORS["amber"]}
    for bid, label, col, y, why in BRANCHES:
        c = (counts or {}).get(bid)
        det = [["Meaning", why]]
        tip = label
        if c is not None:
            det.append(["In this run", f"{c['count']:,} {c['unit']}" + (f", Rs {c['amount']:,.2f}" if c.get("amount") is not None else "")])
            tip = f"{label}: {c['count']:,}"
        nodes.append(dict(id=bid, label=label + (f"  ({c['count']:,})" if c is not None else ""), kind="outcome",
                          category={"green": "Matched", "red": "Exception", "amber": "Held / unresolved"}[col],
                          x=1230, y=y, shape="box", w=200, h=44, tip=tip, color=colors[col], file="engine.py", func="",
                          details=det))
        edges.append(dict(source="classify", target=bid, kind="flow", flow=True, color=colors[col],
                          explain=f"classification sends records to: {label}"))
        edges.append(dict(source=bid, target="final_val", kind="flow", flow=True, color=colors[col],
                          explain=f"{label} are included in the final validation (row conservation, totals)"))
    cats = [dict(name="Input", color=COLORS["blue"]), dict(name="Processing", color=COLORS["blue"]),
            dict(name="Matched", color=COLORS["green"]), dict(name="Exception", color=COLORS["red"]),
            dict(name="Held / unresolved", color=COLORS["amber"]), dict(name="Validation", color=COLORS["green"]),
            dict(name="Report", color=COLORS["blue"])]
    for n in nodes:
        n["r"] = 12
    return dict(nodes=nodes, edges=edges, categories=cats,
                legend=[dict(color=COLORS["blue"], label="Payment / processing"), dict(color=COLORS["green"], label="Matched / passed"),
                        dict(color=COLORS["amber"], label="Held / unresolved"), dict(color=COLORS["red"], label="Mismatch / failed")])


OUTCOME_BRANCH = {"exact": "b_matched", "tolerant": "b_matched", "fuzzy_id": "b_matched", "settlement": "b_matched",
                  "missing": "b_missing", "amount_mismatch": "b_mismatch", "referred": "b_referred",
                  "settlement_mismatch": "b_settle"}


def workflow_path(outcome):
    branch = OUTCOME_BRANCH.get(outcome)
    base = ["src_pay", "ingest", "normalise", "validate_in", "match", "classify"]
    return base + ([branch] if branch else []) + ["final_val", "certify", "report"]


# ------------------------------------------------------------------ validation pipeline
STATUS_COLORS = {"PASS": COLORS["green"], "HOLD": COLORS["amber"], "FAIL": COLORS["red"],
                 "UNVERIFIED": "#94a3b8", "NOT IMPLEMENTED": "#475569"}


LANES = [("1  INPUTS AND DUPLICATES", [0, 1, 2, 3]), ("2  MATCH CORRECTNESS", [4, 5, 6]), ("3  ACCOUNTING AND AUDIT", [7, 8, 9])]


def validation_graph(rows, out, state, state_text, path_steps=None):
    """Final validation pipeline laid out in three lanes that all feed one certification gate.

    rows: output of validation_view.pipeline_rows(out["checks"]); out: engine output; state: CERTIFIED / HOLD / FAILED.
    Returns (graph, path) for about.widget.build_html(mode='flow').
    """
    checks = out["checks"]
    nodes, edges = [], []
    lane_y = [110, 230, 350]
    gate_y = 230
    for li, (title, members) in enumerate(LANES):
        members = [m for m in members if m < len(rows)]
        worst = max((rows[m]["status"] for m in members), key=lambda s: ["PASS", "UNVERIFIED", "NOT IMPLEMENTED", "HOLD", "FAIL"].index(s)) if members else "PASS"
        nodes.append(dict(id=f"lane{li}", label=title, kind="lane", category="Lane", color=COLORS["blue"], x=95, y=lane_y[li],
                          shape="box", w=150, h=56, r=12, file="engine.py", func="verification_suite", tip=title,
                          details=[["Lane", title], ["Steps", ", ".join(rows[m]["step"] for m in members)],
                                   ["Worst result in this lane", worst]]))
        prev = f"lane{li}"
        for k, m in enumerate(members):
            r = rows[m]
            col = STATUS_COLORS[r["status"]]
            det = [["Status", r["status"]]] + [[f"Evidence {n + 1}", e] for n, e in enumerate(r["evidence"])]
            if r["note"]:
                det.append(["Note", r["note"]])
            det.append(["Engine checks", "; ".join(r["checks"]) or "none"])
            det.append(["Implemented in", "engine.py -> verification_suite()"])
            nodes.append(dict(id=f"v{m}", label=f"{r['step']} - {r['status']}", kind="check", category=r["status"], color=col,
                              x=290 + k * 205, y=lane_y[li], shape="box", w=180, h=60, r=12, file="engine.py",
                              func="verification_suite", tip=f"{r['step']}: {r['status']}", details=det))
            edges.append(dict(source=prev, target=f"v{m}", kind="flow", flow=True, color=col,
                              explain=f"'{r['step']}' follows in this lane"))
            prev = f"v{m}"
        edges.append(dict(source=prev, target="gate", kind="flow", flow=True, color=STATUS_COLORS[worst],
                          explain=f"Lane {li + 1} results go to the certification gate"))
    crit_fail = int(((checks["severity"] == "critical") & (checks["status"] == "FAIL")).sum())
    evid_fail = int(((checks["severity"] == "evidence") & (checks["status"] == "FAIL")).sum())
    tally = checks.groupby(["severity", "status"]).size().reset_index(name="n")
    gate_col = COLORS["green"] if state == "CERTIFIED" else (COLORS["amber"] if state == "HOLD" else COLORS["red"])
    nodes.append(dict(id="gate", label="Certification gate", kind="gate", category=state, color=gate_col, x=1130, y=gate_y, shape="box",
                      w=170, h=70, r=12, file="engine.py", func="certify", tip="certify()",
                      details=[["Rule", "Any failed critical check -> BLOCKED (FAILED). Any failed evidence check -> UNVERIFIED (HOLD). Otherwise AUTO-CERTIFIED (CERTIFIED)."],
                               ["Failed critical checks", crit_fail], ["Failed evidence checks", evid_fail],
                               ["Checks by severity and status", "; ".join(f"{a} {b}: {n}" for a, b, n in tally.itertuples(index=False))],
                               ["Decided from", "the check table only; the AI proposals cannot override it"],
                               ["Implemented in", "engine.py -> certify()"]]))
    open_n = int((out["res"]["status"] == "exception").sum())
    nodes.append(dict(id="state", label=state, kind="decision", category=state, color=gate_col, x=1360, y=gate_y, shape="box",
                      w=150, h=70, r=12, file="engine.py", func="certify", tip=state_text,
                      details=[["Decision", state], ["Engine status", out["status"]], ["Meaning", state_text],
                               ["Open exceptions", f"{open_n:,} (still listed and explained; certification does not mean they are resolved)"],
                               ["Reasons", "; ".join(out["reasons"]) or "none"]]))
    edges.append(dict(source="gate", target="state", kind="flow", flow=True, color=gate_col, explain="The gate issues the decision"))
    names = list(dict.fromkeys(n["category"] for n in nodes))
    cats = [dict(name=c, color=STATUS_COLORS.get(c, COLORS["blue"] if c == "Lane" else gate_col)) for c in names]
    path = None
    if path_steps:
        path = [f"v{m}" for m in sorted(path_steps)] + ["gate", "state"]
    return dict(nodes=nodes, edges=edges, categories=cats,
                legend=[dict(color=COLORS["green"], label="PASS"), dict(color=COLORS["amber"], label="HOLD"),
                        dict(color=COLORS["red"], label="FAIL"), dict(color="#94a3b8", label="UNVERIFIED (data not supplied)")]), path
