"""Audit trail for AI Finance Controller.

An append-only, hash-chained event log written to audit_log.jsonl next to app.py. Each event stores the hash of the previous one, so editing or
deleting an earlier line is detected by verify(). This is tamper-evident, not tamper-proof: anyone who can rewrite the whole file can rebuild it.
Nothing here touches the reconciliation logic.
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

LOG_NAME = "audit_log.jsonl"
CORE = ("seq", "ts", "session", "actor", "action", "target", "detail")
LABELS = {"session_started": "Session started", "run_started": "Run started", "run_completed": "Run completed", "run_failed": "Run failed",
          "run_blocked": "Run blocked", "rules_changed": "Rules changed", "exception_review": "Exception review", "export": "Export",
          "reviewer_changed": "Reviewer changed"}


def default_path(root):
    """audit_log.jsonl next to app.py, unless FC_AUDIT_LOG points elsewhere (used by the tests)."""
    import os
    return Path(os.environ.get("FC_AUDIT_LOG") or Path(root) / LOG_NAME)


def _hash(prev, rec):
    payload = json.dumps({k: rec[k] for k in CORE}, sort_keys=True, default=str)
    return hashlib.sha256((prev + payload).encode()).hexdigest()


class Log:
    def __init__(self, path):
        self.path = Path(path)
        self.write_error = None
        self.events = self._load()

    def _load(self):
        out = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        out.append({"seq": -1, "broken_line": line[:80]})
        return out

    def refresh(self):
        self.events = self._load()
        return self.events

    def add(self, actor, action, target="", detail=None, session=""):
        self.refresh()
        prev = self.events[-1].get("hash", "GENESIS") if self.events else "GENESIS"
        rec = dict(seq=len(self.events) + 1, ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), session=session, actor=actor, action=action,
                   target=str(target), detail=json.loads(json.dumps(detail or {}, default=str)))
        rec["prev_hash"] = prev
        rec["hash"] = _hash(prev, rec)
        self.events.append(rec)
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
            self.write_error = None
        except OSError as e:
            self.write_error = str(e)
        return rec

    def verify(self):
        """(ok, message). Recomputes every hash and checks each link to the previous event."""
        prev = "GENESIS"
        for i, ev in enumerate(self.events, 1):
            if "hash" not in ev or any(k not in ev for k in CORE):
                return False, f"Event {i} is damaged or has been edited."
            if ev["prev_hash"] != prev:
                return False, f"Event {i} does not follow the previous one: an earlier event was removed or changed."
            if _hash(prev, ev) != ev["hash"]:
                return False, f"Event {i} no longer matches its hash: its content was changed."
            prev = ev["hash"]
        return True, f"Chain intact: {len(self.events)} events, each linked to the one before."

    def frame(self):
        rows = [dict(seq=e["seq"], time=e["ts"], session=e["session"], actor=e["actor"], event=LABELS.get(e["action"], e["action"]),
                     action=e["action"], target=e["target"], detail="; ".join(f"{k}={v}" for k, v in e["detail"].items()), hash=e["hash"][:12])
                for e in self.events if "hash" in e]
        return pd.DataFrame(rows, columns=["seq", "time", "session", "actor", "event", "action", "target", "detail", "hash"])

    def reviews(self, run_id):
        """Latest human decision per payment for one run: {payment_id: event}."""
        latest = {}
        for e in self.events:
            if e.get("action") == "exception_review" and e["detail"].get("run_id") == run_id:
                latest[e["target"]] = e
        return latest


def decision_trail(out):
    """One row per payment: what the engine decided, by which rule, with what evidence, and the verifier's verdict. Built from the real run."""
    res, props = out["res"], out["props"].copy()
    props["pid"] = props["payment_ids"].astype(str).str.split(",")
    p = props.explode("pid")
    p["pid"] = p["pid"].str.strip()
    rank = {"accepted": 0, "rejected": 1}
    p = p.assign(_r=p["verdict"].map(rank).fillna(2)).sort_values("_r").drop_duplicates("pid")
    p = p[["pid", "proposal_id", "kind", "verdict", "confidence"]].rename(columns={"pid": "payment_id", "kind": "rule", "confidence": "proposal_confidence"})
    t = res[["payment_id", "amount", "date", "bank_row", "status", "outcome", "confidence", "evidence", "reason"]].merge(p, on="payment_id", how="left")
    t["date"] = pd.to_datetime(t["date"]).dt.strftime("%Y-%m-%d")
    t["verdict"] = t["verdict"].fillna("no proposal")
    t["rule"] = t["rule"].fillna("none")
    return t[["payment_id", "amount", "date", "bank_row", "status", "outcome", "rule", "proposal_id", "verdict", "confidence", "evidence", "reason"]]
