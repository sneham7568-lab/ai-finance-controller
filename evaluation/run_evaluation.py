"""Measure the reconciliation engine against the synthetic ground truth and write the results to docs/.

    python evaluation/run_evaluation.py                 # both datasets, 5 timed repeats
    python evaluation/run_evaluation.py --dataset 2000  # one dataset
    python evaluation/run_evaluation.py --repeats 10 --no-reports

Everything in docs/evaluation_results.md, evaluation/results/latest.json and docs/sample_reports/ is produced by this script.
No number is typed by hand. Metric definitions are written into the output file next to the numbers.
"""
import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import audit  # noqa: E402
import engine  # noqa: E402

DATA = ROOT / "data"
PARAMS = dict(fee_pct=3.0, day_window=2, sla_days=3, max_unresolved=0)
EXCEPTION_CATEGORIES = {"missing", "big_diff", "over_fee", "date_far", "typo3"}  # planted as "should NOT be auto-matched"
DATASETS = {
    "2000": dict(label="2k synthetic", payments="payments_2000.csv", bank="bank_2000.csv", key="answer_key_2000.csv", pair_level="q-prefix",
                 note="scripts/gen_2000.py, seed 2000. Planted: 100 fee differences, 80 date shifts, 50 missing, 40 duplicates, "
                      "60 id typos, 60 large differences, plus 50 orphan bank rows."),
    "real": dict(label="5k synthetic", payments="payments_real.csv", bank="bank_real.csv", key="answer_key_real.csv", pair_level=None,
                 note="scripts/gen_real.py, seed 7. Longer gateway-style ids, mixed price points, planted id typos, date shifts, "
                      "missing entries and large differences."),
    "hard": dict(label="stress test", payments="payments_hard.csv", bank="bank_hard.csv", key="answer_key_hard.csv", pair_level="key-column",
                 note="scripts/gen_hard.py, seed 42. Stress set: 20 price points over 5 dates (many payments share amount and date), "
                      "1 to 3 id typos, fees exactly on the 3% limit, date gaps on and just past the 2-day window, 60 decoy bank rows."),
}


def read(path):
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    return df


def score(out, key, pair_level):
    """Confusion counts for 'should this payment be auto-matched?'.

    expected matched   = every category except missing, big_diff, over_fee, date_far and typo3
    TP  correct match      predicted matched, expected matched (and, if pair_level, linked to the right bank row)
    FP  incorrect match    predicted matched but expected exception, or linked to the wrong bank row
    FN  missed match       predicted exception but expected matched
    TN  correct exception  predicted exception, expected exception
    """
    res, bank = out["res"], out["bank"].set_index("row_id")
    k = key.copy()
    k["payment_id"] = k["payment_id"].astype(str).str.strip().str.upper()
    j = res.merge(k[["payment_id", "category"]], on="payment_id", how="left")
    if j["category"].isna().any():
        raise ValueError("answer key does not cover every payment")
    exp_match = ~j["category"].isin(EXCEPTION_CATEGORIES)
    pred_match = j["status"] == "matched"
    right_pair = pd.Series(True, index=j.index)
    if pair_level:
        if pair_level == "key-column":
            want = dict(zip(k["payment_id"], k["bank_id"].fillna("").astype(str).str.upper()))
        def ok(r):
            if r["status"] != "matched":
                return True
            bid = bank.at[int(r["bank_row"]), "payment_id"]
            if pair_level == "key-column":
                return bid == want[r["payment_id"]]
            return bid == r["payment_id"] or bid == "Q" + r["payment_id"][1:]
        right_pair = j.apply(ok, axis=1)
    tp = int((pred_match & exp_match & right_pair).sum())
    fp = int((pred_match & (~exp_match | ~right_pair)).sum())
    fn = int((~pred_match & exp_match).sum())
    tn = int((~pred_match & ~exp_match).sum())
    n = len(j)
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else float("nan")
    return dict(total=n, tp=tp, fp=fp, fn=fn, tn=tn, precision=prec, recall=rec, f1=f1, accuracy=(tp + tn) / n,
                pair_level=pair_level, by_category={c: dict(n=len(g), matched=int((g["status"] == "matched").sum())) for c, g in j.groupby("category")},
                wrong_pairs=int((pred_match & ~right_pair).sum()))


def timed_runs(pay, bank, raw, repeats):
    engine.run_all(pay, bank, None, None, PARAMS, raw)  # warm-up, not counted
    walls, tm, tv = [], [], []
    for _ in range(repeats):
        t0 = time.perf_counter()
        o = engine.run_all(pay, bank, None, None, PARAMS, raw)
        walls.append(time.perf_counter() - t0)
        tm.append(o["t_match"]); tv.append(o["t_verify"])
    return o, dict(repeats=repeats, wall_median=statistics.median(walls), wall_min=min(walls), wall_max=max(walls),
                   match_median=statistics.median(tm), verify_median=statistics.median(tv))


def evaluate(name, cfg, repeats):
    pay_f, bank_f, key_f = DATA / cfg["payments"], DATA / cfg["bank"], DATA / cfg["key"]
    pay, bank, key = read(pay_f), read(bank_f), read(key_f)
    raw = {"payments": pay_f.read_bytes(), "bank": bank_f.read_bytes()}
    out, timing = timed_runs(pay, bank, raw, repeats)
    sc = score(out, key, cfg["pair_level"])
    km = engine.key_metrics(out["res"], key)
    res, checks = out["res"], out["checks"]
    return out, dict(
        dataset=name, label=cfg["label"], files=[cfg["payments"], cfg["bank"], cfg["key"]], note=cfg["note"], payments=len(pay), bank_rows=len(bank),
        duplicate_bank_rows=int(out["bank"]["dup"].sum()), orphan_bank_rows=int((out["bb"]["bucket"] == "orphan").sum()),
        matched=int((res["status"] == "matched").sum()), exceptions=int((res["status"] == "exception").sum()),
        outcomes={k: int(v) for k, v in res["outcome"].value_counts().items()},
        bank_buckets={k: int(v) for k, v in out["bb"]["bucket"].value_counts().items()},
        score=sc, exception_class=dict(precision=km["precision"], recall=km["recall"]),
        certification=out["status"], checks={s: int((checks["status"] == s).sum()) for s in ["PASS", "FAIL", "FLAG", "N/A"]},
        result_sha256=out["manifest"]["result_sha256"], timing=timing, throughput=len(pay) / timing["wall_median"])


def pct(x):
    return "n/a" if x != x else f"{100 * x:.2f}%"


def markdown(results, env):
    L = ["# Evaluation results", "",
         "Generated by `python evaluation/run_evaluation.py`. Do not edit by hand; re-run the script to refresh.", "",
         "## Metric definitions", "",
         "Ground truth comes from the generators' answer keys. A payment is **expected to match** unless its planted category is `missing` "
         "or `big_diff` (a payment with no bank credit, or a credit far outside the fee limit).", "",
         "| Term | Meaning |", "|---|---|",
         "| Correct match (TP) | Engine matched it and it was expected to match. Where the answer key identifies the bank row (2k synthetic and stress-test sets) the matched row must also be the right one. |",
         "| Incorrect match (FP) | Engine matched it, but it was expected to be an exception, or it was linked to the wrong bank row. |",
         "| Missed match (FN) | Engine reported an exception for a payment that was expected to match. |",
         "| Correct exception (TN) | Engine reported an exception and one was expected. |",
         "| Precision | TP / (TP + FP) |", "| Recall | TP / (TP + FN) |", "| F1 | 2 x precision x recall / (precision + recall) |",
         "| Accuracy | (TP + TN) / total payments |", "",
         "The dashboard's \"Exception precision / recall\" cards use the exception class instead (they are shown below as exception-class "
         "precision and recall). Both are exact on a 0-error run, but they are different quantities.", ""]
    for r in results:
        s, t = r["score"], r["timing"]
        L += [f"## {r['label']} (dataset `{r['dataset']}`)", "", r["note"], "", f"Files: {', '.join('`' + f + '`' for f in r['files'])}", "",
              "| Measure | Value |", "|---|---|",
              f"| Payment records | {r['payments']:,} |", f"| Bank records | {r['bank_rows']:,} |",
              f"| Duplicate bank rows (kept out of matching) | {r['duplicate_bank_rows']:,} |",
              f"| Orphan bank rows (no payment) | {r['orphan_bank_rows']:,} |",
              f"| Matched automatically | {r['matched']:,} ({100 * r['matched'] / r['payments']:.1f}%) |",
              f"| Open exceptions | {r['exceptions']:,} |",
              f"| Correct matches (TP) | {s['tp']:,} |", f"| Incorrect matches (FP) | {s['fp']:,} |",
              f"| Missed matches (FN) | {s['fn']:,} |", f"| Correct exceptions (TN) | {s['tn']:,} |",
              f"| Precision | {pct(s['precision'])} |", f"| Recall | {pct(s['recall'])} |", f"| F1 | {pct(s['f1'])} |",
              f"| Accuracy | {pct(s['accuracy'])} = ({s['tp']:,} + {s['tn']:,}) / {s['total']:,} |",
              f"| Exception-class precision / recall | {pct(r['exception_class']['precision'])} / {pct(r['exception_class']['recall'])} |",
              f"| Ground-truth level | {'payment status and the matched bank row' if s['pair_level'] else 'payment status only (the answer key has no bank-row identity)'} |",
              f"| Processing time (median of {t['repeats']} runs) | {t['wall_median']:.3f} s (min {t['wall_min']:.3f}, max {t['wall_max']:.3f}) |",
              f"| Stage time, match / verify | {t['match_median']:.3f} s / {t['verify_median']:.3f} s |",
              f"| Throughput | {r['throughput']:,.0f} payments per second |",
              f"| Certification | {r['certification']} |",
              f"| Checks | {r['checks']['PASS']} pass, {r['checks']['FAIL']} fail, {r['checks']['FLAG']} flagged, {r['checks']['N/A']} not applicable |",
              f"| Result hash | `{r['result_sha256'][:16]}...` |", "",
              "Exceptions by outcome:", "", "| Outcome | Count |", "|---|---|"]
        L += [f"| {k} | {v:,} |" for k, v in r["outcomes"].items()]
        L += ["", "Planted category versus engine decision:", "", "| Planted category | Payments | Matched by engine |", "|---|---|---|"]
        L += [f"| {k} | {v['n']:,} | {v['matched']:,} |" for k, v in sorted(s["by_category"].items())]
        L += [""]
    L += ["## Environment", "", f"- Python {env['python']}, pandas {env['pandas']}, numpy {env['numpy']}",
          f"- {env['platform']}, {env['cpu']} logical CPUs", "- Timings depend on the machine; counts and hashes do not.", "",
          "## What this does not show", "",
          "- Performance on real Razorpay or bank data. All data here is synthetic and generated from the same plan the answer key describes.",
          "- Settlement reports and balance files were not part of these two datasets, so settlement maths and accounting continuity "
          "are checked by the unit tests in `tests/test_engine_scenarios.py`, not by this evaluation.", ""]
    return "\n".join(L)


def readme_block(results):
    """Markdown table for the README, rebuilt from the measured results on every run."""
    cols = [r["label"] for r in results]
    rows = [("Payment records", lambda r: f"{r['payments']:,}"), ("Bank records", lambda r: f"{r['bank_rows']:,}"),
            ("Correct matches (TP)", lambda r: f"{r['score']['tp']:,}"), ("Incorrect matches (FP)", lambda r: f"{r['score']['fp']:,}"),
            ("Missed matches (FN)", lambda r: f"{r['score']['fn']:,}"), ("Correct exceptions (TN)", lambda r: f"{r['score']['tn']:,}"),
            ("Precision", lambda r: pct(r["score"]["precision"])), ("Recall", lambda r: pct(r["score"]["recall"])),
            ("F1", lambda r: pct(r["score"]["f1"])), ("Accuracy", lambda r: pct(r["score"]["accuracy"])),
            ("Open exceptions", lambda r: f"{r['exceptions']:,}"),
            ("Median processing time", lambda r: f"{r['timing']['wall_median']:.2f} s"),
            ("Certification", lambda r: r["certification"])]
    L = ["| Measure | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    L += [f"| {name} | " + " | ".join(fn(r) for r in results) + " |" for name, fn in rows]
    return "\n".join(L)


def update_readme(results):
    p = ROOT / "README.md"
    if not p.exists():
        return False
    t = p.read_text(encoding="utf-8")
    a, b = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
    if a not in t or b not in t:
        return False
    p.write_text(t[:t.index(a) + len(a)] + "\n" + readme_block(results) + "\n" + t[t.index(b):], encoding="utf-8")
    return True


def write_sample_reports(out, tag):
    d = ROOT / "docs" / "sample_reports"
    d.mkdir(parents=True, exist_ok=True)
    res = out["res"]
    show = ["payment_id", "amount", "date", "bank_amount", "bank_date", "status", "outcome", "confidence", "evidence", "reason"]
    res[show].to_csv(d / f"results_{tag}.csv", index=False)
    ex = res[res["status"] == "exception"].merge(out["entries"], left_on="payment_id", right_on="item", how="left")
    ex[["payment_id", "amount", "date", "outcome", "reason", "suggested_entry"]].to_csv(d / f"exceptions_{tag}.csv", index=False)
    (d / f"audit_certificate_{tag}.json").write_text(json.dumps(out["manifest"], indent=2, default=str), encoding="utf-8")
    audit.decision_trail(out).to_csv(d / f"decision_trail_{tag}.csv", index=False)
    log_path = d / f"sample_audit_log_{tag}.jsonl"
    log_path.unlink(missing_ok=True)
    log = audit.Log(log_path)
    log.add("evaluation", "run_started", "script", dict(PARAMS, files=f"data set {tag}"), "eval")
    log.add("engine", "run_completed", out["manifest"]["certificate_sha256"][:12],
            dict(records=len(res), matched=int((res["status"] == "matched").sum()), exceptions=int((res["status"] == "exception").sum()),
                 certification=out["status"], result_sha256=out["manifest"]["result_sha256"][:16]), "eval")
    return [p.name for p in sorted(d.glob(f"*{tag}*"))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=["2000", "real", "hard", "all"], default="all")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--no-reports", action="store_true")
    a = ap.parse_args()
    names = list(DATASETS) if a.dataset == "all" else [a.dataset]
    results, outs = [], {}
    for n in names:
        outs[n], r = evaluate(n, DATASETS[n], a.repeats)
        results.append(r)
        print(f"{n}: {r['matched']}/{r['payments']} matched, TP {r['score']['tp']} FP {r['score']['fp']} FN {r['score']['fn']} "
              f"TN {r['score']['tn']}, {r['timing']['wall_median']:.3f}s, {r['certification']}")
    env = dict(python=platform.python_version(), pandas=pd.__version__, numpy=np.__version__, platform=platform.platform(),
               cpu=__import__("os").cpu_count())
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "evaluation_results.md").write_text(markdown(results, env), encoding="utf-8")
    (ROOT / "evaluation" / "results").mkdir(exist_ok=True)
    (ROOT / "evaluation" / "results" / "latest.json").write_text(json.dumps(dict(env=env, results=results), indent=2, default=str), encoding="utf-8")
    if a.dataset == "all" and update_readme(results):
        print("updated the results table in README.md")
    if not a.no_reports and "2000" in outs:
        print("sample reports:", write_sample_reports(outs["2000"], "2000"))
    print("wrote docs/evaluation_results.md and evaluation/results/latest.json")


if __name__ == "__main__":
    main()
