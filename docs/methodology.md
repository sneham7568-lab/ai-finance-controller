# Reconciliation methodology

The rules below are read from `engine.py`. Defaults come from `engine.DEFAULTS`: `fee_pct` 3.0, `day_window` 2, `sla_days` 3, `settle_prefix` "SETL", `max_unresolved` 0. The first three are changeable in the Settings page.

## 1. Normalisation (`engine.prepare`)

| Field | Treatment |
|---|---|
| `payment_id` (payments, bank, settlement) | converted to text, trimmed, upper-cased |
| `amount`, `fee` | converted to float, rounded to 2 decimals |
| `date` | parsed and truncated to the day |
| bank row identity | each bank row gets `row_id` (its position) |
| duplicates | `bank.duplicated("payment_id", keep="first")`: the first row with a reference stays, later rows are flagged `dup` and excluded from matching |

## 2. Proposals (`engine.propose`)

A proposal names a payment (or several, for a settlement), a bank row, a confidence and evidence strings.

| Order | Kind | When | Confidence |
|---|---|---|---|
| 1 | `settlement` | A settlement report group whose `settlement_id` equals a bank row's reference. All its payments are claimed. | 0.99 |
| 2 | `id_exact` | Same id in an unused bank row, amount gap exactly 0 and date gap 0 | 0.99 |
| 2 | `id_tolerant` | Same id in an unused bank row, `0 <= payment - bank <= fee_pct% of payment` and date gap `<= day_window` | 0.97 |
| 3 | `fuzzy_id` | No usable same-id row. A free bank row whose id is within 2 edits of the payment's id and that fits fee and date, when it is the strictly best choice for the payment and the bank row | 0.93 (0 edits after prefix removal), 0.90 (1 edit), 0.80 (2 edits) |
| 4 | `fuzzy_amount` | No id evidence at all and exactly one free row fits amount, fee and date | 0.50 |

Notes:

- **Edit distance** is optimal string alignment (insert, delete, substitute, adjacent swap). A leading `PAY_` is removed from both ids first (`engine.canon`), so a dropped prefix costs nothing.
- **Free** bank rows exclude duplicates, rows already used, rows whose reference is a known payment id, and references that start with the settlement prefix.
- **Competition.** Pairs are accepted only when strictly best for both sides, repeated until nothing changes, so one accepted pair can free another. Payments left with equal candidates become `referred`. Payments whose only evidence row went to a stronger match become `missing`.
- **Direction.** A bank credit above the payment is never treated as a fee. A same-id row that fails the fee or date test is classified `amount_mismatch` and still consumes that bank row.

## 3. Verification (`engine.verify_proposals`)

Proposals are examined in the order settlement, id_exact and id_tolerant, fuzzy_id, fuzzy_amount. Each is re-checked in `Decimal` with `engine.D` (2 places, half-up):

| Rejected when | Reason recorded |
|---|---|
| bank row or payment already used by an accepted match | "bank row or payment already used..." |
| kind is `fuzzy_amount` | "amount and date alone are not evidence" |
| settlement: a line has no payment, a line amount differs from its payment, a fee is outside `0..fee_pct%`, or the net differs from the bank credit | the specific mismatch |
| one-to-one: fee gap outside `0..fee_pct%`, date gap above the window, ids differ for an `id_*` kind, or ids more than 2 edits apart for `fuzzy_id` | the specific rule |

Accepted proposals become `matched`. A rejected one leaves the payment as an exception carrying the verifier's reason.

Amount-and-date similarity is used only to identify a possible candidate for inspection. It is not sufficient evidence to establish transaction identity, so every `fuzzy_amount` proposal is deliberately rejected by the independent verifier and the payment remains an exception.

## 4. Result assembly (`engine.assemble`) and exception classes

| Outcome | Status | Meaning |
|---|---|---|
| `exact`, `tolerant`, `fuzzy_id`, `settlement` | matched | Accepted by the verifier |
| `amount_mismatch` | exception | Same id exists but fee or date test failed (includes a bank credit above the payment) |
| `missing` | exception | No bank row with this id and no row with id evidence, or the only candidate was rejected |
| `referred` | exception | Several equally strong candidates; a person must choose |
| `settlement_mismatch` | exception | A settlement proposal failed the verifier's settlement mathematics |

## 5. Bank-side buckets (`engine.bucket_bank`)

Every bank row ends in exactly one bucket: `matched`, `settlement`, `mismatch` (the bank row behind an `amount_mismatch`), `duplicate`, `unexplained_settlement` (a reference starting with the settlement prefix that no report explains) or `orphan` (nothing in the payments explains it).

## 6. Suggested entries (`engine.suggest_entries`)

Text proposals for a reviewer: a suspense entry for short settlements, "hold the receivable open" for missing payments, "No entry until a person resolves the match" for referred items, an unidentified-receipts entry for orphan bank rows, and a reversal for duplicate credits. Nothing is posted.

## 7. Rules that affect results

| Rule | Where | Effect |
|---|---|---|
| Max fee gap % | Settings, `fee_pct` | Width of the accepted fee gap, applied in the proposer and the verifier |
| Max date gap days | Settings, `day_window` | Allowed date difference in calendar days |
| Settlement SLA business days | Settings, `sla_days` | Only the informational ageing check |
| Unresolved items allowed | Settings, `max_unres` | Threshold of the evidence check that can move a report to UNVERIFIED |

## What is not here

One payment to one bank row is the rule. There is no many-to-one matching other than settlement groups, no partial payment, refund or chargeback logic, no currency handling, and no time-zone handling. See [limitations.md](limitations.md).
