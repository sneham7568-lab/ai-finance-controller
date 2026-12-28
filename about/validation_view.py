"""Maps the engine's checks onto the validation pipeline shown on the About page."""
import pandas as pd

STATE_MAP = {"AUTO-CERTIFIED": "CERTIFIED", "UNVERIFIED": "HOLD", "BLOCKED": "FAILED"}
STATE_TEXT = {
    "CERTIFIED": "All required certification checks passed. Unresolved exceptions may still exist and stay visible.",
    "HOLD": "Required evidence is incomplete, or unresolved items need review (engine status UNVERIFIED).",
    "FAILED": "A mandatory validation check failed (engine status BLOCKED)."}

# pipeline step -> substrings of the engine check names that implement it
PIPELINE = [
    ("Input file integrity", ["Inputs and rules fingerprinted"]),
    ("Payment record completeness", ["Every payment accounted for exactly once"]),
    ("Bank record completeness", ["Every bank row in exactly one bucket"]),
    ("Duplicate handling", ["Duplicate bank rows detected", "No bank row used by two payments"]),
    ("Reference consistency", ["Every fuzzy match has independent id evidence"]),
    ("Amount consistency", ["Every 1:1 match re-checked", "Reported exceptions re-confirmed"]),
    ("Date consistency", ["Every 1:1 match re-checked"]),
    ("Transaction and accounting totals", ["Payment value = matched", "Bank value across buckets",
                                           "Expected settlement", "Opening + credits"]),
    ("Exception accounting", ["Reported exceptions re-confirmed", "Unresolved items", "Pending items older"]),
    ("Audit and evidence", ["Re-running everything", "Every settlement-style bank credit", "Balances cover"]),
]
NOTES = {
    "Reference consistency": "Exact ids are compared in verify_proposals(); the suite re-checks fuzzy ids only.",
    "Date consistency": "Shares one engine check with amount consistency (amount, fee limit and date window together).",
    "Payment record completeness": "Counts every payment once. Missing columns are rejected on upload; there is no separate null-count check.",
}
RANK = {"FAIL": 4, "HOLD": 3, "UNVERIFIED": 2, "PASS": 1}


def display_status(status, severity):
    if status == "PASS":
        return "PASS"
    if status == "FAIL":
        return "FAIL" if severity == "critical" else "HOLD"
    if status == "FLAG":
        return "HOLD"
    return "UNVERIFIED"  # N/A: the data needed for this check was not supplied


def pipeline_rows(checks):
    rows = []
    for step, keys in PIPELINE:
        hit = checks[checks["check"].apply(lambda c: any(k in c for k in keys))]
        if hit.empty:
            rows.append(dict(step=step, status="NOT IMPLEMENTED", evidence=["No engine check covers this step."],
                             checks=[], note=NOTES.get(step, "")))
            continue
        ev, shown, st, info_only, skipped = [], [], "PASS", True, []
        for _, c in hit.iterrows():
            s = display_status(c["status"], c["severity"])
            shown.append((s, c["severity"]))
            ev.append(f"{s}: {c['check']} - {c['detail']}" + (f" [failed: {c['failed']}]" if c.get("failed") else ""))
            if s == "UNVERIFIED":
                skipped.append(c["check"])
                continue
            if RANK[s] > RANK[st]:
                st = s
            if s != "PASS" and c["severity"] != "info":
                info_only = False
        if all(s == "UNVERIFIED" for s, _ in shown):
            st = "UNVERIFIED"
        note = NOTES.get(step, "")
        if st == "HOLD" and info_only:
            note = (note + " " if note else "") + "HOLD comes from an informational flag only; it does not change the certification state."
        if skipped and st != "UNVERIFIED":
            note = (note + " " if note else "") + "Not run (no data supplied): " + "; ".join(skipped) + "."
        rows.append(dict(step=step, status=st, evidence=ev, checks=list(hit["check"]), note=note))
    return rows


def unmapped_checks(checks):
    used = {c for _, keys in PIPELINE for c in checks["check"] if any(k in c for k in keys)}
    return checks[~checks["check"].isin(used)]
