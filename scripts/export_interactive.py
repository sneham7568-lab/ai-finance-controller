"""Export the interactive architecture views as standalone HTML pages for GitHub Pages.

    python scripts/export_interactive.py            # writes docs/interactive/*.html and docs/index.html

The pages are the same SVG + JavaScript viewer the Streamlit app uses (about/widget.py). They need no server and no network:
open them from a file, or publish the docs/ folder with GitHub Pages. Numbers come from a real run of the engine on the committed
2,000-payment sample (data/payments_2000.csv), so the pages show real results, not mock-ups.
"""
import sys
from html import escape
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import engine  # noqa: E402
from about import graphs, metrics, replay, scanner, twosided, validation_view, walkthrough, widget  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs"
BACK = ('<a href="{href}" style="position:fixed;left:10px;bottom:10px;z-index:99;background:#0f1a2e;color:#38bdf8;border:1px solid #26385c;'
        'border-radius:8px;padding:6px 12px;font:600 12px Segoe UI,Arial,sans-serif;text-decoration:none">&larr; All interactive views</a>')


def read(name):
    df = pd.read_csv(ROOT / "data" / name)
    df.columns = [c.strip().lower() for c in df.columns]
    return df


def run_sample():
    pay, bank = read("payments_2000.csv"), read("bank_2000.csv")
    raw = {"payments": (ROOT / "data/payments_2000.csv").read_bytes(), "bank": (ROOT / "data/bank_2000.csv").read_bytes()}
    return engine.run_all(pay, bank, None, None, dict(fee_pct=3.0, day_window=2, sla_days=3, max_unresolved=0), raw)


def wrap(html, href):
    return html.replace("<body>", "<body>" + BACK.format(href=href), 1) if "<body>" in html else html + BACK.format(href=href)


def main():
    out = run_sample()
    scan = scanner.scan_repo(ROOT)
    pages = OUT / "interactive"
    pages.mkdir(parents=True, exist_ok=True)
    ex = walkthrough.find_examples(out)
    pid = (ex.get("Amount mismatch") or ex.get("Fuzzy id match") or next(iter(ex.values())))[0]
    ids = twosided.pick_window(out, 10, None, pid)
    g2, path2 = twosided.build(out, ids, pid)
    rows = validation_view.pipeline_rows(out["checks"])
    state = validation_view.STATE_MAP[out["status"]]
    gv, pv = graphs.validation_graph(rows, out, state, validation_view.STATE_TEXT[state], None)
    res = out["res"].head(400)
    note = ("Replays the stored outcome of the first 400 payments of a real run on data/payments_2000.csv. "
            f"The engine processed the whole batch at once in {out['t_match']:.2f} s on the machine that built this page.")
    views = [
        ("workflow", "Interactive workflow", "Two streams enter the engine and branch into outcomes. Click a stage to see the function that implements it.",
         widget.build_html(graphs.workflow_graph(scan, metrics.live_counts(out)), "flow", 760)),
        ("code_architecture", "Code architecture", "Files, functions, calls and data flow discovered by scanning this repository with Python's ast module. Drag, zoom, search.",
         widget.build_html(graphs.code_graph(scan), "force", 780)),
        ("validation_pipeline", "Validation pipeline", "Ten validation steps, each coloured by its real result, feeding the certification gate. Click a step for its evidence.",
         widget.build_html(gv, "flow", 620, path=pv, intro="<h3>How the decision was reached</h3><p class='hint'>Click a step to see the evidence, or click the gate to see the rule.</p>")),
        ("transaction_explorer", "Transaction explorer", f"One payment ({pid}) next to its bank entry, with the checks that cover it. Click any payment or bank row.",
         widget.build_html(g2, "flow", 700, path=path2, path_label=f"Selected: {pid}",
                           intro="<h3>Two-sided reconciliation</h3><p class='hint'>Green lines are matches, red lines discrepancies, dashed lines rejected candidates or ignored duplicates.</p>")),
        ("processing_replay", "Processing replay", "Watch matched records and exceptions accumulate. A replay of a stored result, not a live run.",
         replay.build_html(list(zip(res["payment_id"], res["outcome"])), 520, note)),
    ]
    cards = []
    for slug, title, desc, html in views:
        (pages / f"{slug}.html").write_text(wrap(html, "../index.html"), encoding="utf-8")
        cards.append(f'<a class="card" href="interactive/{slug}.html"><b>{escape(title)}</b><span>{escape(desc)}</span></a>')
    counts = out["manifest"]["counts"]
    index = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Finance Controller: interactive architecture</title><style>
body{{margin:0;background:#0b1220;color:#e2e8f0;font-family:Segoe UI,Arial,sans-serif}}main{{max-width:980px;margin:0 auto;padding:40px 20px}}
h1{{margin:0 0 6px;font-size:1.9rem;color:#fff}}p{{color:#9fb0cc;line-height:1.55}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin:26px 0}}
.card{{display:flex;flex-direction:column;gap:6px;background:#0f1a2e;border:1px solid #26385c;border-left:4px solid #38bdf8;border-radius:12px;padding:16px 18px;text-decoration:none;transition:transform .15s,border-color .15s}}
.card:hover{{transform:translateY(-2px);border-color:#38bdf8}}.card b{{color:#fff;font-size:1.05rem}}.card span{{color:#9fb0cc;font-size:.88rem;line-height:1.45}}
small{{color:#64748b}}a.repo{{color:#38bdf8}}</style></head><body><main>
<h1>AI Finance Controller</h1><p>Interactive views of the architecture, exported from the same code that powers the Streamlit app. They run entirely in your browser: no server, no network.</p>
<div class="grid">{''.join(cards)}</div>
<p><small>Data: a real run of the engine on the committed 2,000-payment synthetic sample ({counts['matched']:,} matched, {counts['exceptions']:,} exceptions, status {escape(out['status'])}).
Regenerate with <code>python scripts/export_interactive.py</code>. Source and documentation: the repository README.</small></p></main></body></html>"""
    (OUT / "index.html").write_text(index, encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print("wrote", OUT / "index.html", "and", len(views), "pages in", pages)


if __name__ == "__main__":
    main()
