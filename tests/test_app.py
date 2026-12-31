"""Runs every page of app.py against a fake Streamlit using the real engine and the generated data."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import fake_streamlit  # noqa: E402


os.environ["FC_AUDIT_LOG"] = os.path.join(tempfile.mkdtemp(), "audit_log.jsonl")


def run_app(page, pre=None, pick=None, keep=False):
    for m in [k for k in sys.modules if k in ("ui", "audit") or k.startswith("about")]:
        del sys.modules[m]
    st = fake_streamlit.install(pick or {})
    st.session_state.update(page=page, page_init=True,
                            user=dict(username="tester", role="admin"),
                            reviewer="tester", _reviewer_logged="tester")
    st.session_state.update(pre or {})
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    g = {"__name__": "__main__", "__file__": str(ROOT / "app.py")}
    exec(compile(src, "app.py", "exec"), g)
    return (st, g) if keep else st


def sample_inputs():
    for p, b in [("payments_5k.csv", "bank_5k.csv"), ("payments_2000.csv", "bank_2000.csv")]:
        if (ROOT / "data" / p).exists() and (ROOT / "data" / b).exists():
            return {"payments": (p, (ROOT / "data" / p).read_bytes()), "bank": (b, (ROOT / "data" / b).read_bytes())}
    return None


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inputs = sample_inputs()
        if not inputs:
            raise unittest.SkipTest("no sample csv files in data/")
        st = run_app("upload", {"inputs": inputs}, {"run_btn": True})
        cls.out = st.session_state.get("out")
        cls.run_state = st.session_state

    def test_run_stores_real_results_and_opens_dashboard(self):
        self.assertIsNotNone(self.out)
        self.assertEqual(self.run_state["page"], "dashboard")
        self.assertEqual(len(self.out["res"]), len(self.out["pay"]))
        self.assertIn("f_outcome", self.run_state)

    def test_every_page_renders_with_and_without_data(self):
        import ui
        for pid in ui.PAGES:
            run_app(pid, {"out": self.out})
            run_app(pid)

    def test_navigation_model(self):
        import ui
        ids = [pid for _, items in ui.NAV for pid, *_ in items]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 12)
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        for pid in ids:
            self.assertIn(f"{pid}=page_", src.replace(" ", "").replace("\n", ""))

    def test_sidebar_marks_only_active_page(self):
        captured = []
        st = fake_streamlit.install({})
        sys.modules.pop("ui", None)
        import ui
        st.button = lambda label, **k: captured.append((k.get("key"), k.get("type")))
        ui.render_sidebar("exceptions", None, "", lambda p: None)
        prim = [k for k, t in captured if t == "primary"]
        self.assertEqual(prim, ["nav_exceptions"])
        self.assertEqual(len([k for k, _ in captured if str(k).startswith("nav_")]), 12)

    def test_status_comes_from_state_only(self):
        import re
        st = run_app("dashboard")
        txt = " ".join(h[1] for h in st.html if h[0] == "md")
        self.assertIn("No dataset loaded", txt)
        self.assertIn("Not validated", txt)
        st = run_app("dashboard", {"out": self.out})
        txt = " ".join(h[1] for h in st.html if h[0] == "md")
        self.assertIn(f'{len(self.out["pay"]):,} payments', txt)
        self.assertIn(self.out["ran_at"], txt)

    def test_audit_trail_records_runs_failures_reviews_and_detects_tampering(self):
        import json
        st, g = run_app("upload", {"inputs": sample_inputs()}, {"run_btn": True}, keep=True)
        rid = st.session_state["run_id"]
        bad = {"payments": ("fraud.csv", b"transaction_id,amount\n1,5\n"), "bank": ("bank.csv", b"payment_id,amount,date\n")}
        st2, g2 = run_app("upload", {"inputs": bad}, {"run_btn": True}, keep=True)
        st3, g3 = run_app("exceptions", {"run_id": rid, "out": st.session_state["out"]}, keep=True)
        ss, pid = st3.session_state, st3.session_state["out"]["res"].query("status == 'exception'")["payment_id"].iloc[0]
        ss["rv_note"] = ""
        g3["submit_review"](pid, "Reject", "missing", 1.0, "Dr A Cr B")
        self.assertIn("note", ss["rv_msg"])
        ss["rv_note"] = "customer confirmed refund"
        g3["submit_review"](pid, "Reject", "missing", 1.0, "Dr A Cr B")
        ss["fee_pct"] = 4.0
        g3["rule_changed"]("fee_pct")
        log = g3["alog"]()
        actions = [e["action"] for e in log.events]
        for a in ("run_started", "run_completed", "run_failed", "exception_review", "rules_changed"):
            self.assertIn(a, actions)
        self.assertEqual(log.reviews(rid)[pid]["detail"]["decision"], "rejected")
        self.assertTrue(log.verify()[0])
        run_app("audit", {"out": st.session_state["out"], "run_id": rid})
        path = log.path
        lines = path.read_text(encoding="utf-8").splitlines()
        i = next(n for n, l in enumerate(lines) if "run_completed" in l)
        rec = json.loads(lines[i]); rec["detail"]["records"] = 1
        lines[i] = json.dumps(rec)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        import audit
        self.assertFalse(audit.Log(path).verify()[0])

    def test_decision_trail_covers_every_payment(self):
        import audit
        tr = audit.decision_trail(self.out)
        self.assertEqual(len(tr), len(self.out["res"]))
        self.assertEqual(tr["payment_id"].nunique(), len(tr))

    def test_missing_files_do_not_run(self):
        st = run_app("upload", {"inputs": {}}, {"run_btn": True})
        self.assertNotIn("out", st.session_state)


if __name__ == "__main__":
    unittest.main()
