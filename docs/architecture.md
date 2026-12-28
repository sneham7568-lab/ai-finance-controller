# Architecture

How AI Finance Controller is put together, how data moves through it, and which file does what. Everything here describes the code as it is. Function names are real and are checked by `scripts/check_docs.py`.

## Design principle

The component that proposes a match must not be the component that approves it. `engine.propose` suggests; `engine.verify_proposals` re-checks each suggestion in `Decimal`; `engine.verification_suite` tests the assembled report; `engine.certify` reads only the resulting check table. The Streamlit layer never changes a decision.

## Data flow

```mermaid
flowchart TD
  U[CSV upload or demo files] --> RC[app.read_csv<br/>parse, lower-case headers,<br/>required columns]
  RC -->|columns missing| FAIL[run_failed event<br/>error shown]
  RC --> PR[engine.prepare]
  PR --> CORE[engine.core]
  subgraph CORE_S[engine.core]
    PROP[propose] --> VER[verify_proposals] --> ASM[assemble] --> BKT[bucket_bank]
  end
  CORE --> SUG[engine.suggest_entries]
  CORE --> VS[engine.verification_suite]
  VS --> CERT[engine.certify]
  CERT --> MAN[manifest: SHA-256 of inputs,<br/>rules, proposals, results]
  MAN --> SS[(st.session_state out)]
  SS --> PAGES[Dashboard, Results, Exceptions,<br/>Validation, Certification, Reports]
  SS --> ABOUT[about/: explorer pages]
  PAGES --> AUD[(audit_log.jsonl)]
```

`engine.run_all` runs `core` twice. The second run exists only to check determinism: its result hash must equal the first (check "Re-running everything from the same inputs gives identical output hash"). This is why processing time is roughly twice the matching time.

## Module responsibilities

| Module | Role | Key functions |
|---|---|---|
| `engine.py` | All reconciliation logic. No UI imports. | `prepare`, `propose`, `verify_proposals`, `assemble`, `bucket_bank`, `suggest_entries`, `verification_suite`, `certify`, `run_all`, `key_metrics`, `id_dist`, `D` |
| `app.py` | Orchestration and pages | `execute_run`, `page_dashboard`, `page_upload`, `page_exceptions`, `submit_review`, `page_audit` |
| `ui.py` | Navigation model `NAV`, CSS, HTML components | `render_sidebar`, `header`, `kpis`, `banner`, `cert_view` |
| `audit.py` | Event log and decision trail | `Log.add`, `Log.verify`, `Log.reviews`, `decision_trail` |
| `about/scanner.py` | Reads this repository with `ast` and records files, functions, calls, CSV reads and writes | `scan_repo` |
| `about/graphs.py` | Turns the scan and the run into graph definitions | `code_graph`, `workflow_graph`, `validation_graph` |
| `about/widget.py` | One self-contained SVG and JavaScript viewer, no network | `build_html` |
| `about/walkthrough.py`, `twosided.py`, `follow.py` | Trace one payment through the stored results | `trace_payment`, `build`, `hero_html` |
| `about/validation_view.py` | Maps engine checks onto the 10-step validation pipeline and the CERTIFIED, HOLD, FAILED labels | `pipeline_rows` |
| `evaluation/run_evaluation.py` | Accuracy and timing against answer keys | `score`, `evaluate` |

## Component interaction

1. `app.execute_run` builds the input tables, calls `engine.run_all`, and stores the returned dict as `st.session_state["out"]`. It logs `run_started` before and `run_completed` or `run_failed` after.
2. Every page reads that dict. Filters are applied to copies of `out["res"]`; the stored result is never edited.
3. `app.submit_review` appends an `exception_review` event. The Exceptions table shows the latest decision for the current run by reading the log, not by changing results.
4. `about/` pages receive the same dict. The code graph is built from `scanner.scan_repo`, so it reflects the files in the repository at the time the page renders.

## Streamlit specifics

- Navigation is a column of keyed buttons (`navmenu`) styled with CSS selectors on Streamlit's `st-key-` classes, which needs Streamlit 1.40 or newer.
- The selected page lives in `st.session_state["page"]` and the `page` query parameter. A browser refresh keeps the page but drops the stored run (Streamlit session state is per browser session).
- Widget values that must survive page changes are re-assigned at the top of `app.py` (the `PERSIST` list).

## Audit log

Each event stores `seq`, `ts`, `session`, `actor`, `action`, `target`, `detail`, `prev_hash` and `hash`, where `hash = SHA-256(prev_hash + the event's fields)`. `Log.verify` recomputes the chain. Actions: `session_started`, `run_started`, `run_completed`, `run_failed`, `run_blocked`, `rules_changed`, `reviewer_changed`, `exception_review`, `export`.

## Where to extend

- A new check: add a row in `engine.verification_suite` with severity `critical`, `evidence` or `info`; `certify` and the validation pages pick it up. Add a case to `tests/test_engine_scenarios.py`.
- A new page: add an entry to `ui.NAV` and a `page_*` function plus its entry in `PAGE_FUNCS` in `app.py`.
- Exception explanations: `engine.explain` is where text is produced; replace it without touching the verifier or gate.
