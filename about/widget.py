"""Self-contained interactive graph (SVG + vanilla JavaScript, no CDN, works offline).

Features: draggable nodes, zoom/pan, search, category filters, node and edge selection with
connection highlighting, detail panel, hover tooltips, reset, fullscreen, animated flow
particles and an animated path overlay. Graph data comes from about.graphs.
"""
import json

CORE_JS = r"""
(function (root) {
  function norm(s) { return (s === undefined || s === null ? '' : String(s)).toLowerCase(); }
  function buildIndex(nodes, edges) {
    const byId = {}, nb = {}, ed = {};
    nodes.forEach(n => { byId[n.id] = n; nb[n.id] = new Set(); ed[n.id] = []; });
    edges.forEach((e, i) => {
      if (!byId[e.source] || !byId[e.target]) return;
      nb[e.source].add(e.target); nb[e.target].add(e.source);
      ed[e.source].push(i); ed[e.target].push(i);
    });
    return { byId, nb, ed };
  }
  function matches(n, q) {
    const terms = norm(q).split(/[\s,]+/).filter(Boolean);
    if (!terms.length) return false;
    const hay = [n.label, n.id, n.file, n.func, n.kind, n.category].map(norm).join(' ');
    return terms.some(t => hay.indexOf(t) >= 0);
  }
  function initPositions(nodes, w, h) {
    const cats = {}; nodes.forEach(n => { cats[n.category] = (cats[n.category] || 0) + 1; });
    const names = Object.keys(cats), R = Math.min(w, h) * 0.32, seen = {};
    nodes.forEach((n, i) => {
      if (n.fixed) return;
      const ci = names.indexOf(n.category), a = (ci / Math.max(names.length, 1)) * 2 * Math.PI;
      seen[n.category] = (seen[n.category] || 0) + 1;
      const k = seen[n.category], b = k * 2.399963;
      n.x = w / 2 + Math.cos(a) * R + Math.cos(b) * 18 * Math.sqrt(k);
      n.y = h / 2 + Math.sin(a) * R + Math.sin(b) * 18 * Math.sqrt(k);
      n.vx = 0; n.vy = 0;
    });
  }
  function step(nodes, edges, idx, w, h, alpha) {
    const n = nodes.length;
    for (let i = 0; i < n; i++) {
      const a = nodes[i]; if (a.hidden) continue;
      for (let j = i + 1; j < n; j++) {
        const b = nodes[j]; if (b.hidden) continue;
        let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 < 1) { dx = (i % 7) - 3 + 0.5; dy = (j % 5) - 2 + 0.5; d2 = dx * dx + dy * dy; }
        const d = Math.sqrt(d2), f = 2600 / d2 * alpha, fx = dx / d * f, fy = dy / d * f;
        a.vx += fx; a.vy += fy; b.vx -= fx; b.vy -= fy;
      }
    }
    edges.forEach(e => {
      const a = idx.byId[e.source], b = idx.byId[e.target];
      if (!a || !b || a.hidden || b.hidden) return;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
      const k = e.kind === 'contains' ? 0.10 : 0.035, f = (d - (e.len || 90)) * k * alpha;
      a.vx += dx / d * f; a.vy += dy / d * f; b.vx -= dx / d * f; b.vy -= dy / d * f;
    });
    nodes.forEach(m => {
      if (m.hidden) return;
      m.vx += (w / 2 - m.x) * 0.012 * alpha; m.vy += (h / 2 - m.y) * 0.012 * alpha;
      if (m.fx !== null && m.fx !== undefined) { m.x = m.fx; m.y = m.fy; m.vx = 0; m.vy = 0; return; }
      m.vx *= 0.62; m.vy *= 0.62; m.x += m.vx; m.y += m.vy;
    });
  }
  root.ReconCore = { buildIndex, matches, initPositions, step };
  if (typeof module !== 'undefined') module.exports = root.ReconCore;
})(typeof window !== 'undefined' ? window : globalThis);
"""

UI_JS = r"""
(function () {
  const G = __DATA__;
  const NS = 'http://www.w3.org/2000/svg';
  const $ = id => document.getElementById(id);
  const esc = s => String(s === undefined || s === null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const nodes = G.nodes, edges = G.edges, mode = G.mode;
  const idx = ReconCore.buildIndex(nodes, edges);
  const svg = $('svg'), vp = $('vp'), gE = $('gE'), gP = $('gP'), gPath = $('gPath'), gN = $('gN'), tip = $('tip');
  let W = 900, H = 600, tf = { k: 1, x: 0, y: 0 }, alpha = 1, selected = null, selEdge = null, query = '';
  const active = new Set(G.categories.map(c => c.name));
  const els = { nodes: {}, edges: [], hits: [], parts: [] };
  const colorOf = n => n.color || (G.catColors[n.category] || '#64748b');
  const EDGE_COL = { call: '#94a3b8', import: '#60a5fa', contains: '#334155', read: '#38bdf8', write: '#22c55e',
                     upload: '#38bdf8', download: '#22c55e', reference: '#64748b', flow: '#38bdf8' };
  const edgeColor = e => e.color || EDGE_COL[e.kind] || '#64748b';
  const mk = (tag, attrs, parent) => { const el = document.createElementNS(NS, tag);
    for (const k in attrs) el.setAttribute(k, attrs[k]); if (parent) parent.appendChild(el); return el; };

  function size() { const r = svg.getBoundingClientRect(); W = r.width || 900; H = r.height || 600; }
  size();
  nodes.forEach(n => { n.hidden = false; n.fx = null; n.fy = null; n.vx = 0; n.vy = 0;
    if (mode === 'flow') { n.fixed = true; n.ox = n.x; n.oy = n.y; } });
  if (mode !== 'flow') ReconCore.initPositions(nodes, W, H);

  const defs = mk('defs', {}, svg);
  const colors = new Set(edges.map(edgeColor)); colors.add('#e2e8f0');
  colors.forEach(c => { const m = mk('marker', { id: 'a' + c.slice(1), viewBox: '0 0 10 10', refX: 9, refY: 5,
      markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse' }, defs);
    mk('path', { d: 'M0,0 L10,5 L0,10 z', fill: c }, m); });
  const glow = mk('filter', { id: 'glow', x: '-50%', y: '-50%', width: '200%', height: '200%' }, defs);
  mk('feGaussianBlur', { stdDeviation: 3, result: 'b' }, glow);
  const mg = mk('feMerge', {}, glow); mk('feMergeNode', { in: 'b' }, mg); mk('feMergeNode', { in: 'SourceGraphic' }, mg);

  edges.forEach((e, i) => {
    const c = edgeColor(e), dash = (e.kind === 'import' || e.kind === 'reference') ? '5 4' : '';
    const l = mk('line', { class: 'edge', stroke: c, 'stroke-width': e.kind === 'contains' ? 0.8 : (mode === 'flow' ? 2 : 1.4),
      'marker-end': e.kind === 'contains' ? '' : 'url(#a' + c.slice(1) + ')', 'stroke-dasharray': dash }, gE);
    const h = mk('line', { class: 'hit', stroke: 'transparent', 'stroke-width': 10 }, gE);
    h.addEventListener('click', ev => { ev.stopPropagation(); selectEdge(i); });
    h.addEventListener('mousemove', ev => showTip(ev, e.explain || e.kind));
    h.addEventListener('mouseleave', hideTip);
    els.edges.push(l); els.hits.push(h);
    if (e.flow) { for (let k = 0; k < 3; k++) { const p = mk('circle', { r: mode === 'flow' ? 3.4 : 2.6, fill: c, class: 'part' }, gP);
      els.parts.push({ el: p, e: i, off: k / 3 + (i % 5) * 0.07 }); } }
  });

  nodes.forEach(n => {
    const g = mk('g', { class: 'node', 'data-id': n.id }, gN), col = colorOf(n);
    if (n.shape === 'box') {
      mk('rect', { x: -n.w / 2, y: -n.h / 2, width: n.w, height: n.h, rx: 10, fill: '#0f1b33', stroke: col, 'stroke-width': 2 }, g);
      const words = n.label.split(' '), lines = []; let cur = '';
      words.forEach(w => { if ((cur + ' ' + w).trim().length > Math.floor(n.w / 7.2)) { lines.push(cur); cur = w; } else cur = (cur + ' ' + w).trim(); });
      lines.push(cur);
      lines.slice(0, 3).forEach((t, i) => { const tx = mk('text', { y: (i - (Math.min(lines.length, 3) - 1) / 2) * 13 + 4, 'text-anchor': 'middle', class: 'lbl' }, g); tx.textContent = t; });
    } else {
      let shape;
      if (n.kind === 'data') shape = mk('rect', { x: -n.r, y: -n.r, width: n.r * 2, height: n.r * 2, rx: 3, transform: 'rotate(45)', fill: col, 'fill-opacity': .85, stroke: '#e2e8f0', 'stroke-width': .8 }, g);
      else if (n.kind === 'file') shape = mk('rect', { x: -n.r, y: -n.r * .75, width: n.r * 2, height: n.r * 1.5, rx: 5, fill: col, 'fill-opacity': .9, stroke: '#e2e8f0', 'stroke-width': 1.2 }, g);
      else shape = mk('circle', { r: n.r, fill: col, 'fill-opacity': .85, stroke: '#0b1220', 'stroke-width': 1.2 }, g);
      const tx = mk('text', { y: n.r + 12, 'text-anchor': 'middle', class: 'lbl small' }, g); tx.textContent = n.label;
      n._lbl = tx;
    }
    g.addEventListener('pointerdown', ev => startDrag(ev, n));
    g.addEventListener('mousemove', ev => showTip(ev, n.tip || n.label));
    g.addEventListener('mouseleave', hideTip);
    els.nodes[n.id] = g;
  });

  function endpoint(n, ox, oy) {
    const dx = ox - n.x, dy = oy - n.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
    if (n.shape === 'box') { const s = Math.min((n.w / 2) / Math.abs(dx || 1e-6), (n.h / 2) / Math.abs(dy || 1e-6)); return [n.x + dx * Math.min(s, 1), n.y + dy * Math.min(s, 1)]; }
    const r = (n.kind === 'data' ? n.r * 1.2 : n.r) + 1.5; return [n.x + dx / d * r, n.y + dy / d * r];
  }
  function place() {
    nodes.forEach(n => { els.nodes[n.id].setAttribute('transform', `translate(${n.x},${n.y})`);
      els.nodes[n.id].style.display = n.hidden ? 'none' : ''; });
    edges.forEach((e, i) => {
      const a = idx.byId[e.source], b = idx.byId[e.target], l = els.edges[i], h = els.hits[i];
      if (!a || !b || a.hidden || b.hidden) { l.style.display = 'none'; h.style.display = 'none'; return; }
      l.style.display = ''; h.style.display = '';
      const p1 = endpoint(a, b.x, b.y), p2 = endpoint(b, a.x, a.y);
      [l, h].forEach(x => { x.setAttribute('x1', p1[0]); x.setAttribute('y1', p1[1]); x.setAttribute('x2', p2[0]); x.setAttribute('y2', p2[1]); });
      e._p = [p1, p2];
    });
  }
  function applyTf() { vp.setAttribute('transform', `translate(${tf.x},${tf.y}) scale(${tf.k})`);
    nodes.forEach(n => { if (n._lbl) n._lbl.style.display = (tf.k > 1.15 || n.kind !== 'function' || labelOn(n)) ? '' : 'none'; }); }
  function labelOn(n) { return n.id === selected || (focus && focus.nodes.has(n.id)); }

  let focus = null;
  function computeFocus() {
    focus = null;
    if (selected) { const s = new Set([selected]); idx.nb[selected].forEach(x => s.add(x)); focus = { nodes: s, edges: new Set(idx.ed[selected]) }; }
    else if (selEdge !== null) { const e = edges[selEdge]; focus = { nodes: new Set([e.source, e.target]), edges: new Set([selEdge]) }; }
    else if (query.trim()) { const s = new Set(nodes.filter(n => !n.hidden && ReconCore.matches(n, query)).map(n => n.id));
      const es = new Set(); edges.forEach((e, i) => { if (s.has(e.source) && s.has(e.target)) es.add(i); }); focus = { nodes: s, edges: es, search: true }; }
  }
  function restyle() {
    computeFocus();
    nodes.forEach(n => { const g = els.nodes[n.id]; const on = !focus || focus.nodes.has(n.id);
      g.style.opacity = on ? 1 : 0.13; g.classList.toggle('sel', n.id === selected);
      g.classList.toggle('onpath', !!(G.path && G.path.indexOf(n.id) >= 0)); });
    edges.forEach((e, i) => { const on = !focus || focus.edges.has(i);
      els.edges[i].style.opacity = on ? (e.kind === 'contains' ? 0.5 : 0.95) : 0.06;
      els.edges[i].setAttribute('stroke-width', (focus && focus.edges.has(i)) ? (mode === 'flow' ? 3 : 2.4) : (e.kind === 'contains' ? 0.8 : (mode === 'flow' ? 2 : 1.4))); });
    applyTf();
  }

  function panel(html) { $('panel').innerHTML = html; $('panel').querySelectorAll('[data-go]').forEach(a => a.addEventListener('click', () => selectNode(a.getAttribute('data-go')))); }
  function rows(list) { return '<table>' + list.map(r => `<tr><th>${esc(r[0])}</th><td>${esc(r[1])}</td></tr>`).join('') + '</table>'; }
  function selectNode(id) {
    selected = id; selEdge = null; const n = idx.byId[id]; if (!n) return;
    const out = [], inc = [];
    edges.forEach((e, i) => { if (e.source === id && idx.byId[e.target]) out.push([i, e.target, e]); if (e.target === id && idx.byId[e.source]) inc.push([i, e.source, e]); });
    const li = (arr, dir) => arr.length ? arr.map(a => `<li><a data-go="${esc(a[1])}">${esc(idx.byId[a[1]].label)}</a> <span class="k">${esc(a[2].kind)}</span></li>`).join('') : '<li class="k">none</li>';
    panel(`<h3>${esc(n.label)}</h3><span class="badge" style="background:${colorOf(n)}">${esc(n.category)} · ${esc(n.kind)}</span>` +
      (n.verified === false ? ' <span class="badge" style="background:#ef4444">not found in repo</span>' : '') +
      rows(n.details || []) + `<h4>Sends to (${out.length})</h4><ul>${li(out)}</ul><h4>Receives from (${inc.length})</h4><ul>${li(inc)}</ul>`);
    restyle();
  }
  function selectEdge(i) {
    selEdge = i; selected = null; const e = edges[i];
    panel(`<h3>Connection</h3><span class="badge" style="background:${edgeColor(e)}">${esc(e.kind)}</span>` +
      rows([['From', idx.byId[e.source].label], ['To', idx.byId[e.target].label], ['Explanation', e.explain || e.kind]]));
    restyle();
  }
  function clearSel() { selected = null; selEdge = null; panel(G.intro); restyle(); }

  function showTip(ev, t) { const r = $('stage').getBoundingClientRect(); tip.textContent = t; tip.style.display = 'block';
    tip.style.left = Math.min(ev.clientX - r.left + 14, r.width - 220) + 'px'; tip.style.top = (ev.clientY - r.top + 14) + 'px'; }
  function hideTip() { tip.style.display = 'none'; }
  function toGraph(ev) { const r = svg.getBoundingClientRect(); return [(ev.clientX - r.left - tf.x) / tf.k, (ev.clientY - r.top - tf.y) / tf.k]; }

  let drag = null, pan = null;
  function startDrag(ev, n) { ev.stopPropagation(); drag = { n, sx: ev.clientX, sy: ev.clientY, moved: false };
    try { svg.setPointerCapture(ev.pointerId); } catch (e) {} }
  svg.addEventListener('pointerdown', ev => { if (!drag) pan = { sx: ev.clientX, sy: ev.clientY, tx: tf.x, ty: tf.y, moved: false }; });
  svg.addEventListener('pointermove', ev => {
    if (drag) { if (Math.abs(ev.clientX - drag.sx) + Math.abs(ev.clientY - drag.sy) > 4) drag.moved = true;
      if (drag.moved) { const p = toGraph(ev); drag.n.x = p[0]; drag.n.y = p[1]; drag.n.fx = p[0]; drag.n.fy = p[1]; alpha = Math.max(alpha, 0.5); place(); } }
    else if (pan) { const dx = ev.clientX - pan.sx, dy = ev.clientY - pan.sy; if (Math.abs(dx) + Math.abs(dy) > 3) pan.moved = true;
      tf.x = pan.tx + dx; tf.y = pan.ty + dy; applyTf(); } });
  svg.addEventListener('pointerup', () => {
    if (drag) { if (!drag.moved) selectNode(drag.n.id); else if (mode !== 'flow') { drag.n.fx = null; drag.n.fy = null; } drag = null; }
    else if (pan) { if (!pan.moved) clearSel(); pan = null; } });
  svg.addEventListener('wheel', ev => { ev.preventDefault(); const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
    zoomAt(mx, my, ev.deltaY < 0 ? 1.15 : 1 / 1.15); }, { passive: false });
  function zoomAt(mx, my, f) { const k = Math.max(0.25, Math.min(4, tf.k * f)), r = k / tf.k; tf.x = mx - (mx - tf.x) * r; tf.y = my - (my - tf.y) * r; tf.k = k; applyTf(); }
  function fit() { const v = nodes.filter(n => !n.hidden); if (!v.length) return; size();
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    v.forEach(n => { const w = n.shape === 'box' ? n.w / 2 : n.r + 24, h = n.shape === 'box' ? n.h / 2 : n.r + 24;
      x0 = Math.min(x0, n.x - w); x1 = Math.max(x1, n.x + w); y0 = Math.min(y0, n.y - h); y1 = Math.max(y1, n.y + h + 8); });
    const k = Math.max(0.25, Math.min(1.6, Math.min(W / (x1 - x0 + 40), H / (y1 - y0 + 40))));
    tf.k = k; tf.x = (W - (x1 - x0) * k) / 2 - x0 * k; tf.y = (H - (y1 - y0) * k) / 2 - y0 * k; applyTf(); }

  // chips (category filters)
  const chips = $('chips');
  G.categories.forEach(c => { const b = document.createElement('button'); b.className = 'chip on'; b.style.borderColor = c.color; b.textContent = c.name;
    b.addEventListener('click', () => { if (active.has(c.name)) active.delete(c.name); else active.add(c.name);
      b.classList.toggle('on', active.has(c.name)); nodes.forEach(n => { n.hidden = !active.has(n.category); }); alpha = 0.8; place(); restyle(); });
    chips.appendChild(b); });
  $('legend').innerHTML = G.legend.map(l => `<span><i style="background:${l.color}"></i>${esc(l.label)}</span>`).join('');
  $('q').addEventListener('input', ev => { query = ev.target.value; selected = null; selEdge = null; restyle(); });
  $('q').addEventListener('keydown', ev => { if (ev.key === 'Enter') { const m = nodes.find(n => !n.hidden && ReconCore.matches(n, query)); if (m) { selectNode(m.id); } } });
  $('zin').addEventListener('click', () => zoomAt(W / 2, H / 2, 1.25));
  $('zout').addEventListener('click', () => zoomAt(W / 2, H / 2, 0.8));
  $('fit').addEventListener('click', fit);
  $('reset').addEventListener('click', () => { query = ''; $('q').value = ''; active.clear(); G.categories.forEach(c => active.add(c.name));
    chips.querySelectorAll('.chip').forEach(b => b.classList.add('on')); nodes.forEach(n => { n.hidden = false; n.fx = null; n.fy = null;
      if (mode === 'flow') { n.x = n.ox; n.y = n.oy; } }); if (mode !== 'flow') { ReconCore.initPositions(nodes, W, H); alpha = 1; }
    selected = null; selEdge = null; panel(G.intro); place(); restyle(); setTimeout(fit, mode === 'flow' ? 0 : 900); });
  $('fs').addEventListener('click', () => { const w = $('wrap'); try { if (document.fullscreenElement) document.exitFullscreen(); else if (w.requestFullscreen) w.requestFullscreen(); } catch (e) {} });
  document.addEventListener('fullscreenchange', () => { setTimeout(() => { size(); fit(); }, 150); });
  window.addEventListener('resize', () => { size(); });

  // path overlay: highlights the processing path of one payment (or the real call order in code mode)
  const pathNodes = (G.path || []).filter(id => idx.byId[id]);
  let pathLine = null, pulse = null, t0 = performance.now();
  if (pathNodes.length > 1) {
    pathLine = mk('polyline', { class: 'pathline', fill: 'none', stroke: '#e2e8f0', 'stroke-width': 3, 'stroke-linecap': 'round', filter: 'url(#glow)' }, gPath);
    pulse = mk('circle', { r: 6, fill: '#ffffff', filter: 'url(#glow)' }, gPath);
    $('replay').style.display = ''; $('replay').addEventListener('click', () => { t0 = performance.now(); });
    $('pathlabel').textContent = G.pathLabel || ''; $('pathlabel').style.display = '';
  }
  function pathPoints() { const pts = []; pathNodes.forEach((id, i) => { const n = idx.byId[id]; if (!n.hidden) pts.push([n.x, n.y, id]); }); return pts; }
  function animate(ts) {
    if (mode !== 'flow' && alpha > 0.015) { for (let i = 0; i < 2; i++) ReconCore.step(nodes, edges, idx, W, H, alpha); alpha *= 0.986; place(); }
    els.parts.forEach(p => { const e = edges[p.e], l = els.edges[p.e]; if (!e._p || l.style.display === 'none') { p.el.style.display = 'none'; return; }
      p.el.style.display = ''; const t = ((ts / 1000) * 0.22 + p.off) % 1, a = e._p[0], b = e._p[1];
      p.el.setAttribute('cx', a[0] + (b[0] - a[0]) * t); p.el.setAttribute('cy', a[1] + (b[1] - a[1]) * t); p.el.style.opacity = l.style.opacity || 1; });
    if (pathLine) { const pts = pathPoints(); pathLine.setAttribute('points', pts.map(p => p[0] + ',' + p[1]).join(' '));
      if (pts.length > 1) { const per = 1800, total = per * (pts.length - 1), tt = Math.max(0, (ts - t0) % (total + 1500)), prog = Math.min(tt / total, 1) * (pts.length - 1);
        const i = Math.max(0, Math.min(Math.floor(prog), pts.length - 2)), f = Math.max(0, prog - i);
        pulse.setAttribute('cx', pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f); pulse.setAttribute('cy', pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f);
        pts.forEach((p, k) => els.nodes[p[2]].classList.toggle('lit', k <= prog + 0.05 && tt < total + 1200)); } }
    requestAnimationFrame(animate);
  }
  panel(G.intro); place(); restyle();
  if (mode === 'flow') { fit(); } else { for (let i = 0; i < 160; i++) { ReconCore.step(nodes, edges, idx, W, H, Math.max(0.05, 1 - i / 200)); } alpha = 0.3; place(); fit(); }
  requestAnimationFrame(animate);
  window.__recon = { selectNode, selectEdge, fit, nodes, edges, restyle, state: () => ({ selected, selEdge, query, active: [...active] }) };
})();
"""

TEMPLATE = r"""<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box} html,body{margin:0;background:#0b1220;color:#e2e8f0;font-family:Segoe UI,Arial,sans-serif;font-size:13px}
#wrap{height:__HEIGHT__px;display:flex;flex-direction:column;background:#0b1220;border:1px solid #1e2a44;border-radius:12px;overflow:hidden}
#bar{display:flex;gap:6px;align-items:center;padding:8px 10px;background:#0f1b33;border-bottom:1px solid #1e2a44;flex-wrap:wrap}
#q{background:#0b1220;border:1px solid #2a3b5e;color:#e2e8f0;border-radius:8px;padding:6px 10px;width:230px;outline:none}
#q:focus{border-color:#38bdf8}
button{background:#13213d;color:#e2e8f0;border:1px solid #2a3b5e;border-radius:8px;padding:5px 10px;cursor:pointer}
button:hover{border-color:#38bdf8;background:#17294d}
.chip{border-width:2px;opacity:.45}.chip.on{opacity:1}
#main{flex:1;display:flex;min-height:0}
#stage{flex:1;position:relative;min-width:0;background:radial-gradient(circle at 30% 20%,#12203d 0,#0b1220 70%)}
#svg{width:100%;height:100%;display:block;cursor:grab;touch-action:none}
#panel{width:310px;border-left:1px solid #1e2a44;background:#0f1b33;overflow:auto;padding:12px}
#panel h3{margin:0 0 6px;font-size:15px;color:#fff} #panel h4{margin:12px 0 4px;color:#7dd3fc;font-size:12px;text-transform:uppercase;letter-spacing:.05em}
#panel table{width:100%;border-collapse:collapse;margin-top:8px} #panel th{text-align:left;color:#94a3b8;font-weight:600;padding:4px 6px 4px 0;vertical-align:top;width:34%}
#panel td{padding:4px 0;color:#e2e8f0;word-break:break-word} #panel ul{margin:0;padding-left:16px} #panel li{margin:2px 0}
#panel a{color:#7dd3fc;cursor:pointer;text-decoration:underline} .k{color:#64748b;font-size:11px} .hint{color:#94a3b8;line-height:1.5}
.badge{display:inline-block;color:#06101f;font-weight:700;border-radius:20px;padding:2px 9px;font-size:11px}
.lbl{fill:#e2e8f0;font-size:11px;pointer-events:none} .lbl.small{font-size:10px;fill:#cbd5e1}
.node{cursor:pointer} .node.sel rect,.node.sel circle{stroke:#fff!important;stroke-width:3!important}
.node.onpath rect,.node.onpath circle{stroke:#e2e8f0!important;stroke-width:3!important;filter:url(#glow)}
.node.lit rect,.node.lit circle{stroke:#facc15!important}
.edge{pointer-events:none} .hit{cursor:pointer} .pathline{stroke-dasharray:6 6;animation:dash 1.2s linear infinite}
@keyframes dash{to{stroke-dashoffset:-24}}
#legend{pointer-events:none;position:absolute;left:10px;bottom:8px;display:flex;gap:12px;background:#0f1b33cc;border:1px solid #1e2a44;border-radius:8px;padding:5px 10px;flex-wrap:wrap}
#legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px}
#tip{position:absolute;display:none;background:#020617;border:1px solid #38bdf8;border-radius:6px;padding:5px 8px;max-width:260px;pointer-events:none;z-index:5}
#pathlabel{position:absolute;right:10px;top:8px;background:#0f1b33cc;border:1px solid #e2e8f0;border-radius:8px;padding:4px 10px;display:none}
</style></head><body><div id="wrap">
<div id="bar"><input id="q" placeholder="Search file, function or node..."><button id="zin">+</button><button id="zout">-</button>
<button id="fit">Fit</button><button id="reset">Reset</button><button id="fs">Fullscreen</button><button id="replay" style="display:none">Replay path</button><span id="chips"></span></div>
<div id="main"><div id="stage"><svg id="svg"><g id="vp"><g id="gE"></g><g id="gP"></g><g id="gPath"></g><g id="gN"></g></g></svg>
<div id="legend"></div><div id="tip"></div><div id="pathlabel"></div></div><div id="panel"></div></div></div>
<script>__CORE__</script><script>__UI__</script></body></html>"""


def build_html(graph, mode="force", height=700, path=None, path_label="", intro=None):
    """graph: dict from about.graphs (nodes, edges, categories, legend). mode: 'flow' or 'force'."""
    data = dict(graph)
    data["mode"] = mode
    data["path"] = path or []
    data["pathLabel"] = path_label
    data["catColors"] = {c["name"]: c["color"] for c in graph["categories"]}
    data["intro"] = intro or ("<h3>Inspect the graph</h3><p class='hint'>Click a node or a connection to see details. "
                              "Drag nodes, scroll to zoom, drag the background to pan. Search or use the filters above.</p>")
    payload = json.dumps(data).replace("</", "<\\/")
    return (TEMPLATE.replace("__HEIGHT__", str(int(height))).replace("__CORE__", CORE_JS)
            .replace("__UI__", UI_JS.replace("__DATA__", payload)))
