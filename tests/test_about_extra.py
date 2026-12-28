"""Tests for the Follow the Money graph, validation pipeline, evidence, exception explorer, replay and pages.

Run from the repository root:  python -m unittest discover -s tests -v
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))

import engine  # noqa: E402
from test_about import make_out  # noqa: E402
from about import evidence, exceptions_view, graphs, metrics, replay, scanner, twosided, validation_view, walkthrough, widget  # noqa: E402


def scripts(html):
    return re.findall(r"<script>(.*?)</script>", html, flags=re.S)


class ExtraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = make_out()
        cls.scan = scanner.scan_repo(ROOT)
        cls.ex = walkthrough.find_examples(cls.out)

    def test_scanner_skips_virtual_environments(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "app.py").write_text("import engine\n"); (d / "engine.py").write_text("def f():\n    return 1\n")
            (d / "venv" / "Lib" / "site-packages").mkdir(parents=True)
            (d / "venv" / "Lib" / "site-packages" / "junk.py").write_text("def junk():\n    pass\n")
            (d / "about").mkdir(); (d / "about" / "x.py").write_text("def x():\n    pass\n")
            found = scanner.scan_repo(d)
            self.assertEqual(sorted(found["files"]), ["app.py", "engine.py"])
            self.assertEqual([p.name for p in scanner.iter_py(d)], ["app.py", "engine.py"])

    def test_two_sided_graph_matches_engine_output(self):
        res, bank = self.out["res"].set_index("payment_id"), self.out["bb"].set_index("row_id")
        pids = twosided.pick_window(self.out, 20, None, None)
        g, path = twosided.build(self.out, pids, pids[0])
        ids = {n["id"] for n in g["nodes"]}
        self.assertEqual(len(ids), len(g["nodes"]))
        for e in g["edges"]:
            self.assertIn(e["source"], ids); self.assertIn(e["target"], ids)
        for n in g["nodes"]:
            if n["kind"] == "payment":
                r = res.loc[n["func"]]
                self.assertIn(["Result", f"{r['outcome']} ({r['status']})"], n["details"])
                self.assertIn(["Amount", f"Rs {r['amount']:,.2f}"], n["details"])
            if n["kind"] == "bank":
                b = bank.loc[int(n["id"].split("::")[1])]
                self.assertIn(["Amount", f"Rs {b['amount']:,.2f}"], n["details"])
        for e in g["edges"]:
            if e["kind"] == "flow":
                pid = e["source"].split("::")[1]; row = int(e["target"].split("::")[1])
                self.assertEqual(int(res.loc[pid, "bank_row"]), row)
        self.assertEqual(path[0], f"p::{pids[0]}")

    def test_checks_for_uses_real_checks(self):
        ck = self.out["checks"]
        for outcome in ("exact", "fuzzy_id", "missing", "amount_mismatch", "referred"):
            rel = twosided.checks_for(ck, outcome)
            self.assertTrue(set(rel["check"]) <= set(ck["check"]))
            self.assertTrue(rel["check"].str.contains("accounted for exactly once").any())
        self.assertTrue(twosided.checks_for(ck, "fuzzy_id")["check"].str.contains("fuzzy match").any())
        self.assertTrue(twosided.checks_for(ck, "missing")["check"].str.contains("exceptions re-confirmed").any())

    def test_validation_graph(self):
        rows = validation_view.pipeline_rows(self.out["checks"])
        g, path = graphs.validation_graph(rows, self.out, "CERTIFIED", "text", [0, 1, 2])
        checks_nodes = [n for n in g["nodes"] if n["kind"] == "check"]
        self.assertEqual(len(checks_nodes), len(rows))
        self.assertEqual(len(g["nodes"]), len(rows) + len(graphs.LANES) + 2)
        ids = {n["id"] for n in g["nodes"]}
        self.assertTrue(all(e["source"] in ids and e["target"] in ids for e in g["edges"]))
        self.assertTrue(all(p in ids for p in path))
        for n, r in zip(checks_nodes, sorted(rows, key=lambda r: [x["step"] for x in rows].index(r["step"]))):
            self.assertIn(r["status"], n["label"])
        for gate_in in [e for e in g["edges"] if e["target"] == "gate"]:
            self.assertTrue(gate_in["source"].startswith("v"))

    def test_replay_counts_match_outcomes(self):
        res = self.out["res"]
        items = list(zip(res["payment_id"], res["outcome"]))
        h = replay.build_html(items, 400, "note")
        start = h.index("const D = ") + len("const D = ")
        data, _ = json.JSONDecoder().raw_decode(h[start:])
        self.assertEqual(len(data["items"]), len(items))
        by = pd.Series([i["b"] for i in data["items"]]).value_counts().to_dict()
        want = res["outcome"].map(lambda o: "matched" if o in replay.MATCHED else o).value_counts().to_dict()
        self.assertEqual(by, want)
        if shutil.which("node"):
            for s in scripts(h):
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                    f.write(s)
                self.assertEqual(subprocess.run(["node", "--check", f.name], capture_output=True, text=True).returncode, 0)

    def test_evidence_and_recompute(self):
        ev = evidence.evidence(self.out)
        tot = dict(ev["totals"])
        self.assertEqual(tot["Payment value (all payments)"], tot["  of which matched"] + tot["  of which open exceptions"])
        r = evidence.recompute(self.out)
        self.assertTrue(r["same"])
        ev_rows = evidence.audit_events(self.out)
        self.assertEqual(list(ev_rows["step"]), list(range(1, 9)))

    def test_exception_explorer_numbers(self):
        res, bb = self.out["res"], self.out["bb"]
        ct = exceptions_view.category_table(self.out).set_index("key")
        for k in ("missing", "amount_mismatch", "referred", "settlement_mismatch"):
            self.assertEqual(int(ct.loc[k, "count"]), int((res["outcome"] == k).sum()))
        for k in ("orphan", "duplicate", "unexplained_settlement"):
            self.assertEqual(int(ct.loc[k, "count"]), int((bb["bucket"] == k).sum()))
        self.assertEqual(len(exceptions_view.missing_subreasons(self.out)), int((res["outcome"] == "missing").sum()))
        table, chart, kind, note = exceptions_view.detail(self.out, "amount_mismatch")
        self.assertEqual(len(table), int((res["outcome"] == "amount_mismatch").sum()))
        self.assertTrue((table["shortfall_pct"] > self.out["params"]["fee_pct"]).all())

    def test_follow_the_money_views_use_real_numbers(self):
        from html.parser import HTMLParser
        from about import follow

        class Balance(HTMLParser):
            def __init__(self):
                super().__init__(); self.stack, self.bad = [], []
            def handle_starttag(self, tag, attrs):
                if tag not in ("br", "img", "hr", "input", "meta"): self.stack.append(tag)
            def handle_endtag(self, tag):
                if not self.stack or self.stack[-1] != tag: self.bad.append(tag)
                else: self.stack.pop()

        res = self.out["res"].set_index("payment_id")
        for name, ids in self.ex.items():
            pid = ids[0]
            t = walkthrough.trace_payment(self.out, pid)
            rel = twosided.checks_for(self.out["checks"], t["outcome"], t["has_duplicate_bank_row"])
            for html_ in (follow.hero_html(t), follow.compare_html(t), follow.story_html(t, self.out), follow.steps_html(t, self.out, rel),
                          follow.checks_html(rel, self.out)):
                b = Balance(); b.feed(html_)
                self.assertEqual((b.bad, b.stack), ([], []), name)
            hero = follow.hero_html(t)
            self.assertIn(pid, hero); self.assertIn(f"{res.loc[pid, 'amount']:,.2f}", hero)
            self.assertEqual(len(follow.steps(t, self.out, rel)), 5)
            if t["outcome"] == "amount_mismatch":
                self.assertIn(f"{abs(t['amount'] - t['matched_bank']['amount']):,.2f}", follow.story(t, self.out))
            if t["outcome"] == "missing":
                self.assertNotIn("NaN", hero)
        ids = twosided.pick_window(self.out, 10, None, None)
        led = follow.ledger_html(self.out, ids, ids[0])
        self.assertEqual(led.count('class="sel"'), 1)
        for pid in ids:
            self.assertIn(pid, led)

    def test_pages_render_with_fake_streamlit(self):
        import fake_streamlit
        for out in (self.out, dict(self.out, km=None), None):
            st = fake_streamlit.install()
            for m in [k for k in sys.modules if k in ("about.page",)]:
                del sys.modules[m]
            import about.page as page
            for sec in page.SECTIONS:
                st.session_state.clear(); st.pick = {"about_section": sec}
                page.render_about_page(out, ROOT, sections=page.SECTIONS)
            sys.modules.pop("about.page", None)
            import about.page as page
            for sec in page.SECTIONS:
                st.session_state.clear()
                page.render_section(sec, out, ROOT)

    def test_browser_smoke(self):
        try:
            from playwright.sync_api import sync_playwright
            pw = sync_playwright().start(); browser = pw.chromium.launch()
        except Exception as e:  # playwright or its browser not installed
            self.skipTest(f"playwright unavailable: {e}")
        try:
            sel = self.ex["Correct match"][0]
            g2, p2 = twosided.build(self.out, twosided.pick_window(self.out, 14, None, sel), sel)
            rows = validation_view.pipeline_rows(self.out["checks"])
            gv, pv = graphs.validation_graph(rows, self.out, "CERTIFIED", "t", [0, 1])
            pages = {"two": widget.build_html(g2, "flow", 700, path=p2, path_label="x"),
                     "val": widget.build_html(gv, "flow", 600, path=pv, path_label="x"),
                     "code": widget.build_html(graphs.code_graph(self.scan), "force", 700, path=graphs.code_path(self.scan, "exact"), path_label="x"),
                     "wf": widget.build_html(graphs.workflow_graph(self.scan, metrics.live_counts(self.out)), "flow", 700)}
            res = self.out["res"]
            pages["replay"] = replay.build_html(list(zip(res["payment_id"], res["outcome"])), 460, "n")
            with tempfile.TemporaryDirectory() as d:
                ctx = browser.new_context(viewport={"width": 1400, "height": 800})
                for name, html in pages.items():
                    f = Path(d) / f"{name}.html"; f.write_text(html, encoding="utf-8")
                    pg = ctx.new_page(); errs = []
                    pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                    pg.on("console", lambda m, errs=errs: errs.append(m.text) if m.type == "error" else None)
                    pg.goto(f.as_uri()); pg.wait_for_timeout(3000)
                    if name == "replay":
                        pg.click("button[data-r='200']"); pg.wait_for_timeout(2500)
                        st = pg.evaluate("__replay.state()")
                        self.assertEqual(st["done"], st["N"])
                    else:
                        self.assertGreater(pg.evaluate("document.querySelectorAll('.node').length"), 3)
                    self.assertEqual(errs, [], f"{name}: {errs}")
                    pg.close()
        finally:
            browser.close(); pw.stop()


if __name__ == "__main__":
    unittest.main()
