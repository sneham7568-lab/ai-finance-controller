"""Draw the four documentation diagrams into docs/images/ (matplotlib only).

    python scripts/make_diagrams.py

Every box names a real function or file of this repository. The script fails if any text does not fit inside its box.
"""
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
BG, PANEL, LINE, TX, MUT = "#0b1220", "#0f1a2e", "#26385c", "#ffffff", "#9fb0cc"
BLUE, GREEN, AMBER, RED = "#38bdf8", "#22c55e", "#f59e0b", "#ef4444"
problems = []


class Canvas:
    def __init__(self, w, h, title, subtitle=""):
        self.w, self.h = w, h
        self.fig = plt.figure(figsize=(w / 10, h / 10), dpi=110, facecolor=BG)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, w); self.ax.set_ylim(0, h); self.ax.axis("off")
        self.ax.text(3, h - 4, title, color=TX, fontsize=19, fontweight="bold", va="center")
        if subtitle:
            self.ax.text(3, h - 9.5, subtitle, color=MUT, fontsize=11, va="center")
        self.boxes = {}
        self.arrows = []

    def box(self, key, x, y, w, h, head, body="", color=BLUE, wrap=26, size=10.5):
        self.ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.4", fc=PANEL, ec=color, lw=1.8))
        self.ax.add_patch(FancyBboxPatch((x, y + h - 1.0), w, 1.0, boxstyle="round,pad=0,rounding_size=0.4", fc=color, ec=color, lw=0))
        lines = textwrap.wrap(head, wrap - 2)
        t1 = self.ax.text(x + w / 2, y + h - 4.2 - 2.2 * (len(lines) - 1) / 2, "\n".join(lines), color=TX, fontsize=size + 1.5, fontweight="bold",
                          ha="center", va="center", linespacing=1.15)
        texts = [t1]
        if body:
            blines = []
            for para in body.split("\n"):
                blines += textwrap.wrap(para, wrap) or [""]
            top = y + h - 4.2 - 2.4 * len(lines) - 0.8
            texts.append(self.ax.text(x + 1.4, top, "\n".join(blines), color=MUT, fontsize=size, ha="left", va="top", linespacing=1.3))
        self.boxes[key] = (x, y, w, h, texts)

    def arrow(self, a, b, color=BLUE, side=("r", "l"), label=""):
        def pt(k, s):
            x, y, w, h, _ = self.boxes[k]
            return {"r": (x + w, y + h / 2), "l": (x, y + h / 2), "t": (x + w / 2, y + h), "b": (x + w / 2, y)}[s]
        p, q = pt(a, side[0]), pt(b, side[1])
        self.arrows.append((a, b, p, q))
        self.ax.annotate("", xy=q, xytext=p, arrowprops=dict(arrowstyle="-|>", color=color, lw=2, shrinkA=1, shrinkB=1, mutation_scale=16))
        if label:
            self.ax.text((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 1.6, label, color=color, fontsize=9.5, ha="center", va="bottom", fontweight="bold")

    def note(self, x, y, text, color=MUT, size=10, ha="left", bold=False):
        self.ax.text(x, y, text, color=color, fontsize=size, ha=ha, va="center", fontweight="bold" if bold else "normal")

    def save(self, name):
        self.fig.canvas.draw()
        r = self.fig.canvas.get_renderer()
        inv = self.ax.transData.inverted()
        for key, (x, y, w, h, texts) in self.boxes.items():
            for t in texts:
                bb = t.get_window_extent(r)
                (x0, y0), (x1, y1) = inv.transform((bb.x0, bb.y0)), inv.transform((bb.x1, bb.y1))
                if x0 < x - 0.05 or x1 > x + w + 0.05 or y0 < y - 0.05 or y1 > y + h + 0.05:
                    problems.append(f"{name}: text overflows box '{key}' ({x0:.1f}-{x1:.1f}, {y0:.1f}-{y1:.1f}) vs ({x:.1f}-{x + w:.1f}, {y:.1f}-{y + h:.1f})")
        ks = list(self.boxes)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                ax_, ay, aw, ah, _ = self.boxes[a]; bx, by, bw, bh, _ = self.boxes[b]
                if ax_ < bx + bw and bx < ax_ + aw and ay < by + bh and by < ay + ah:
                    problems.append(f"{name}: boxes '{a}' and '{b}' overlap")
        for a, b, p, q in self.arrows:
            for t in [i / 40 for i in range(1, 40)]:
                x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
                for k in ks:
                    if k in (a, b):
                        continue
                    bx, by, bw, bh, _ = self.boxes[k]
                    if bx < x < bx + bw and by < y < by + bh:
                        problems.append(f"{name}: arrow {a}->{b} crosses box '{k}'")
                        break
                else:
                    continue
                break
        self.fig.savefig(OUT / name, facecolor=BG)
        plt.close(self.fig)


def system_architecture():
    c = Canvas(200, 92, "System architecture", "Payment records and bank records in, a certified reconciliation report and an audit trail out")
    ins = [("pay", "payments.csv", "payment_id, amount, date", 58), ("bank", "bank.csv", "payment_id, amount, date", 43),
           ("set", "Optional inputs", "settlement report; bank balances; answer key (for accuracy)", 28)]
    for k, h, b, y in ins:
        c.box(k, 2, y - 3, 25, 12.5, h, b, BLUE, wrap=24, size=9.5)
    stages = [("ing", "Ingestion", "app.py read_csv: parse CSV, lower-case headers", BLUE),
              ("val", "Input validation", "Required columns present, else the run stops and the failure is logged", AMBER),
              ("norm", "Normalisation", "engine.prepare: trim and upper-case ids, round amounts to 2 dp, parse dates, flag duplicate bank rows", BLUE),
              ("match", "Matching engine", "engine.propose suggests matches with confidence and evidence; engine.verify_proposals re-checks each one in Decimal", GREEN),
              ("res", "Matched + exceptions", "engine.assemble: one result row per payment; bucket_bank: every bank row in one bucket; suggest_entries", GREEN),
              ("fin", "Financial validation", "engine.verification_suite: 15 to 17 checks (conservation, match re-check, settlement maths, continuity, SLA, determinism)", AMBER),
              ("cert", "Certification", "engine.certify reads only the check table: AUTO-CERTIFIED, UNVERIFIED or BLOCKED", GREEN)]
    x = 33
    for i, (k, h, b, col) in enumerate(stages):
        c.box(k, x, 28, 21.5, 46, h, b, col, wrap=22, size=9.2)
        x += 24.3
    for k in ("pay", "bank", "set"):
        c.arrow(k, "ing", BLUE, ("r", "l"))
    for a, b in zip([s[0] for s in stages[:-1]], [s[0] for s in stages[1:]]):
        c.arrow(a, b, BLUE)
    c.box("out", 155, 4, 43, 21, "Final reports", "results.csv and exceptions.csv; audit certificate JSON with SHA-256 hashes; decision trail; Streamlit pages", GREEN, wrap=44, size=9.2)
    c.arrow("cert", "out", GREEN, ("b", "t"))
    c.box("ui", 33, 4, 56, 16, "Streamlit application", "app.py pages, ui.py navigation, about/ architecture and transaction explorer", BLUE, wrap=58, size=9.2)
    c.box("aud", 93, 4, 58, 16, "Audit log (audit.py)", "Hash-chained events: runs, failures, rule changes, reviews, exports", AMBER, wrap=60, size=9.2)
    c.save("system_architecture.png")


def reconciliation_workflow():
    c = Canvas(200, 78, "Reconciliation workflow", "What happens between the Run button and the final report (engine.run_all)")
    steps = [("1", "Prepare", "prepare()", "Normalise ids, amounts, dates; mark repeated bank references as duplicates", BLUE),
             ("2", "Propose", "propose()", "Candidate matches with confidence and evidence; unmatched payments are classified", BLUE),
             ("3", "Verify", "verify_proposals()", "Re-check amount, fee limit, date window, id closeness and one-to-one use in Decimal", GREEN),
             ("4", "Assemble", "assemble(), bucket_bank()", "One result row per payment; each bank row placed in exactly one bucket", GREEN),
             ("5", "Validate", "verification_suite()", "Run the check table, including a full second run that must give the same hash", AMBER),
             ("6", "Certify", "certify()", "Failed critical check blocks; failed evidence check holds; otherwise certified", GREEN),
             ("7", "Seal", "run_all() manifest", "SHA-256 of inputs, rules, proposals and results; certificate hash", BLUE)]
    x = 3
    for i, (n, h, fn, b, col) in enumerate(steps):
        c.box(f"s{i}", x, 30, 25, 36, f"{n}. {h}", fn + "\n" + b, col, wrap=24, size=9.2)
        if i:
            c.arrow(f"s{i - 1}", f"s{i}", BLUE)
        x += 27.6
    c.box("exc", 30, 4, 62, 19, "Exceptions", "missing, amount_mismatch, referred, settlement_mismatch. Each has a reason and a suggested journal entry. Nothing is posted.", AMBER, wrap=64, size=9.2)
    c.box("rev", 100, 4, 62, 19, "Human review (app.py)", "Approve, reject or escalate an exception with a note. Recorded in the audit log, not applied to any ledger.", BLUE, wrap=64, size=9.2)
    c.arrow("s3", "exc", AMBER, ("b", "t"))
    c.arrow("exc", "rev", AMBER)
    c.save("reconciliation_workflow.png")


def validation_certification():
    c = Canvas(200, 92, "Validation and certification", "Two different questions: is the report structurally sound, and did the matcher choose the right pairs?")
    c.box("crit", 3, 52, 50, 30, "Critical checks", "Row conservation; every match re-checked; no bank row reused; fuzzy matches have id evidence; reported exceptions re-confirmed; settlement maths; balance continuity; deterministic re-run", RED, wrap=50, size=9.2)
    c.box("evid", 3, 26, 50, 21, "Evidence checks", "Unresolved items within the allowed number; settlement-style credits explained by a settlement report; balances cover every statement date", AMBER, wrap=50, size=9.2)
    c.box("info", 3, 4, 50, 17, "Information only", "Duplicate rows detected; SLA ageing of pending items; input and rule fingerprints. These never change the decision.", BLUE, wrap=50, size=9.2)
    c.box("gate", 76, 30, 40, 40, "certify()", "Reads the check table only. The matching agent cannot change the outcome.", BLUE, wrap=38, size=10)
    for k in ("crit", "evid", "info"):
        c.arrow(k, "gate", BLUE)
    c.box("bl", 140, 60, 58, 22, "BLOCKED (dashboard) / FAILED (validation pages)", "At least one critical check failed.", RED, wrap=56, size=9.4)
    c.box("uv", 140, 34, 58, 22, "UNVERIFIED (dashboard) / HOLD (validation pages)", "No critical failure, but an evidence check failed.", AMBER, wrap=56, size=9.4)
    c.box("ok", 140, 4, 58, 26, "AUTO-CERTIFIED / CERTIFIED", "Every mandatory check passed. This does not mean every payment matched or settled; exceptions can remain open.", GREEN, wrap=56, size=9.4)
    c.arrow("gate", "bl", RED, ("r", "l")); c.arrow("gate", "uv", AMBER, ("r", "l")); c.arrow("gate", "ok", GREEN, ("r", "l"))
    c.save("validation_certification.png")


def matching_decision():
    c = Canvas(200, 122, "Matching decision flowchart", "engine.propose(), then engine.verify_proposals(), for one payment. Green boxes are proposals; every proposal goes to the verifier.")
    c.box("start", 3, 96, 26, 16, "Payment", "Repeated bank references are already excluded", BLUE, wrap=24, size=9)
    c.box("set", 34, 96, 34, 16, "Listed in a settlement report whose id is a bank credit?", "", BLUE, wrap=32, size=9.6)
    c.box("same", 73, 96, 34, 16, "Same id in an unused bank row?", "", BLUE, wrap=32, size=9.6)
    c.box("fit", 112, 96, 40, 16, "Fee gap from 0 to the limit AND date gap within the window?", "", BLUE, wrap=38, size=9.6)
    c.box("idp", 157, 96, 40, 16, "id_exact / id_tolerant", "Confidence 0.99 or 0.97", GREEN, wrap=38, size=9.2)
    c.box("setp", 34, 70, 34, 20, "Settlement proposal", "Confidence 0.99", GREEN, wrap=32, size=9.2)
    c.box("near", 73, 70, 34, 20, "Free bank row with an id within 2 edits that fits fee and date?", "", BLUE, wrap=32, size=9.6)
    c.box("mm", 112, 70, 40, 20, "Exception: amount_mismatch", "Also the label for a date-only gap (known limitation)", AMBER, wrap=38, size=9.2)
    c.box("fz", 34, 44, 34, 20, "fuzzy_id proposal", "Confidence 0.93, 0.9 or 0.8 by edit count", GREEN, wrap=32, size=9.2)
    c.box("best", 73, 44, 34, 20, "Strictly best choice for the payment AND the bank row?", "", BLUE, wrap=32, size=9.6)
    c.box("amt", 112, 44, 40, 20, "Exactly one row fits amount and date only?", "Yes: fuzzy_amount proposal, confidence 0.5. No: exception missing.", BLUE, wrap=38, size=9.2)
    c.box("ref", 73, 18, 34, 20, "Exception: referred", "Equal candidates, a person decides", AMBER, wrap=32, size=9.2)
    c.box("rej", 112, 18, 40, 20, "Verifier rejects fuzzy_amount", "Amount and date alone are not evidence: outcome missing", AMBER, wrap=38, size=9.2)
    c.box("ver", 157, 18, 40, 72, "Verifier (Decimal)", "Receives every proposal.\nSettlement: line amounts, fee limit, net equals the bank credit.\nOne-to-one: fee gap 0 to limit, date gap within window, ids identical (id_*) or within 2 edits (fuzzy_id).\nNo bank row or payment may be used twice.\nAccepted: matched. Rejected: exception with the verifier's reason.", GREEN, wrap=38, size=9)
    c.arrow("start", "set", BLUE); c.arrow("set", "same", BLUE, label="no"); c.arrow("set", "setp", GREEN, ("b", "t"), label="yes")
    c.arrow("same", "fit", BLUE, label="yes"); c.arrow("same", "near", BLUE, ("b", "t"), label="no")
    c.arrow("fit", "idp", GREEN, label="yes"); c.arrow("fit", "mm", AMBER, ("b", "t"), label="no")
    c.arrow("near", "best", BLUE, ("b", "t"), label="yes"); c.arrow("near", "amt", BLUE, ("b", "t"), label="no")
    c.arrow("best", "fz", GREEN, ("l", "r"), label="yes"); c.arrow("best", "ref", AMBER, ("b", "t"), label="no")
    c.arrow("amt", "rej", AMBER, ("b", "t"))
    c.arrow("idp", "ver", GREEN, ("b", "t"))
    c.note(3, 6, "A payment whose same-id bank row is already taken, or that has no candidate at all, ends as an exception (missing). Competition is resolved before any fuzzy_id is proposed.", MUT, 9.2)
    c.save("matching_decision.png")


def video_thumbnail():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 128); ax.set_ylim(0, 72); ax.axis("off")
    ax.add_patch(FancyBboxPatch((6, 6), 116, 60, boxstyle="round,pad=0,rounding_size=2", fc=PANEL, ec=LINE, lw=2))
    ax.text(64, 52, "AI Finance Controller", color=TX, fontsize=40, fontweight="bold", ha="center")
    ax.text(64, 43, "Verifier-first payment reconciliation", color=BLUE, fontsize=20, ha="center")
    ax.add_patch(plt.Circle((64, 27), 8, fc=GREEN, ec="none"))
    ax.add_patch(plt.Polygon([[61, 22.5], [61, 31.5], [69, 27]], closed=True, fc=BG, ec="none"))
    ax.text(64, 12, "5-minute pitch  |  Razorpay AI Buildathon  |  Track 04", color=MUT, fontsize=15, ha="center")
    fig.savefig(OUT / "video_thumbnail.png", facecolor=BG); plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    system_architecture(); reconciliation_workflow(); validation_certification(); matching_decision(); video_thumbnail()
    if problems:
        print("\n".join(problems)); raise SystemExit(1)
    print("wrote 5 images to", OUT)
