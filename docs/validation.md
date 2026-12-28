# Validation

Two different things are validated, and they answer different questions.

| | Matching accuracy evaluation | Structural validation |
|---|---|---|
| Question | Did the engine pick the right pairs? | Is this report internally consistent? |
| Needs ground truth | Yes | No |
| Runs | On demand, `evaluation/run_evaluation.py` | On every reconciliation |
| Can say "wrong match" | Yes | Only for rule violations it can recompute |

## A. Ground-truth evaluation

Script: `evaluation/run_evaluation.py`. Data: three seeded synthetic sets, each with an answer key (`data/answer_key_*.csv`).

| Set | Generator | Purpose |
|---|---|---|
| `2000` | `scripts/gen_2000.py` (seed 2000) | Planted fee differences, date shifts, missing entries, duplicates, id typos, large differences, orphan bank rows. The key lets the script check the bank row, not only the status. |
| `real` | `scripts/gen_real.py` (seed 7) | 5,000 payments with gateway-style ids and mixed price points. Status-level only. |
| `hard` | `scripts/gen_hard.py` (seed 42) | Many payments share an amount and date, 1 to 3 id typos, fees exactly on the limit, date gaps on and just past the window, decoy bank rows. The key records the correct bank id. |

Definitions (also written into `docs/evaluation_results.md`):

- Expected to match: every planted category except `missing`, `big_diff`, `over_fee`, `date_far`, `typo3`.
- TP: matched and expected to match (and, where the key names the bank row, the right row). FP: matched but expected to be an exception, or the wrong row. FN: exception but expected to match. TN: exception and expected to be one.
- Precision = TP / (TP + FP). Recall = TP / (TP + FN). F1 = 2PR / (P + R). Accuracy = (TP + TN) / total payments.
- The dashboard's "Exception precision / recall" cards use the exception class instead, via `engine.key_metrics`. Both are reported.

What the evaluation has shown: on the 2k synthetic, 5k synthetic and stress-test sets the engine agrees with the key on every payment and the report is certified. The `hard` set includes payments exactly on the 3% fee limit (for example Rs 299 paid, Rs 290.03 credited). An earlier version of the proposal step compared fees in floating point and reported them as exceptions, and the Decimal check blocked the report. The proposal step now uses `Decimal`, so these payments match. Current counts are in [evaluation_results.md](evaluation_results.md).

## B. Structural validation

`engine.verification_suite` builds a table of checks, each with a severity (`critical`, `evidence`, `info`) and a status (`PASS`, `FAIL`, `FLAG`, `N/A`). Settlement and balance checks show `N/A` when those files are not supplied, so a run has 15 to 17 rows.

| Group | Check | Severity |
|---|---|---|
| Row conservation | Every payment accounted for exactly once | critical |
| | Every bank row in exactly one bucket | critical |
| | Payment value = matched + exception value (Decimal) | critical |
| | Bank value across buckets = bank statement total | critical |
| Match verification | Every 1:1 match re-checked: amount, fee limit, date window | critical |
| | No bank row used by two payments | critical |
| | Every fuzzy match has independent id evidence | critical |
| | Reported exceptions re-confirmed (missing really absent, mismatch really outside limits) | critical |
| | Duplicate bank rows detected and kept out of matching | info |
| Settlement maths | Expected settlement (sum of amount minus fee) = bank credit | critical |
| | Settlement-style credits are explained by a settlement report | evidence |
| Accounting continuity | Opening + credits = closing; closing equals next opening | critical |
| | Balances cover every bank statement date | evidence |
| SLA ageing | Pending items older than the SLA (as of the latest date) | info |
| Evidence | Unresolved items (referred, failed settlements) at most the allowed number | evidence |
| Audit trail | A full second run gives an identical result hash | critical |
| | Inputs and rules fingerprinted | info |

## Certification (`engine.certify`)

```mermaid
flowchart LR
  T[Check table] --> Q1{Any critical<br/>check FAIL?}
  Q1 -->|yes| B[BLOCKED]
  Q1 -->|no| Q2{Any evidence<br/>check FAIL?}
  Q2 -->|yes| U[UNVERIFIED]
  Q2 -->|no| C[AUTO-CERTIFIED]
```

| Engine and dashboard | Validation pages | Meaning |
|---|---|---|
| AUTO-CERTIFIED (dashboard also shows "certified with open exceptions" when exceptions remain) | CERTIFIED | All mandatory checks passed |
| UNVERIFIED | HOLD | Evidence is incomplete |
| BLOCKED | FAILED | A critical check failed |

**CERTIFIED means the mandatory structural checks passed. It does not mean every transaction was matched or settled.** Open exceptions stay visible and explained. `info` checks (duplicates, SLA ageing, fingerprints) never change the decision; a FLAG on SLA ageing is informational.

## Test cases

| File | Covers |
|---|---|
| `tests/test_engine_scenarios.py` | Exact match; fee inside and outside the limit; bank credit above the payment; rule setting changes the limit; date gap inside and outside the window; missing bank record; missing payment (orphan bank row); duplicate bank row; one-edit id typo; amount and date alone never match; id beyond 2 edits; ambiguous candidates (referred); no proposals at all (regression); value conservation in Decimal; bank rows in exactly one bucket; deterministic hash; `certify` for each state; settlement correct, wrong total, unexplained credit; balance continuity break; the fee limit exactly on, just inside and just outside the boundary (`tests/test_fee_boundary.py`) |
| `tests/test_evaluation.py` | The scoring function on hand-computed fixtures: counts, precision, recall, F1, accuracy, wrong-row detection, incomplete answer key |
| `tests/test_app.py` | Every page runs with and without data; run stores real results; navigation model; status block comes only from state; failed runs and reviews are logged; tampering with the log is detected |
| `tests/test_about.py`, `tests/test_about_extra.py` | Architecture scanner, graphs, widget JavaScript, walkthrough numbers, two-sided graph, validation pipeline, exception explorer, browser smoke test (skipped without playwright) |

## Known limits of the validation

- The verifier is separate code from the proposer, but it shares the rule parameters and `engine.id_dist`. It is a re-check, not an independent model, and it cannot catch a mistake that both share.
- The determinism check re-runs the same code. It detects accidental nondeterminism, not logic errors.
- Ground truth is synthetic and generated from the same plan the answer key describes.
- Settlement and balance checks are exercised by unit tests on small fixtures, not by the evaluation sets.
- Both certification vocabularies exist in the interface (UNVERIFIED and BLOCKED on the dashboard, HOLD and FAILED on the validation pages). They map one to one.
