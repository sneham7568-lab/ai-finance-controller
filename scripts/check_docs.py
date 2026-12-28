"""Check the documentation against the repository.

    python scripts/check_docs.py            # errors fail the run; missing screenshots and placeholders are warnings
    python scripts/check_docs.py --strict   # warnings fail too (use before the final push)

Checks: relative links and images exist, in-page anchors exist, Mermaid blocks are structurally valid, code fences are closed,
backticked repository paths exist, `engine.name` and `module.function` references exist, the README results table matches
evaluation/results/latest.json, and no obvious secrets are committed.
Mermaid is checked structurally only (diagram type, balanced brackets and quotes); it is not rendered.
"""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evaluation"))
errors, warnings = [], []
DOCS = [ROOT / "README.md"] + sorted((ROOT / "docs").glob("*.md")) + sorted((ROOT / "docs").glob("images/screenshots/README.md"))
MERMAID = ("flowchart", "graph", "sequenceDiagram", "stateDiagram", "classDiagram", "gantt", "erDiagram", "pie")
PLACEHOLDERS = ("YOUR-USERNAME", "YOUR-REPO", "REPLACE-WITH-VIDEO-URL", "YOUR NAME")
GENERATED_OK = {"audit_log.jsonl", "payments.csv", "bank.csv", "results.csv", "exceptions.csv", "audit_certificate.json", "decision_trail.csv"}


def slug(h):
    h = re.sub(r"[`*_]", "", h.strip().lower())
    return re.sub(r"[^\w\- ]", "", h).replace(" ", "-")


def funcs_of(py):
    tree = ast.parse((ROOT / py).read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    names |= {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    return names


MODULE_FUNCS = {m: funcs_of(f"{m}.py") for m in ("engine", "audit", "app", "ui")}
for f in (ROOT / "about").glob("*.py"):
    MODULE_FUNCS[f"about/{f.stem}"] = funcs_of(f"about/{f.name}")
ALL_FUNCS = set().union(*MODULE_FUNCS.values())

for doc in DOCS:
    if not doc.exists():
        continue
    text, rel = doc.read_text(encoding="utf-8"), doc.relative_to(ROOT)
    if text.count("```") % 2:
        errors.append(f"{rel}: unclosed code fence")
    for block in re.findall(r"```mermaid\n(.*?)```", text, re.S):
        first = block.strip().splitlines()[0].strip()
        if not first.startswith(MERMAID):
            errors.append(f"{rel}: mermaid block starts with '{first[:30]}'")
        for ln in block.splitlines():
            if ln.count("[") != ln.count("]") or ln.count("(") != ln.count(")") or ln.count("{") != ln.count("}") or ln.count('"') % 2:
                errors.append(f"{rel}: unbalanced brackets or quotes in mermaid line: {ln.strip()[:70]}")
    body = re.sub(r"```.*?```", "", text, flags=re.S)
    heads = {slug(h) for h in re.findall(r"^#+\s+(.*)$", body, re.M)}
    for target in re.findall(r"\]\(([^)\s]+)\)", body):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        path, _, frag = target.partition("#")
        if not path:
            if frag and frag not in heads:
                errors.append(f"{rel}: anchor #{frag} has no matching heading")
            continue
        dest = (doc.parent / path).resolve()
        if not dest.exists():
            (warnings if "screenshots/" in path and not path.endswith("README.md") and "components" not in path else errors).append(
                f"{rel}: missing file {path}")
    for tok in re.findall(r"`([^`\n]+)`", body):
        t = tok.strip().rstrip("/")
        if re.fullmatch(r"(docs|data|scripts|tests|evaluation|about)/[\w./*-]+", t) and "*" not in t:
            if not (ROOT / t).exists() and Path(t).name not in GENERATED_OK:
                warnings.append(f"{rel}: path `{t}` not found") if t.startswith("data/") else errors.append(f"{rel}: path `{t}` not found")
        m = re.fullmatch(r"(engine|audit|app|ui)\.(\w+)(\(\))?", t)
        if m and m.group(2) != "py" and m.group(2) not in MODULE_FUNCS[m.group(1)] and not (m.group(1) == "app" and m.group(2) in ("read_csv",)):
            errors.append(f"{rel}: `{t}` does not exist in {m.group(1)}.py")
        m = re.fullmatch(r"(?:about/)?(\w+)\.py", t)
        if m and m.group(0) not in ("README.md",) and not any((ROOT / p / t).exists() for p in (".", "about", "scripts", "evaluation", "tests")):
            errors.append(f"{rel}: file `{t}` not found")
    for ph in PLACEHOLDERS:
        if ph in text:
            warnings.append(f"{rel}: placeholder '{ph}' still present")

for img in ["dashboard", "data_upload", "reconciliation", "match_results", "exceptions", "validation_centre", "certification"]:
    if not (ROOT / "docs/images/screenshots" / f"{img}.png").exists():
        warnings.append(f"screenshot missing: docs/images/screenshots/{img}.png")

latest = ROOT / "evaluation/results/latest.json"
if latest.exists() and (ROOT / "README.md").exists():
    import run_evaluation as ev
    res = json.loads(latest.read_text(encoding="utf-8"))["results"]
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    block = t[t.index("<!-- RESULTS:START -->") + 22:t.index("<!-- RESULTS:END -->")].strip()
    if block != ev.readme_block(res):
        errors.append("README results table is out of date: run python evaluation/run_evaluation.py")
else:
    warnings.append("no evaluation results yet: run python evaluation/run_evaluation.py")

secret = re.compile(r"(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{8,}|rzp_(live|test)_\w+|AKIA[0-9A-Z]{16}", re.I)
for p in list(ROOT.rglob("*.py")) + list(ROOT.rglob("*.md")) + list(ROOT.rglob("*.toml")) + list(ROOT.rglob("*.yml")):
    if any(x in p.parts for x in ("venv", ".git", "__pycache__")) or p.name == "check_docs.py":
        continue
    if secret.search(p.read_text(encoding="utf-8", errors="ignore")):
        errors.append(f"possible secret in {p.relative_to(ROOT)}")
for need in ["payments_2000.csv", "bank_2000.csv", "answer_key_2000.csv"]:
    if not (ROOT / "data" / need).exists():
        errors.append(f"data/{need} missing")
for kind in ("payments", "bank", "settlement", "balances", "answer_key"):
    for sfx in ("ok", "hold", "bad"):
        if not (ROOT / "data" / f"{kind}_{sfx}.csv").exists():
            warnings.append(f"demo scenario file missing: data/{kind}_{sfx}.csv")
            break

for w in sorted(set(warnings)):
    print("WARNING", w)
for e in sorted(set(errors)):
    print("ERROR  ", e)
print(f"{len(set(errors))} errors, {len(set(warnings))} warnings")
sys.exit(1 if errors or (warnings and "--strict" in sys.argv) else 0)
