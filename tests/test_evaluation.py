"""Tests for the scoring code in evaluation/run_evaluation.py, using tiny fixtures where the right answer is known by hand."""
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
import engine  # noqa: E402
import run_evaluation as ev  # noqa: E402

DAY = "2026-12-10"


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.pay = pd.DataFrame([dict(payment_id=f"P{i}ABCDEFGH", amount=1000.0, date=DAY) for i in range(4)])
        # P0 exact, P1 exact, P2 missing from bank, P3 has a bank credit that is far too low
        self.bank = pd.DataFrame([dict(payment_id="P0ABCDEFGH", amount=1000.0, date=DAY), dict(payment_id="P1ABCDEFGH", amount=1000.0, date=DAY),
                                  dict(payment_id="P3ABCDEFGH", amount=500.0, date=DAY)])
        self.out = engine.run_all(self.pay, self.bank, None, None, dict(ev.PARAMS), {})

    def key(self, cats):
        return pd.DataFrame(dict(payment_id=self.pay["payment_id"], category=cats))

    def test_counts_when_engine_agrees_with_the_key(self):
        s = ev.score(self.out, self.key(["exact", "exact", "missing", "big_diff"]), None)
        self.assertEqual((s["tp"], s["fp"], s["fn"], s["tn"]), (2, 0, 0, 2))
        self.assertEqual((s["precision"], s["recall"], s["f1"], s["accuracy"]), (1.0, 1.0, 1.0, 1.0))

    def test_incorrect_match_and_missed_match_are_counted(self):
        # Pretend P1 should have been an exception (engine matched it: FP) and P3 should have matched (engine did not: FN).
        s = ev.score(self.out, self.key(["exact", "missing", "missing", "exact"]), None)
        self.assertEqual((s["tp"], s["fp"], s["fn"], s["tn"]), (1, 1, 1, 1))
        self.assertAlmostEqual(s["precision"], 0.5)
        self.assertAlmostEqual(s["recall"], 0.5)
        self.assertAlmostEqual(s["f1"], 0.5)
        self.assertAlmostEqual(s["accuracy"], 0.5)

    def test_key_must_cover_every_payment(self):
        short = self.key(["exact"] * 4).iloc[:3]
        with self.assertRaises(ValueError):
            ev.score(self.out, short, None)

    def test_wrong_bank_row_is_an_incorrect_match(self):
        k = self.key(["exact"] * 4).assign(bank_id=["P1ABCDEFGH", "P1ABCDEFGH", "", "P3ABCDEFGH"])  # P0 is claimed to belong to P1's row
        s = ev.score(self.out, k, "key-column")
        self.assertEqual(s["wrong_pairs"], 1)
        self.assertEqual(s["fp"], 1)


class DatasetFiles(unittest.TestCase):
    def test_answer_keys_cover_every_payment(self):
        for name, cfg in ev.DATASETS.items():
            pay = ev.read(ev.DATA / cfg["payments"])
            key = ev.read(ev.DATA / cfg["key"])
            self.assertTrue(set(pay["payment_id"].str.upper()) <= set(key["payment_id"].str.upper()), name)


if __name__ == "__main__":
    unittest.main()
