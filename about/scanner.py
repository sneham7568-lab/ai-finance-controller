"""Static scan of the repository, using Python's own ast module.

Everything shown in the Code Architecture graph is discovered here: files, functions,
imports, function calls and CSV data flow. Nothing is hand-written.
"""
import ast
import os
from pathlib import Path

SKIP_DIRS = {"venv", ".venv", "env", "__pycache__", ".git", "node_modules", "site-packages",
             ".idea", ".vscode", "build", "dist", ".pytest_cache"}
DEFAULT_EXCLUDE = ("about", "tests")
HELPER_CALLER_LIMIT = 3


def _doc_line(node):
    d = ast.get_docstring(node)
    return d.strip().splitlines()[0] if d else ""


def _sloc(lines, a, b):
    return sum(1 for ln in lines[a - 1:b] if ln.strip() and not ln.strip().startswith("#"))


def _str_value(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                parts.append(str(v.value))
            elif isinstance(v, ast.FormattedValue):
                try:
                    parts.append("{" + ast.unparse(v.value) + "}")
                except Exception:
                    parts.append("{...}")
        return "".join(parts)
    return None


def _module_name(rel):
    parts = list(Path(rel).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _is_csv(s):
    return isinstance(s, str) and ".csv" in s.lower()


def _data_refs(scope_nodes):
    """CSV names used in a scope: (name, kind, lineno). kind: read/write/upload/download/reference."""
    found, claimed = [], set()
    for root in scope_nodes:
        for n in ast.walk(root):
            if not isinstance(n, ast.Call):
                continue
            fn = n.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            a0 = _str_value(n.args[0]) if n.args else None
            if name == "read_csv" and _is_csv(a0):
                found.append((a0, "read", n.lineno)); claimed.add(id(n.args[0]))
            elif name == "to_csv" and _is_csv(a0):
                found.append((a0, "write", n.lineno)); claimed.add(id(n.args[0]))
            elif name == "open" and _is_csv(a0):
                mode = ""
                if len(n.args) > 1 and _str_value(n.args[1]):
                    mode = _str_value(n.args[1])
                for kw in n.keywords:
                    if kw.arg == "mode" and _str_value(kw.value):
                        mode = _str_value(kw.value)
                found.append((a0, "write" if ("w" in mode or "a" in mode) else "read", n.lineno))
                claimed.add(id(n.args[0]))
            elif name == "file_uploader" and a0:
                found.append((a0, "upload", n.lineno)); claimed.add(id(n.args[0]))
            elif name == "download_button":
                fname = _str_value(n.args[2]) if len(n.args) > 2 else None
                for kw in n.keywords:
                    if kw.arg == "file_name":
                        fname = _str_value(kw.value)
                if fname:
                    found.append((fname, "download", n.lineno))
    inner = set()
    for root in scope_nodes:
        for n in ast.walk(root):
            if isinstance(n, ast.JoinedStr):
                inner.update(id(v) for v in n.values)
    for root in scope_nodes:
        for n in ast.walk(root):
            if isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in claimed and id(n) not in inner:
                s = _str_value(n)
                if _is_csv(s) and len(s) < 80 and " " not in s.strip() and not s.startswith("{"):
                    found.append((s, "reference", getattr(n, "lineno", 0)))
    seen, out = set(), []
    for item in found:
        key = (item[0], item[1])
        if key not in seen:
            seen.add(key); out.append(item)
    return out


def _calls(scope_nodes):
    """Raw calls in a scope: (lineno, 'name'|'attr', a, b)."""
    out = []
    for root in scope_nodes:
        for n in ast.walk(root):
            if isinstance(n, ast.Call):
                f = n.func
                if isinstance(f, ast.Name):
                    out.append((n.lineno, "name", f.id, None))
                elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                    out.append((n.lineno, "attr", f.value.id, f.attr))
    return out


def iter_py(root, exclude=DEFAULT_EXCLUDE):
    """All .py files under root, without walking into virtual environments, caches or the excluded top-level folders."""
    root = Path(root).resolve()
    found = []
    for dp, dns, fns in os.walk(root):
        top = Path(dp) == root
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".") and not (top and d in exclude)]
        found += [Path(dp) / f for f in fns if f.endswith(".py")]
    return sorted(found)


def scan_repo(root, exclude=DEFAULT_EXCLUDE):
    root = Path(root).resolve()
    files, funcs, errors = {}, {}, []
    parsed = {}
    for p in iter_py(root, exclude):
        rel = p.relative_to(root)
        rels = rel.as_posix()
        try:
            text = p.read_text(encoding="utf-8")
            tree = ast.parse(text)
        except Exception as e:
            errors.append(f"{rels}: {e}")
            continue
        parsed[rels] = (tree, text.splitlines())

    modmap = {_module_name(r): r for r in parsed}
    data, edges, call_lines = {}, [], {}

    def add_edge(s, t, kind, detail):
        for e in edges:
            if e["source"] == s and e["target"] == t and e["kind"] == kind:
                return
        edges.append(dict(source=s, target=t, kind=kind, detail=detail))

    imps = {}
    for rels, (tree, lines) in parsed.items():
        modules, names = {}, {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    modules[a.asname or a.name.split(".")[0]] = a.name
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                if n.level:
                    pkg = _module_name(rels).split(".")[:-1] if not rels.endswith("__init__.py") else _module_name(rels).split(".")
                    pkg = pkg[:len(pkg) - (n.level - 1)] if n.level > 1 else pkg
                    base = ".".join([x for x in pkg + ([n.module] if n.module else []) if x])
                for a in n.names:
                    names[a.asname or a.name] = (base, a.name)
        imps[rels] = (modules, names)

        defs = []
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.append((n.name, n))
            elif isinstance(n, ast.ClassDef):
                for m in n.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        defs.append((f"{n.name}.{m.name}", m))
        fids = []
        for name, node in defs:
            fid = f"{rels}::{name}"
            funcs[fid] = dict(id=fid, file=rels, name=name, line=node.lineno, end=node.end_lineno,
                              doc=_doc_line(node), sloc=_sloc(lines, node.lineno, node.end_lineno),
                              args=[a.arg for a in node.args.args])
            fids.append(fid)
        files[rels] = dict(id=rels, name=Path(rels).name, sloc=_sloc(lines, 1, len(lines)),
                           doc=_doc_line(tree), funcs=fids, imports=[])

    for rels, (tree, lines) in parsed.items():
        modules, names = imps[rels]
        for n in ast.walk(tree):
            tgt_mods = []
            if isinstance(n, ast.Import):
                tgt_mods = [(a.name, n.lineno) for a in n.names]
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                tgt_mods = [(base, n.lineno)] + [(f"{base}.{a.name}" if base else a.name, n.lineno) for a in n.names]
            for dotted, ln in tgt_mods:
                f = modmap.get(dotted)
                if f and f != rels:
                    files[rels]["imports"].append(f)
                    add_edge(rels, f, "import", f"{rels} imports {dotted} (line {ln})")

        scopes = [(rels, [s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))])]
        for fid in files[rels]["funcs"]:
            name = fid.split("::", 1)[1]
            node = next(nd for nm, nd in _defs(tree) if nm == name)
            scopes.append((fid, [node]))
        for scope_id, scope_nodes in scopes:
            for dname, kind, ln in _data_refs(scope_nodes):
                if kind == "reference" and "{" not in dname and not (root / dname).exists():
                    continue
                did = f"data::{dname}"
                if did not in data:
                    disk = (root / dname) if "{" not in dname else None
                    data[did] = dict(id=did, name=dname, template="{" in dname,
                                     exists=bool(disk and disk.exists()),
                                     size=disk.stat().st_size if disk and disk.exists() else None)
                scope_label = scope_id if "::" not in scope_id else scope_id.split("::", 1)[1] + "()"
                if kind in ("read", "upload"):
                    add_edge(did, scope_id, kind, f"{rels}:{ln} {scope_label} {'reads' if kind == 'read' else 'receives upload'} {dname}")
                elif kind in ("write", "download"):
                    add_edge(scope_id, did, kind, f"{rels}:{ln} {scope_label} {'writes' if kind == 'write' else 'offers download'} {dname}")
                else:
                    add_edge(scope_id, did, "reference", f"{rels}:{ln} {scope_label} refers to {dname}")
            for ln, kind, a, b in _calls(scope_nodes):
                target = None
                if kind == "name":
                    local = f"{rels}::{a}"
                    if local in funcs:
                        target = local
                    elif a in names:
                        base, orig = names[a]
                        f = modmap.get(base)
                        if f and f"{f}::{orig}" in funcs:
                            target = f"{f}::{orig}"
                else:
                    dotted = modules.get(a)
                    if dotted is None and a in names:
                        base, orig = names[a]
                        dotted = f"{base}.{orig}" if base else orig
                    f = modmap.get(dotted) if dotted else None
                    if f and f"{f}::{b}" in funcs:
                        target = f"{f}::{b}"
                if target and target != scope_id:
                    call_lines.setdefault((scope_id, target), []).append(ln)
        for fid in files[rels]["funcs"]:
            add_edge(rels, fid, "contains", f"{rels} defines {fid.split('::', 1)[1]}()")

    for (s, t), lns in call_lines.items():
        sname = s if "::" not in s else s.split("::", 1)[1] + "()"
        tname = t.split("::", 1)[1] + "()"
        sf = s.split("::")[0]
        add_edge(s, t, "call", f"{sf}:{min(lns)} {sname} calls {tname}" + (f" ({len(lns)} places)" if len(lns) > 1 else ""))

    return dict(root=str(root), files=files, functions=funcs, data=data, edges=edges,
                call_lines=call_lines, errors=errors)


def _defs(tree):
    out = []
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((n.name, n))
        elif isinstance(n, ast.ClassDef):
            for m in n.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out.append((f"{n.name}.{m.name}", m))
    return out


def helper_functions(scan, limit=HELPER_CALLER_LIMIT):
    """Functions called from `limit` or more different scopes (utility helpers)."""
    callers = {}
    for (s, t) in scan["call_lines"]:
        callers.setdefault(t, set()).add(s)
    return {t for t, c in callers.items() if len(c) >= limit}


def exec_order(scan, start, max_depth=2, skip_helpers=True):
    """Order in which functions are called from `start`, by source line (real call order)."""
    helpers = helper_functions(scan) if skip_helpers else set()
    by_src = {}
    for (s, t), lns in scan["call_lines"].items():
        by_src.setdefault(s, []).append((min(lns), t))
    seen, order = set(), []

    def visit(f, depth):
        if f in seen:
            return
        seen.add(f)
        order.append(f)
        if depth >= max_depth:
            return
        for _, t in sorted(by_src.get(f, [])):
            if t not in helpers:
                visit(t, depth + 1)

    visit(start, 0)
    return order
