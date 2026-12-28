"""Presentation layer for AI Finance Controller: navigation model, scoped CSS and small HTML components.

Nothing here touches the reconciliation logic. Every status shown is derived from st.session_state["out"] (the real engine output).
"""
from html import escape

import streamlit as st


def _ver(v):
    try:
        return tuple(int(x) for x in v.split(".")[:2])
    except Exception:
        return (0, 0)


# 'width="stretch"' replaced 'use_container_width' in recent Streamlit; pick whichever this install understands
SW = {"width": "stretch"} if _ver(getattr(st, "__version__", "0.0")) >= (1, 50) else {"use_container_width": True}

APP_NAME, APP_TAGLINE, APP_VERSION = "AI Finance Controller", "Intelligent Reconciliation Platform", "v1.0"

# (group, [(page_id, label, material icon, subtitle)])
NAV = [
    ("OVERVIEW", [("dashboard", "Dashboard", "space_dashboard", "Certification status, key metrics and exceptions at a glance")]),
    ("RECONCILIATION", [
        ("upload", "Data Upload", "upload_file", "Choose your files or a demo batch, then run the reconciliation"),
        ("reconciliation", "Reconciliation", "sync_alt", "What the AI agent proposed and what the verifier decided"),
        ("results", "Match Results", "fact_check", "Every payment, its bank entry and the outcome")]),
    ("INVESTIGATION", [
        ("exceptions", "Exceptions", "report", "Open exceptions with reasons and suggested journal entries"),
        ("explorer", "Transaction Explorer", "travel_explore", "Follow a single payment from Razorpay to the bank to the report")]),
    ("VALIDATION & REPORTING", [
        ("validation", "Validation Centre", "verified_user", "Independent checks written separately from the matching agent"),
        ("certification", "Certification", "workspace_premium", "The audit certificate and the hashes that seal this run"),
        ("audit", "Audit Log", "history", "Who did what, when and why: runs, rule changes, reviews and exports"),
        ("reports", "Reports", "description", "Run summary and downloads")]),
    ("SYSTEM", [
        ("about", "About & Architecture", "account_tree", "How the product works, and the code behind it"),
        ("settings", "Settings", "tune", "Matching rules applied the next time you run")]),
]
PAGES = {pid: dict(label=lab, icon=ic, sub=sub, group=g) for g, items in NAV for pid, lab, ic, sub in items}

CSS = """
<style>
:root{--bg:#0b1220;--panel:#0f1a2e;--panel2:#0a1020;--line:#1e2a44;--tx:#e2e8f0;--mut:#8da2c0;--blue:#38bdf8;--green:#22c55e;--amber:#f59e0b;--red:#ef4444}
/* ---- shell ---- */
.block-container{padding-top:1.1rem;padding-bottom:2.5rem;max-width:100%}
header[data-testid="stHeader"]{background:transparent}
footer{visibility:hidden}
section[data-testid="stSidebar"]{background:var(--panel2);border-right:1px solid var(--line)}
section[data-testid="stSidebar"][aria-expanded="true"]{min-width:272px;max-width:272px}
section[data-testid="stSidebar"] .block-container,section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"]{padding-top:.6rem}
/* ---- brand ---- */
.fc-brand{display:flex;align-items:center;gap:10px;padding:4px 6px 10px}
.fc-logo{width:34px;height:34px;border-radius:9px;background:linear-gradient(135deg,#0ea5e9,#22c55e);display:flex;align-items:center;justify-content:center;flex:none}
.fc-brand b{display:block;color:#fff;font-size:.95rem;letter-spacing:.01em;line-height:1.15}
.fc-brand span{display:block;color:var(--mut);font-size:.7rem;margin-top:2px}
.fc-div{height:1px;background:var(--line);margin:2px 0 10px}
/* ---- navigation (scoped to the keyed container) ---- */
.st-key-navmenu{gap:2px !important}
.st-key-navmenu button{background:transparent !important;border:0 !important;border-radius:8px !important;min-height:34px;padding:5px 10px !important;
  width:100%;justify-content:flex-start !important;color:#9fb0cc !important;box-shadow:none !important;transition:background .15s,color .15s}
.st-key-navmenu button>div,.st-key-navmenu button [data-testid="stMarkdownContainer"]{justify-content:flex-start !important;text-align:left;width:auto}
.st-key-navmenu button p{font-size:.86rem;font-weight:500;margin:0}
.st-key-navmenu button:hover{background:rgba(56,189,248,.09) !important;color:var(--tx) !important}
.st-key-navmenu button[kind="primary"],.st-key-navmenu button[data-testid="stBaseButton-primary"]{background:rgba(56,189,248,.14) !important;
  color:#fff !important;box-shadow:inset 3px 0 0 var(--blue) !important}
.st-key-navmenu [class*="st-key-grp_"] button{min-height:26px;margin-top:8px;padding:2px 8px !important;color:#64748b !important}
.st-key-navmenu [class*="st-key-grp_"] button p{font-size:.68rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase}
.st-key-navmenu [class*="st-key-grp_"] button:hover{background:transparent !important;color:#cbd5e1 !important}
/* ---- sidebar status ---- */
.st-key-sbstatus{position:sticky;bottom:0;background:var(--panel2);border-top:1px solid var(--line);padding:10px 4px 2px;margin-top:14px}
.fc-st{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:.76rem;padding:3px 4px;color:var(--mut)}
.fc-st b{color:var(--tx);font-weight:600;display:flex;align-items:center;gap:6px;text-align:right}
.fc-dot{width:7px;height:7px;border-radius:50%;background:var(--c,#64748b);flex:none}
.fc-ver{color:#475569;font-size:.68rem;padding:6px 4px 0}
/* ---- workspace header ---- */
.ws-head{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;border-bottom:1px solid var(--line);padding:2px 0 12px;margin-bottom:14px}
.ws-crumb{font-size:.74rem;color:var(--mut);margin-bottom:3px}.ws-crumb i{font-style:normal;margin:0 6px;color:#334155}.ws-crumb b{color:#cbd5e1;font-weight:600}
.ws-title{font-size:1.55rem;font-weight:700;color:#fff;line-height:1.15;margin:0}
.ws-sub{color:var(--mut);font-size:.88rem;margin-top:3px}
.ws-chips{display:flex;gap:8px;flex-wrap:wrap}
.chip{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);background:var(--panel);border-radius:999px;padding:4px 11px;font-size:.74rem;color:var(--tx);white-space:nowrap}
.chip .fc-dot{background:var(--c)}
.chip.t-green{border-color:rgba(34,197,94,.45)}.chip.t-amber{border-color:rgba(245,158,11,.5)}.chip.t-red{border-color:rgba(239,68,68,.5)}
/* ---- cards ---- */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:10px;margin:2px 0 14px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 14px;transition:border-color .15s,transform .15s}
.kpi:hover{border-color:#2f4a78;transform:translateY(-1px)}
.kpi .l{font-size:.68rem;letter-spacing:.09em;text-transform:uppercase;color:var(--mut);font-weight:600}
.kpi .v{font-size:1.4rem;font-weight:700;color:#fff;margin-top:2px;line-height:1.2}
.kpi .s{font-size:.72rem;color:var(--mut);margin-top:2px}
.kpi.t-green .v{color:#86efac}.kpi.t-amber .v{color:#fcd34d}.kpi.t-red .v{color:#fca5a5}.kpi.t-blue .v{color:#7dd3fc}
.banner{display:flex;gap:14px;align-items:flex-start;border:1px solid var(--line);border-left:4px solid var(--c);background:var(--panel);border-radius:10px;padding:12px 16px;margin-bottom:12px}
.banner .ic{width:30px;height:30px;border-radius:8px;background:color-mix(in srgb,var(--c) 18%,transparent);color:var(--c);display:flex;align-items:center;justify-content:center;flex:none;font-weight:800}
.banner b{color:#fff;font-size:.95rem}.banner p{margin:3px 0 0;color:#b6c3d9;font-size:.85rem;line-height:1.45}
.banner.exc{background:linear-gradient(90deg,rgba(245,158,11,.10),var(--panel) 60%)}
.stat-row{display:flex;gap:18px;flex-wrap:wrap;margin-top:8px}.stat-row span{font-size:.78rem;color:var(--mut)}.stat-row b{color:#fff;font-size:.95rem;display:block}
.empty{border:1px dashed #2a3b5c;border-radius:14px;padding:38px 20px;text-align:center;background:var(--panel);max-width:640px;margin:26px auto 10px}
.empty h3{color:#fff;margin:12px 0 4px;font-size:1.15rem}.empty p{color:var(--mut);font-size:.9rem;margin:0 auto;max-width:430px;line-height:1.5}
.filechip{display:flex;align-items:center;gap:8px;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:.8rem;color:var(--tx);margin-bottom:6px}
.filechip small{color:var(--mut)}
.rules{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px}
/* ---- widgets ---- */
div[data-testid="stVerticalBlockBorderWrapper"]{border-color:var(--line) !important;background:rgba(15,26,46,.55);border-radius:12px}
div[data-testid="stTabs"] button[role="tab"]{font-size:.86rem}
div[data-testid="stExpander"]{border-color:var(--line) !important;border-radius:10px;background:rgba(15,26,46,.45)}
div[data-testid="stDataFrame"]{border:1px solid var(--line);border-radius:10px;overflow:hidden}
div.stButton>button[kind="primary"],div.stButton>button[data-testid="stBaseButton-primary"]{transition:filter .15s,transform .15s}
div.stButton>button:hover{filter:brightness(1.08)}
@media(max-width:900px){.ws-head{align-items:flex-start}.kpis{grid-template-columns:repeat(2,1fr)}}
</style>
"""

LOGO = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#06101f" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M4 7h11M4 7l3-3M4 7l3 3"/><path d="M20 17H9M20 17l-3-3M20 17l-3 3"/></svg>')
EMPTY_ART = ('<svg width="64" height="64" viewBox="0 0 64 64" fill="none"><rect x="6" y="14" width="22" height="36" rx="5" stroke="#38bdf8" stroke-width="2.5"/>'
             '<rect x="36" y="14" width="22" height="36" rx="5" stroke="#22c55e" stroke-width="2.5"/><path d="M28 32h8" stroke="#f59e0b" stroke-width="2.5" stroke-dasharray="3 3"/>'
             '<path d="M12 24h10M12 31h10M12 38h6M42 24h10M42 31h10M42 38h6" stroke="#475569" stroke-width="2.2" stroke-linecap="round"/></svg>')

TONE = {"green": "#22c55e", "amber": "#f59e0b", "red": "#ef4444", "blue": "#38bdf8", "grey": "#64748b"}


def e(x):
    return escape(str(x))


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def chip(text, tone="grey"):
    return f'<span class="chip t-{tone}" style="--c:{TONE[tone]}"><span class="fc-dot"></span>{e(text)}</span>'


def cert_view(out, open_exc):
    """(label, tone, text) for the certification state, using the same rules as before."""
    status, reasons = out["status"], out["reasons"]
    if status == "AUTO-CERTIFIED" and open_exc > 0:
        return ("CERTIFIED WITH OPEN EXCEPTIONS", "green",
                "All required certification checks passed. The exceptions are listed and explained, not resolved.")
    if status == "AUTO-CERTIFIED":
        return "CERTIFIED", "green", "All required certification checks passed and there are no open exceptions."
    if status == "UNVERIFIED":
        return "UNVERIFIED", "amber", "Evidence is insufficient: " + "; ".join(reasons)
    return "BLOCKED", "red", "A critical check failed: " + "; ".join(reasons)


def cert_short(label):
    return "Certified" if label.startswith("CERTIFIED") else label.capitalize()


def header(page_id, out=None, flash=None):
    meta = PAGES[page_id]
    crumb = f'Workspace<i>/</i>{e(meta["group"].title())}<i>/</i><b>{e(meta["label"])}</b>'
    chips = ""
    if out:
        n_exc = int((out["res"]["status"] == "exception").sum())
        label, tone, _ = cert_view(out, n_exc)
        chips = chip(cert_short(label), tone) + (chip(f"{n_exc:,} open exceptions", "amber") if n_exc else "") + chip("Last run " + out["ran_at"][-8:], "grey")
    else:
        chips = chip("No data loaded", "grey")
    st.markdown(f'<div class="ws-head"><div><div class="ws-crumb">{crumb}</div><div class="ws-title">{e(meta["label"])}</div>'
                f'<div class="ws-sub">{e(meta["sub"])}</div></div><div class="ws-chips">{chips}</div></div>', unsafe_allow_html=True)
    if flash:
        st.success(flash)


def kpis(items):
    """items: [(label, value, sub, tone)]"""
    cards = "".join(f'<div class="kpi t-{t}"><div class="l">{e(l)}</div><div class="v">{e(v)}</div>' + (f'<div class="s">{e(s)}</div>' if s else "") + "</div>"
                    for l, v, s, t in items)
    st.markdown(f'<div class="kpis">{cards}</div>', unsafe_allow_html=True)


def banner(title, text, tone, icon="i", extra="", cls=""):
    st.markdown(f'<div class="banner {cls}" style="--c:{TONE[tone]}"><div class="ic">{icon}</div><div><b>{e(title)}</b><p>{e(text)}</p>{extra}</div></div>',
                unsafe_allow_html=True)


def empty_state(title, text):
    st.markdown(f'<div class="empty">{EMPTY_ART}<h3>{e(title)}</h3><p>{e(text)}</p></div>', unsafe_allow_html=True)


def sidebar_status(out, sources, audit_line=None):
    """Bottom status block. Every value comes from the stored run; nothing is simulated."""
    if out:
        n_exc = int((out["res"]["status"] == "exception").sum())
        label, tone, _ = cert_view(out, n_exc)
        eng = ("Run complete", "green")
        data = (f'{len(out["pay"]):,} payments, {len(out["bank"]):,} bank rows', "blue")
        val = (cert_short(label), tone)
        extra = f'<div class="fc-st"><span>Last run</span><b>{e(out["ran_at"])}</b></div>'
    else:
        eng, data, val, extra = ("Idle: no run yet", "grey"), ("No dataset loaded", "grey"), ("Not validated", "grey"), ""
        if sources:
            data = (f"{sources} ready to run", "amber")
    rows = "".join(f'<div class="fc-st"><span>{k}</span><b><span class="fc-dot" style="--c:{TONE[t]}"></span>{e(v)}</b></div>' for k, (v, t) in
                   [("Engine", eng), ("Dataset", data), ("Validation", val)] + ([("Audit log", audit_line)] if audit_line else []))
    st.markdown(f'{rows}{extra}<div class="fc-ver">{e(APP_NAME)} {e(APP_VERSION)}</div>', unsafe_allow_html=True)


def render_sidebar(page, out, sources, go, audit_line=None):
    """Brand, grouped navigation (collapsible groups, active highlight) and the status block."""
    ss = st.session_state
    closed = ss.setdefault("nav_closed", [])

    def toggle(g):
        (closed.remove if g in closed else closed.append)(g)
    with st.sidebar:
        st.markdown(f'<div class="fc-brand"><div class="fc-logo">{LOGO}</div><div><b>{e(APP_NAME)}</b><span>{e(APP_TAGLINE)}</span></div></div>'
                    '<div class="fc-div"></div>', unsafe_allow_html=True)
        with st.container(key="navmenu"):
            for gi, (group, items) in enumerate(NAV):
                active_here = any(pid == page for pid, *_ in items)
                is_open = active_here or group not in closed
                st.button(group, key=f"grp_{gi}", on_click=toggle, args=(group,),
                          icon=":material/expand_more:" if is_open else ":material/chevron_right:", **SW)
                if is_open:
                    for pid, label, icon, _ in items:
                        st.button(label, key=f"nav_{pid}", on_click=go, args=(pid,), icon=f":material/{icon}:",
                                  type="primary" if pid == page else "secondary", **SW)
        with st.container(key="sbstatus"):
            sidebar_status(out, sources, audit_line)
