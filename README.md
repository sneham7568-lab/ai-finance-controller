# AI Finance Controller

![CI](https://github.com/sneham7568-lab/ai-finance-controller/actions/workflows/tests.yml/badge.svg) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![Streamlit](https://img.shields.io/badge/built%20with-Streamlit-FF4B4B) ![License](https://img.shields.io/badge/license-see%20LICENSE-lightgrey)

**Intelligent payment reconciliation and validation. A deterministic, rule-based engine proposes payment-to-bank matches, an independent verifier checks every proposal, and a validation and certification layer evaluates the integrity of the final report.**

Razorpay AI Buildathon, Track 04 submission. Built in Python with pandas and Streamlit. It includes a reconciliation engine, a Streamlit application, an architecture explorer built from the repository's own source, and a tamper-evident, hash-chained audit log.

**Scope of AI.** Matching, verification and certification are deterministic, rule-based and fully explainable. No LLM or machine-learning model performs the matching. "AI-assisted" refers to the guided review workflow and decision support around it, and a human decides every exception.

### Table of contents

- [Overview](#overview)
- [Key features](#key-features)
- [Demo video](#demo-video)
- [Application screenshots](#application-screenshots)
- [System architecture](#system-architecture)
- [Transaction workflow](#transaction-workflow)
- [Internal architecture](#internal-architecture)
- [Reconciliation methodology](#reconciliation-methodology)
- [Independent verification](#independent-verification)
- [Validation and certification](#validation-and-certification)
- [Exceptions and certification](#exceptions-and-certification)
- [Evaluation results](#evaluation-results)
- [Installation](#installation)
- [Running the application](#running-the-application)
- [Running tests and evaluation](#running-tests-and-evaluation)
- [Sample dataset](#sample-dataset)
- [Limitations](#limitations)
- [Future improvements](#future-improvements)
- [Project structure](#project-structure)

# Overview

A payments team receives two records of the same money. The payment gateway says a payment of Rs 1,000 happened on one day. The bank statement shows a credit that may be a little smaller (fees), a day or two late, filed under a mistyped reference, repeated, or missing altogether. Someone has to line them up and explain every difference. Done by hand it is slow. Done by a matcher that guesses, it is fast but dangerous: wrong matches quietly book money against the wrong payment while the dashboard still looks healthy.

> [!IMPORTANT]
> **AI Finance Controller** is built around one rule: the component that proposes a match is never the component that approves it. Every proposed match is re-checked in exact decimal arithmetic by a verifier, the whole report is tested by a table of structural checks, and a certification gate decides from that table alone.

What this project explores:

1. **Matching with evidence.** Each proposal carries a confidence and the reasons behind it. Amount and date alone are never accepted as evidence.
2. **Verify before trusting.** Verification and certification are separate from matching, and the report says exactly which check failed.
3. **Explainable exceptions.** Whatever cannot be verified becomes an exception with a reason, a suggested journal entry and a human review step.
4. **An audit trail.** Runs, failures, rule changes, reviews and exports are written to a hash-chained log.

# Key features

Every feature below exists in the code today.

| Capability | What it does | Where |
|---|---|---|
| Ingestion | Upload `payments.csv` and `bank.csv`; optional settlement report, bank balances and answer key. Demo data option. | `app.py` (`page_upload`, `read_csv`) |
| Input validation | Required columns are checked; a wrong file stops the run with a message and is logged. | `app.py` (`read_csv`, `execute_run`) |
| Normalisation | Trim and upper-case ids, round amounts to 2 decimals, parse dates, flag repeated bank references. | `engine.prepare` |
| Matching | Exact id, id within fee and date limits, close id (typos up to 2 edits), settlement groups. | `engine.propose` |
| Exception identification | `missing`, `amount_mismatch`, `referred`, `settlement_mismatch`, plus bank-side buckets (duplicate, orphan, unexplained settlement). | `engine.assemble`, `engine.bucket_bank` |
| Investigation workflow | Exceptions page with reasons and suggested entries; approve, reject or escalate with a note; Transaction Explorer for one payment end to end. | `app.py`, `about/follow.py` |
| Validation checks | 15 to 17 checks (settlement and balance checks show N/A when those files are not supplied): row conservation, match re-checks, settlement maths, balance continuity, SLA ageing, deterministic re-run. | `engine.verification_suite` |
| Certification | `AUTO-CERTIFIED`, `UNVERIFIED` or `BLOCKED`, decided from the check table only. | `engine.certify` |
| Reports | Results CSV, exceptions CSV with suggested entries, decision trail, audit certificate JSON, audit log CSV and JSON. | `app.py`, `audit.py` |
| Architecture explorer | Interactive workflow and code graphs generated by scanning this repository with `ast`. | `about/` |

Suggested journal entries are proposals only. Nothing is posted anywhere.

# Demo video

[![Watch the 5-minute pitch](docs/images/video_thumbnail.png)](https://github.com/sneham7568-lab/ai-finance-controller/REPLACE-WITH-VIDEO-URL)

# Application screenshots


| Dashboard | Data upload |
|---|---|
| ![Dashboard](docs/images/screenshots/dashboard.png) | ![Data upload](docs/images/screenshots/data_upload.png) |

| Reconciliation | Match results |
|---|---|
| ![Reconciliation](docs/images/screenshots/reconciliation.png) | ![Match results](docs/images/screenshots/match_results.png) |

| Exception investigation | Validation centre |
|---|---|
| ![Exceptions](docs/images/screenshots/exceptions.png) | ![Validation centre](docs/images/screenshots/validation_centre.png) |

| Final report (certification) |
|---|
| ![Certification](docs/images/screenshots/certification.png) |

Renders of the architecture explorer's own graphs (headless Chromium, not full application windows):

| Interactive workflow | Transaction explorer |
|---|---|
| ![Workflow](docs/images/screenshots/components/interactive_workflow.png) | ![Transaction explorer](docs/images/screenshots/components/transaction_explorer.png) |

# System architecture

![System architecture](docs/images/system-architecture.gif)

The order differs slightly from a textbook pipeline: required-column validation happens in the app before the engine normalises values. More detail in [`docs/architecture.md`](docs/architecture.md).

# Transaction workflow

![Transaction flow](docs/images/transaction-flow.gif)

The Transaction Explorer follows one payment from the Razorpay record to the bank statement to the final report. It shows the two records side by side, compares reference, amount and date, explains the result in plain language, and lists the five processing steps and the validation checks that cover that payment.

![Transaction explorer](docs/images/screenshots/transaction_explorer.png)

The same page ends with the checks for the selected payment, the certification decision, and a ledger that lines Razorpay payments up against bank entries. Duplicates, missing bank entries and unmatched bank rows appear as their own rows.

![Validation checks and ledger](docs/images/screenshots/transaction_ledger.png)

An interactive two-sided graph shows the same rows as connected nodes (green: matched, red: mismatch or missing, amber: duplicate or unmatched bank entry).

![Two-sided reconciliation graph](docs/images/screenshots/transaction_graph.png)

# Internal architecture

![Internal architecture](docs/images/code-architecture.gif)

| File | Responsibility | Inputs | Outputs |
|---|---|---|---|
| `engine.py` | The reconciliation engine: `prepare`, `propose`, `verify_proposals`, `assemble`, `bucket_bank`, `suggest_entries`, `verification_suite`, `certify`, `run_all`, `key_metrics`. | Payment, bank, optional settlement and balance tables; rules | One dict: results, bank buckets, proposals, checks, status, manifest, suggested entries, timings |
| `app.py` | Streamlit pages, run orchestration (`execute_run`), filters, review workflow, downloads | Uploaded or demo CSVs, rule settings | Pages, `st.session_state["out"]`, audit events |
| `ui.py` | Sidebar navigation (12 pages, 5 groups), CSS, header, cards, status block | Session state | HTML components |
| `audit.py` | Hash-chained event log (`Log.add`, `Log.verify`) and the per-payment decision trail | Events, engine output | `audit_log.jsonl`, trail table |
| `about/` | Architecture and transaction explorer: `scanner.py` (reads this repo with `ast`), `graphs.py`, `widget.py` (SVG + JavaScript, no CDN), `walkthrough.py`, `twosided.py`, `follow.py`, `validation_view.py`, `replay.py`, `evidence.py`, `exceptions_view.py`, `metrics.py`, `page.py` | Engine output of the current run | Interactive graphs and views |
| `evaluation/run_evaluation.py` | Scores the engine against the answer keys and times it | `data/*.csv` | `docs/evaluation_results.md`, `evaluation/results/latest.json`, `docs/sample_reports/` |
| `scripts/` | Seeded data generators and the diagram builder | none | `data/*.csv`, `docs/images/*.png` |
| `tests/` | Unit, scenario and page tests | data, engine | pass or fail |

Dependencies: `pandas`, `numpy`, `altair` and `streamlit` at runtime. `matplotlib` only for diagrams. The engine itself needs only `pandas` and `numpy`.

# Reconciliation methodology

A short version; the full rules are in [`docs/methodology.md`](docs/methodology.md).

1. **Normalise.** Ids are trimmed and upper-cased, amounts rounded to 2 decimals, dates truncated to the day. A repeated bank `payment_id` is marked duplicate (the first stays) and kept out of matching.
2. **Propose**, in this order, for each payment:
   - settlement groups whose id is a bank credit;
   - the same id in an unused bank row, accepted when the bank credit is between 0 and the fee limit below the payment (default 3%) and the date gap is within the window (default 2 days): `id_exact` or `id_tolerant`;
   - otherwise a free bank row whose id is within 2 edits (the `PAY_` prefix is not counted) and that fits fee and date: `fuzzy_id`, only when it is the strictly best choice for both sides;
   - otherwise a single row that fits amount and date only: `fuzzy_amount`, which the verifier always rejects.
3. **Verify.** Each proposal is re-checked in `Decimal`: fee gap, date gap, id identity or closeness, one-to-one use, and for settlements the sum of amount minus fee against the bank credit.
4. **Classify** what is left: `missing`, `amount_mismatch`, `referred` (equal candidates) or `settlement_mismatch`.

![Matching decision flowchart](docs/images/matching_decision_flow.png)

# Independent verification

The matching step only proposes candidates, and the proposals are not trusted. `engine.verify_proposals` re-examines every proposal in `Decimal` (two places, half-up), in a fixed order: settlement, exact id, tolerant id, fuzzy id, fuzzy amount. It re-checks:

- the fee gap against the configured fee limit;
- the date gap against the configured window;
- identifier agreement (identical for `id_exact` and `id_tolerant`, within two edits for `fuzzy_id`);
- settlement line amounts, fees and the expected net against the bank credit;
- that neither the bank row nor the payment is already used by an accepted match (one bank row, one payment).

Only accepted proposals become matches. Rejected proposals stay exceptions. The final report then passes structural validation and certification (`engine.certify`).

The proposal engine is deterministic and rule-based. It does not use a language model.

**Why `fuzzy_amount` proposals are generated and then rejected.** When a payment has no identifier evidence and exactly one free bank row fits the amount, fee limit and date window, the engine creates a `fuzzy_amount` proposal (confidence 0.50) so that a possible candidate is visible. Amount and date similarity is not sufficient evidence of transaction identity, so the verifier rejects every such proposal ("amount and date alone are not evidence") and the payment remains an exception.

# Validation and certification

Two separate questions, answered by two separate mechanisms.

| | A. Matching accuracy evaluation | B. Structural validation |
|---|---|---|
| Question | Did the engine choose the right pairs? | Is the report internally consistent? |
| Needs | A known ground truth (the synthetic answer keys) | Only the run itself |
| Where | `evaluation/run_evaluation.py` | `engine.verification_suite` and `engine.certify`, every run |
| Output | Precision, recall, F1, accuracy | 15 to 17 checks, each PASS, FAIL, FLAG or N/A |

**Certification states.** The engine reports three states; the dashboard uses them directly, and the validation pages show the same three as CERTIFIED, HOLD and FAILED.

| Engine / dashboard | Validation pages | Meaning |
|---|---|---|
| `AUTO-CERTIFIED` | CERTIFIED | Every mandatory check passed. |
| `UNVERIFIED` | HOLD | No critical failure, but an evidence check failed, for example unresolved items above the allowed number. |
| `BLOCKED` | FAILED | A critical check failed. |

> [!WARNING]
> **CERTIFIED means the mandatory structural checks passed. It does not mean every transaction was matched or settled.** A certified report can still contain open exceptions; they stay listed and explained.

![Validation and certification](docs/images/validation_certification.png)

See [`docs/validation.md`](docs/validation.md) for every check, the test cases and the limits of the validation.

# Exceptions and certification

An exception does not automatically mean validation failure. A payment can remain unmatched because supporting evidence is missing or ambiguous, and the system keeps it visible for review. Certification evaluates separately whether the mandatory structural and evidence checks pass. A report can therefore be certified while open exceptions remain. Certification confirms that the required validation checks passed. It does not mean every payment was matched or settled.

# Evaluation results

Produced by `python evaluation/run_evaluation.py`; nothing here is typed by hand. Definitions: a payment is expected to match unless its planted category is `missing`, `big_diff`, `over_fee`, `date_far` or `typo3`. Correct match (TP): matched and expected to match. Incorrect match (FP): matched but expected to be an exception, or linked to the wrong bank row. Missed match (FN): reported as an exception but expected to match. Accuracy = (TP + TN) / total payments. Full tables, per-category breakdown and environment: [`docs/evaluation_results.md`](docs/evaluation_results.md).

<!-- RESULTS:START -->
| Measure | 2k synthetic | 5k synthetic | stress test |
|---|---|---|---|
| Payment records | 2,000 | 5,000 | 1,460 |
| Bank records | 2,040 | 5,263 | 1,420 |
| Correct matches (TP) | 1,890 | 4,698 | 1,140 |
| Incorrect matches (FP) | 0 | 0 | 0 |
| Missed matches (FN) | 0 | 0 | 0 |
| Correct exceptions (TN) | 110 | 302 | 320 |
| Precision | 100.00% | 100.00% | 100.00% |
| Recall | 100.00% | 100.00% | 100.00% |
| F1 | 100.00% | 100.00% | 100.00% |
| Accuracy | 100.00% | 100.00% | 100.00% |
| Open exceptions | 110 | 302 | 320 |
| Median processing time | 0.75 s | 2.33 s | 2.05 s |
| Certification | AUTO-CERTIFIED | AUTO-CERTIFIED | AUTO-CERTIFIED |
<!-- RESULTS:END -->

> **Reading these results.** They measure agreement with controlled synthetic ground truth. The datasets and their answer keys share the same generation patterns, so the results demonstrate correctness on the tested scenarios, not generalisation to unseen real-world financial data.

These results establish deterministic correctness against the defined test scenarios; they should not be interpreted as demonstrated accuracy on unseen production financial data.

- All data is synthetic and generated from the same plan as the answer keys. A perfect score on the 2k and 5k synthetic sets shows the engine does what it was designed to do on those patterns, not that real data will be as easy.
- The `hard` set is the stress test. It includes fees exactly on the 3% limit. An earlier version compared the fee in floating point inside `engine.propose`, which disagreed with the exact `Decimal` check at the boundary and blocked the report. The proposal step now uses `Decimal` as well, the `hard` set is certified, and the boundary is covered by `tests/test_fee_boundary.py` and `tests/test_engine_scenarios.py`.
- Processing time is the median of repeated runs on one machine and includes a full second run used for the determinism check. Throughput on other machines will differ.
- Not evaluated: real Razorpay or bank data, datasets above 5,000 payments, settlement files and balance files at scale (these are covered by unit tests only).

# Installation

Requires Python 3.10 or newer (developed and tested on 3.12) and Git.

**Windows (PowerShell)**

```powershell
git clone https://github.com/sneham7568-lab/ai-finance-controller.git
cd ai-finance-controller
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

**macOS / Linux**

```bash
git clone https://github.com/sneham7568-lab/ai-finance-controller.git
cd ai-finance-controller
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

The sample CSVs are committed in `data/`. To rebuild them: `python scripts/gen_2000.py`, `python scripts/gen_5k.py`, `python scripts/gen_hard.py`.

# Running the application

```bash
streamlit run app.py
```

Open http://localhost:8501. Then:

1. **Data Upload**: choose your files (`data/payments_2000.csv`, `data/bank_2000.csv`, `data/answer_key_2000.csv`) or the Demo data option, and click **Run reconciliation**.
2. **Dashboard**, **Match Results**, **Exceptions**: inspect the outcome. In Exceptions, open **Review an exception** and record a decision.
3. **Validation Centre** and **Certification**: see the checks and the audit certificate.
4. **Audit Log**: see the events and the integrity banner.

# Running tests and evaluation

```bash
python -m unittest discover -s tests -v    # unit, scenario and page tests
python evaluation/run_evaluation.py        # measure accuracy and timing, refresh docs/evaluation_results.md
python scripts/make_diagrams.py            # rebuild docs/images/*.png (needs matplotlib)
python scripts/check_docs.py               # verify links, images, mermaid blocks and code references in the docs
```

`make test`, `make eval`, `make diagrams`, `make docs-check` and `make run` do the same where `make` is available. The page tests run the Streamlit pages against a small stand-in for Streamlit; a browser test is skipped unless `playwright` and Chromium are installed.

# Sample dataset

| File | Required columns | Notes |
|---|---|---|
| `payments.csv` | `payment_id`, `amount`, `date` | One row per Razorpay payment |
| `bank.csv` | `payment_id`, `amount`, `date` | One row per bank credit; the reference may be mistyped or repeated |
| settlement report (optional) | `settlement_id`, `payment_id`, `amount`, `fee` | Groups payments paid out in one bank credit; bank reference starts with `SETL` |
| bank balances (optional) | `date`, `opening_balance`, `closing_balance` | Enables the continuity check |
| answer key (optional) | `payment_id`, `category` | Enables accuracy cards; `scripts/gen_hard.py` also writes `bank_id` |

Column names are case-insensitive. Dates are `YYYY-MM-DD`. A few safe, synthetic rows:

```csv
payment_id,amount,date
P0001,3873.0,2026-12-21
P0002,606.0,2026-12-14
```

Committed data sets: `data/*_2000.csv` (2,000 payments), `data/*_5k.csv` (5,000 payments), `data/*_hard.csv` (1,460 payments, stress). All are generated by the scripts in `scripts/` and contain no real financial or personal data. The app's Demo data option reads scenario files named `<kind>_ok.csv`, `<kind>_hold.csv` and `<kind>_bad.csv` from `data/` (kinds: payments, bank, settlement, balances, answer_key).

# Limitations

Short list; the full one is [`docs/limitations.md`](docs/limitations.md).

- **No Razorpay API and no live bank connection.** Input is CSV files only.
- **The proposal engine is deterministic and rule-based, not a language model.** The text explaining an exception is a template.
- Synthetic data only; no real-world accuracy claim.
- Matching is one payment to one bank row, plus settlement groups. Partial payments, refunds and chargebacks are not modelled.
- A payment whose only problem is a date gap outside the window is labelled `amount_mismatch` with an amount-style reason.
- No login. The reviewer name is self-declared. The audit log is a local, tamper-evident file.
- The audit log is stored locally and hash-chained: each event includes the previous event's hash, so changes to the recorded chain are detected by `Log.verify`. It is tamper-evident, not immutable external audit storage.

# Future improvements

- Give date-only gaps their own outcome label and reason.
- Add Razorpay settlement and payment API ingestion.
- Support partial payments, refunds and many-to-one matches.
- Optional language model for exception explanations behind the same verifier and gate.
- A shared audit store and user accounts.

# Project structure

```
.
|-- app.py                     Streamlit application (pages, run, review, downloads)
|-- ui.py                      Sidebar navigation, CSS, header, cards
|-- engine.py                  Reconciliation engine (propose, verify, validate, certify)
|-- audit.py                   Hash-chained audit log, decision trail
|-- about/                     Architecture and transaction explorer
|-- data/                      Synthetic CSVs: 2000, 5k, hard (and demo scenarios)
|-- scripts/                   Data generators, diagram builder, docs checker
|-- evaluation/                run_evaluation.py and results/latest.json
|-- tests/                     Scenario, evaluation, page and architecture tests
|-- docs/
|   |-- architecture.md  methodology.md  validation.md  limitations.md
|   |-- evaluation_results.md  (generated)
|   |-- images/                Diagrams and screenshots
|   `-- sample_reports/        Real outputs of an evaluation run
|-- .github/workflows/tests.yml
|-- .streamlit/config.toml
|-- Makefile  requirements.txt  requirements-dev.txt  LICENSE  README.md
```

## License

MIT. See [LICENSE](LICENSE).
