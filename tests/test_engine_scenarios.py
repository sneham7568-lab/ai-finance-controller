"""Scenario tests for the reconciliation engine.

Each test builds a tiny hand-made payment and bank table, runs the real engine.run_all(), and asserts what the engine actually decides.
They document current behaviour. They do not tune the matching rules.
Run:  python -m unittest tests.test_engine_scenarios -v
"""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import engine  # noqa: E402

DAY = "2026-12-10"


def pay(*rows):
    return pd.DataFrame([dict(payment_id=i, amount=a, date=d) for i, a, d in rows])


def run(payments, bank, settle=None, balances=None, **rules):
    p = dict(fee_pct=3.0, day_window=2, sla_days=3, max_unresolved=0)
    p.update(rules)
    frame = lambda x: None if x is None else pd.DataFrame(x)
    return engine.run_all(payments, bank, frame(settle), frame(balances), p, {})


def row(out, pid):
    return out["res"].set_index("payment_id").loc[pid]


def check(out, text, field="status"):
    c = out["checks"]
    return c[c["check"].str.contains(text, regex=False)].iloc[0][field]


class MatchingScenarios(unittest.TestCase):
    def test_exact_match(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 1000.0, DAY)))
        self.assertEqual((row(o, "P1ABCDEF")["status"], row(o, "P1ABCDEF")["outcome"]), ("matched", "exact"))
        self.assertEqual(o["status"], "AUTO-CERTIFIED")

    def test_fee_inside_limit_matches_and_outside_is_an_exception(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY), ("P2ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 980.0, DAY), ("P2ABCDEF", 950.0, DAY)))
        self.assertEqual(row(o, "P1ABCDEF")["outcome"], "tolerant")
        self.assertEqual((row(o, "P2ABCDEF")["status"], row(o, "P2ABCDEF")["outcome"]), ("exception", "amount_mismatch"))
        self.assertIn("short", row(o, "P2ABCDEF")["reason"])

    def test_bank_credit_larger_than_payment_is_never_a_fee(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 1010.0, DAY)))
        self.assertEqual(row(o, "P1ABCDEF")["outcome"], "amount_mismatch")
        self.assertIn("over", row(o, "P1ABCDEF")["reason"])

    def test_fee_limit_follows_the_rule_setting(self):
        data = (pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 950.0, DAY)))
        self.assertEqual(row(run(*data), "P1ABCDEF")["status"], "exception")
        self.assertEqual(row(run(*data, fee_pct=6.0), "P1ABCDEF")["status"], "matched")

    def test_date_gap_inside_window_matches(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 1000.0, "2026-12-12")))
        self.assertEqual(row(o, "P1ABCDEF")["status"], "matched")

    def test_date_gap_outside_window_is_an_exception(self):
        # Known limitation (docs/limitations.md): a date-only gap is reported with the outcome label "amount_mismatch".
        o = run(pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 1000.0, "2026-12-15")))
        self.assertEqual(row(o, "P1ABCDEF")["status"], "exception")
        self.assertEqual(row(o, "P1ABCDEF")["outcome"], "amount_mismatch")

    def test_missing_bank_record(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY), ("P2ABCDEF", 500.0, DAY)), pay(("P1ABCDEF", 1000.0, DAY)))
        self.assertEqual((row(o, "P2ABCDEF")["status"], row(o, "P2ABCDEF")["outcome"]), ("exception", "missing"))
        self.assertIn("No entry", o["entries"].set_index("item").loc["P2ABCDEF", "suggested_entry"])

    def test_missing_payment_record_becomes_an_orphan_bank_row(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 1000.0, DAY), ("X9ORPHAN", 777.0, DAY)))
        self.assertEqual(o["bb"].set_index("payment_id").loc["X9ORPHAN", "bucket"], "orphan")
        entry = o["entries"][o["entries"]["item"].str.contains("X9ORPHAN")].iloc[0]["suggested_entry"]
        self.assertIn("Unidentified receipts", entry)
        self.assertEqual(o["status"], "AUTO-CERTIFIED")

    def test_duplicate_bank_row_is_kept_out_of_matching(self):
        o = run(pay(("P1ABCDEF", 1000.0, DAY)), pay(("P1ABCDEF", 1000.0, DAY), ("P1ABCDEF", 1000.0, DAY)))
        self.assertEqual(row(o, "P1ABCDEF")["status"], "matched")
        self.assertEqual(sorted(o["bb"]["bucket"]), ["duplicate", "matched"])
        self.assertEqual(check(o, "Bank value across buckets"), "PASS")
        self.assertTrue(any("Reverse duplicate credit" in s for s in o["entries"]["suggested_entry"]))

    def test_one_edit_id_typo_is_matched_with_evidence(self):
        o = run(pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("Q1ABCDEFGH", 1000.0, DAY)))
        r = row(o, "P1ABCDEFGH")
        self.assertEqual(r["outcome"], "fuzzy_id")
        self.assertIn("differs from", r["evidence"])
        self.assertEqual(check(o, "fuzzy match has independent id evidence"), "PASS")

    def test_amount_and_date_alone_are_never_enough(self):
        o = run(pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("ZZZZZZZZZZ", 1000.0, DAY)))
        self.assertEqual(row(o, "P1ABCDEFGH")["outcome"], "missing")
        self.assertIn("verifier rejected", row(o, "P1ABCDEFGH")["reason"])
        self.assertEqual(o["bb"].iloc[0]["bucket"], "orphan")

    def test_id_more_than_two_edits_away_is_not_matched(self):
        o = run(pay(("ABCDEFGHIJ", 1000.0, DAY)), pay(("XYZDEFGHIJ", 1000.0, DAY)))
        self.assertEqual(row(o, "ABCDEFGHIJ")["status"], "exception")

    def test_ambiguous_candidates_are_referred_to_a_person(self):
        pays, bank = pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("Q1ABCDEFGH", 1000.0, DAY), ("R1ABCDEFGH", 1000.0, DAY))
        o = run(pays, bank)
        self.assertEqual(row(o, "P1ABCDEFGH")["outcome"], "referred")
        self.assertEqual(o["status"], "UNVERIFIED")
        self.assertEqual(run(pays, bank, max_unresolved=1)["status"], "AUTO-CERTIFIED")

    def test_run_with_no_proposals_does_not_crash(self):
        # Regression: engine.verify_proposals used to raise KeyError when no proposal was made at all.
        o = run(pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("Z999", 5.0, DAY)))
        self.assertEqual(row(o, "P1ABCDEFGH")["outcome"], "missing")
        self.assertEqual(len(o["props"]), 0)


class FinancialConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = [("P%dABCDEFGH" % i, 100.0 * (i + 1), DAY) for i in range(8)]
        bank = [rows[0], (rows[1][0], 190.0, DAY), (rows[2][0], 100.0, DAY), ("Q3ABCDEFGH", 400.0, DAY), rows[0], ("X1ORPHAN", 55.5, DAY)]
        cls.out = run(pay(*rows), pay(*bank))

    def test_every_payment_is_accounted_for_once(self):
        o = self.out
        self.assertEqual(len(o["res"]), 8)
        self.assertTrue(o["res"]["payment_id"].is_unique)

    def test_value_is_conserved_in_decimal(self):
        o = self.out
        total = sum(engine.D(x) for x in o["pay"]["amount"])
        split = sum(engine.D(x) for x in o["res"].loc[o["res"]["status"] == "matched", "amount"]) + \
            sum(engine.D(x) for x in o["res"].loc[o["res"]["status"] == "exception", "amount"])
        self.assertEqual(total, split)
        self.assertEqual(total, Decimal("3600.00"))

    def test_every_bank_row_lands_in_exactly_one_bucket(self):
        o = self.out
        self.assertEqual(len(o["bb"]), len(o["bank"]))
        self.assertEqual(o["bb"]["row_id"].nunique(), len(o["bank"]))
        bank_total = sum(engine.D(x) for x in o["bank"]["amount"])
        self.assertEqual(bank_total, sum(engine.D(x) for x in o["bb"]["amount"]))

    def test_structural_checks_pass(self):
        o = self.out
        for text in ("Every payment accounted for exactly once", "Every bank row in exactly one bucket", "Payment value = matched + exception",
                     "Bank value across buckets", "No bank row used by two payments"):
            self.assertEqual(check(o, text), "PASS", text)

    def test_same_inputs_give_the_same_result_hash(self):
        a, b = self.out, run(pay(*[("P%dABCDEFGH" % i, 100.0 * (i + 1), DAY) for i in range(8)]),
                              pay(("P0ABCDEFGH", 100.0, DAY), ("P1ABCDEFGH", 190.0, DAY), ("P2ABCDEFGH", 100.0, DAY), ("Q3ABCDEFGH", 400.0, DAY),
                                  ("P0ABCDEFGH", 100.0, DAY), ("X1ORPHAN", 55.5, DAY)))
        self.assertEqual(a["manifest"]["result_sha256"], b["manifest"]["result_sha256"])
        self.assertEqual(check(a, "identical output hash"), "PASS")


class CertificationPaths(unittest.TestCase):
    def test_certify_reads_only_the_check_table(self):
        mk = lambda sev, st: pd.DataFrame([dict(check="c", severity=sev, status=st)])
        self.assertEqual(engine.certify(mk("critical", "PASS"))[0], "AUTO-CERTIFIED")
        self.assertEqual(engine.certify(mk("evidence", "FAIL"))[0], "UNVERIFIED")
        self.assertEqual(engine.certify(mk("critical", "FAIL"))[0], "BLOCKED")
        self.assertEqual(engine.certify(mk("info", "FLAG"))[0], "AUTO-CERTIFIED")
        both = pd.concat([mk("critical", "FAIL"), mk("evidence", "FAIL")])
        self.assertEqual(engine.certify(both)[0], "BLOCKED")

    def test_correct_settlement_matches_all_its_payments(self):
        pays = pay(*[("P%dABCDEFGH" % i, 1000.0, DAY) for i in range(3)])
        settle = [dict(settlement_id="SETL001", payment_id="P%dABCDEFGH" % i, amount=1000.0, fee=10.0) for i in range(3)]
        o = run(pays, pay(("SETL001", 2970.0, "2026-12-11")), settle)
        self.assertEqual(set(o["res"]["outcome"]), {"settlement"})
        self.assertEqual(o["status"], "AUTO-CERTIFIED")

    def test_wrong_settlement_total_blocks_the_report(self):
        pays = pay(*[("P%dABCDEFGH" % i, 1000.0, DAY) for i in range(3)])
        settle = [dict(settlement_id="SETL001", payment_id="P%dABCDEFGH" % i, amount=1000.0, fee=10.0) for i in range(3)]
        o = run(pays, pay(("SETL001", 2900.0, "2026-12-11")), settle)
        self.assertEqual(o["status"], "BLOCKED")
        self.assertEqual(set(o["res"]["outcome"]), {"settlement_mismatch"})

    def test_unexplained_settlement_credit_holds_the_report(self):
        o = run(pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("P1ABCDEFGH", 1000.0, DAY), ("SETL999", 500.0, "2026-12-11")))
        self.assertEqual(o["status"], "UNVERIFIED")
        self.assertEqual(o["bb"].set_index("payment_id").loc["SETL999", "bucket"], "unexplained_settlement")

    def test_balance_continuity_break_blocks_the_report(self):
        pays, bank = pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("P1ABCDEFGH", 1000.0, DAY))
        good = [dict(date=DAY, opening_balance=0.0, closing_balance=1000.0)]
        bad = [dict(date=DAY, opening_balance=0.0, closing_balance=999.0)]
        self.assertEqual(run(pays, bank, None, good)["status"], "AUTO-CERTIFIED")
        self.assertEqual(run(pays, bank, None, bad)["status"], "BLOCKED")


class FeeBoundary(unittest.TestCase):
    """The 3% fee limit is decided in Decimal by both the proposal stage and the verifier."""

    def test_fee_exactly_at_the_limit_matches(self):
        # 299.00 paid, 290.03 credited: gap Rs 8.97 is exactly 3% of 299.
        o = run(pay(("P1ABCDEFGH", 299.0, DAY)), pay(("P1ABCDEFGH", 290.03, DAY)))
        self.assertEqual(row(o, "P1ABCDEFGH")["outcome"], "tolerant")
        self.assertEqual(row(o, "P1ABCDEFGH")["status"], "matched")
        self.assertNotEqual(check(o, "Reported exceptions re-confirmed"), "FAIL")
        self.assertNotEqual(o["status"], "BLOCKED")

    def test_fee_just_inside_the_limit_matches(self):
        o = run(pay(("P1ABCDEFGH", 299.0, DAY)), pay(("P1ABCDEFGH", 290.04, DAY)))
        self.assertEqual(row(o, "P1ABCDEFGH")["status"], "matched")
        self.assertNotEqual(o["status"], "BLOCKED")

    def test_fee_just_outside_the_limit_is_an_exception_and_not_blocked(self):
        # Gap Rs 8.98 is one paisa above 3% of 299.
        o = run(pay(("P1ABCDEFGH", 299.0, DAY)), pay(("P1ABCDEFGH", 290.02, DAY)))
        self.assertEqual(row(o, "P1ABCDEFGH")["outcome"], "amount_mismatch")
        self.assertNotEqual(check(o, "Reported exceptions re-confirmed"), "FAIL")
        self.assertNotEqual(o["status"], "BLOCKED")

    def test_boundary_amounts_that_are_exact_in_floating_point_match(self):
        o = run(pay(("P1ABCDEFGH", 1000.0, DAY)), pay(("P1ABCDEFGH", 970.0, DAY)))
        self.assertEqual(row(o, "P1ABCDEFGH")["status"], "matched")


if __name__ == "__main__":
    unittest.main()
