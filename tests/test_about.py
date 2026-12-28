"""Tests for the About & Architecture package. Run from the repository root:  python -m unittest discover -s tests -v"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import engine  # noqa: E402
from about import graphs, metrics, scanner, validation_view, walkthrough, widget  # noqa: E402


def make_data(n=300, seed=11):
    rng = np.random.default_rng(seed)
    ids = [f"PAY_{i:010d}ABCD" for i in range(n)]
    amt = rng.integers(200, 5000, n).astype(float)
    date = pd.Timestamp("2026-12-01") + pd.to_timedelta(rng.integers(0, 10, n), unit="D")
    pay = pd.DataFrame({"payment_id": ids, "amount": amt, "date": date.strftime("%Y-%m-%d")})
    cats = np.array(["clean"] * n, dtype=object)
    cats[:10], cats[10:20], cats[20:30], cats[30:40] = "missing", "big_diff", "id_typo", "duplicate"
    rows = []
    for i in range(n):
        c = cats[i]
        if c == "missing":
            continue
        a, d, b = amt[i], date[i], ids[i]
        if c == "big_diff":
            a = round(a * 0.5, 2)
        if c == "id_typo":
            b = b[:8] + "X" + b[9:]
        rows.append((b, a, d.strftime("%Y-%m-%d")))
        if c == "duplicate":
            rows.append((b, a, d.strftime("%Y-%m-%d")))
    bank = pd.DataFrame(rows, columns=["payment_id", "amount", "date"])
    key = pd.DataFrame({"payment_id": ids, "category": cats})
    return pay, bank, key


def make_out():
    pay, bank, key = make_data()
    fb = {"payments": pay.to_csv(index=False).encode(), "bank": bank.to_csv(index=False).encode()}
    out = engine.run_all(pay, bank, None, None, dict(fee_pct=3.0, day_window=2, sla_days=3, max_unresolved=0), fb)
    out["km"] = engine.key_metrics(out["res"], key)
    return out


class AboutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scan = scanner.scan_repo(ROOT)
        cls.out = make_out()

    def test_scanner_finds_real_engine_functions(self):
        for f in ("run_all", "certify", "verification_suite", "propose", "verify_proposals", "prepare"):
            self.assertIn(f"engine.py::{f}", self.scan["functions"])
        self.assertTrue(any(e["kind"] == "call" and e["source"] == "engine.py::run_all" and e["target"] == "engine.py::certify"
                            for e in self.scan["edges"]))
        if "app.py" in self.scan["files"]:
            self.assertTrue(any(e["kind"] == "import" and e["source"] == "app.py" and e["target"] == "engine.py"
                                for e in self.scan["edges"]))

    def test_graph_edges_point_to_existing_nodes(self):
        for g in (graphs.code_graph(self.scan), graphs.workflow_graph(self.scan, metrics.live_counts(self.out))):
            ids = {n["id"] for n in g["nodes"]}
            self.assertEqual(len(ids), len(g["nodes"]))
            for e in g["edges"]:
                self.assertIn(e["source"], ids); self.assertIn(e["target"], ids)

    def test_every_workflow_stage_is_backed_by_real_code(self):
        g = graphs.workflow_graph(self.scan)
        missing = [n["label"] for n in g["nodes"] if n.get("verified") is False]
        self.assertEqual(missing, [])

    def test_code_path_follows_source_call_order(self):
        p = graphs.code_path(self.scan, "missing")
        order = [x.split("::")[1] for x in p]
        self.assertLess(order.index("prepare"), order.index("core"))
        self.assertLess(order.index("core"), order.index("verification_suite"))
        self.assertLess(order.index("verification_suite"), order.index("certify"))

    def test_counts_add_up(self):
        c, o = metrics.live_counts(self.out), self.out
        pay_total = sum(c[k]["count"] for k in ("b_matched", "b_missing", "b_mismatch", "b_referred", "b_settle"))
        self.assertEqual(pay_total, len(o["pay"]))
        bank_total = c["b_orphan"]["count"] + c["b_dup"]["count"] + c["b_unexp"]["count"] + int(
            o["bb"]["bucket"].isin(["matched", "settlement", "mismatch"]).sum())
        self.assertEqual(bank_total, len(o["bank"]))

    def test_ground_truth_is_consistent(self):
        gt = metrics.ground_truth(self.out)
        self.assertEqual(gt["true_matches"] + gt["wrong_matches"] + gt["missed_matches"] + gt["correct_exceptions"], len(self.out["pay"]))
        self.assertAlmostEqual(gt["accuracy"], (gt["true_matches"] + gt["correct_exceptions"]) / len(self.out["pay"]))
        o2 = dict(self.out, km=None)
        self.assertIsNone(metrics.ground_truth(o2))

    def test_walkthrough_uses_real_rows(self):
        ex = walkthrough.find_examples(self.out)
        self.assertIn("Correct match", ex)
        for name, ids in ex.items():
            t = walkthrough.trace_payment(self.out, ids[0])
            row = self.out["res"].loc[self.out["res"]["payment_id"] == ids[0]].iloc[0]
            self.assertEqual(t["amount"], float(row["amount"]))
            self.assertEqual(t["outcome"], row["outcome"])
            if t["matched_bank"]:
                b = self.out["bank"].loc[self.out["bank"]["row_id"] == t["matched_bank"]["row_id"]].iloc[0]
                self.assertEqual(t["matched_bank"]["amount"], float(b["amount"]))
            self.assertTrue(all(p in {n["id"] for n in graphs.workflow_graph(self.scan)["nodes"]} for p in t["workflow_path"]))
        self.assertIsNone(walkthrough.trace_payment(self.out, "NOT-A-PAYMENT"))

    def test_validation_pipeline(self):
        rows = validation_view.pipeline_rows(self.out["checks"])
        self.assertEqual(len(rows), 10)
        allowed = {"PASS", "HOLD", "FAIL", "UNVERIFIED", "NOT IMPLEMENTED"}
        self.assertTrue(all(r["status"] in allowed for r in rows))
        self.assertEqual(validation_view.STATE_MAP["AUTO-CERTIFIED"], "CERTIFIED")
        self.assertEqual(validation_view.display_status("FAIL", "critical"), "FAIL")
        self.assertEqual(validation_view.display_status("FAIL", "evidence"), "HOLD")
        self.assertEqual(validation_view.display_status("N/A", "critical"), "UNVERIFIED")
        broken = self.out["checks"].copy()
        broken.loc[broken["check"].str.contains("Every payment accounted"), ["status", "severity"]] = ["FAIL", "critical"]
        self.assertEqual(validation_view.pipeline_rows(broken)[1]["status"], "FAIL")

    def test_widget_html_is_valid(self):
        g = graphs.code_graph(self.scan)
        h = widget.build_html(g, "force", 600, path=graphs.code_path(self.scan, "exact"), path_label="x")
        m = re.search(r"const G = (\{.*?\});\n", h, flags=re.S)
        data = json.loads(m.group(1))
        self.assertEqual(len(data["nodes"]), len(g["nodes"]))
        self.assertNotIn("</script>", m.group(1))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript_syntax(self):
        h = widget.build_html(graphs.workflow_graph(self.scan), "flow", 600)
        for i, s in enumerate(re.findall(r"<script>(.*?)</script>", h, flags=re.S)):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                f.write(s)
            r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript_search_and_neighbours(self):
        g = graphs.code_graph(self.scan)
        core = widget.CORE_JS
        script = core + """
const G = %s; const idx = ReconCore.buildIndex(G.nodes, G.edges);
const hit = G.nodes.filter(n => ReconCore.matches(n, 'verify_proposals')).map(n => n.id);
const nb = [...idx.nb['engine.py::core']];
console.log(JSON.stringify({hit, nb}));""" % json.dumps({"nodes": g["nodes"], "edges": g["edges"]})
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(script)
        r = subprocess.run(["node", f.name], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        self.assertIn("engine.py::verify_proposals", res["hit"])
        self.assertIn("engine.py::propose", res["nb"])


if __name__ == "__main__":
    unittest.main()
