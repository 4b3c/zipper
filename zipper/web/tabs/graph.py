"""The Graph tab: Obsidian's graph view over the vault, on a canvas.

Data from `graph.py` (`/api/desk/graph`). A force layout run in the page, the way
d3-force does it: springs on links, Barnes-Hut repulsion between nodes, a pull to
the centre, and a cooling `alpha` so it settles and stops drawing. Hovering a node
dims everything it is not linked to; clicking a note opens it in the Files tab;
dragging moves a node, dragging the background pans, the wheel zooms.

**Local** shows only the open file's neighbourhood, as Obsidian's local graph does.
The settings (what to draw, the forces) are kept in localStorage, per browser.

Uses `common.py`'s `$`, `api` and `esc`. **Local** reads the Files tab's open
file (`F`) when that tab has been loaded, and the whole graph otherwise.
"""

GRAPH_CSS = r"""
body{display:flex;min-height:0}
#graph{flex:1;position:relative;background:var(--bg);min-width:0}
#gcv{position:absolute;inset:0;width:100%;height:100%;display:block;cursor:grab;touch-action:none}
#gcv.drag{cursor:grabbing}
#gcv.hov{cursor:pointer}
.gctl{position:absolute;top:10px;left:10px;right:10px;display:flex;gap:6px;align-items:center;pointer-events:none}
.gctl > *{pointer-events:auto}
.gctl input[type=search]{font:inherit;font-size:13px;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:3px 8px;width:220px}
.gctl input:focus{outline:none;border-color:var(--dim)}
.gctl button{font-size:13px;padding:3px 10px}
.gctl button.on{background:var(--sel);border-color:var(--sel);font-weight:600}
.gctl .gcount{font-size:12px;color:var(--dim);flex:1}
#gset{position:absolute;top:44px;right:10px;width:230px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px 10px;font-size:13px;display:none;max-height:calc(100% - 60px);overflow-y:auto}
#gset.open{display:block}
#gset h4{margin:8px 0 4px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim)}
#gset label{display:flex;align-items:center;gap:8px;margin:3px 0}
#gset label span{flex:1}
#gset input[type=range]{width:110px}
#gset .legend{display:flex;flex-wrap:wrap;gap:4px 10px;font-size:12px;color:var(--dim)}
#gset .legend i{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px;vertical-align:-1px}
"""

GRAPH_JS = r"""
const GDEF = {tags: false, files: false, ghosts: true, orphans: true, groups: true,
              local: false, depth: 1, repel: 9, dist: 50, center: 8, fade: 12, size: 10};
const G = {nodes: [], links: [], by: {}, sig: '', vis: [], vlinks: [], adj: {}, cam: {x: 0, y: 0, k: 1},
           alpha: 0, held: false, hover: null, drag: null, pan: null, raf: 0, fitted: false, q: '', folders: [],
           opt: Object.assign({}, GDEF, (() => { try { return JSON.parse(localStorage.getItem('desk.graph') || '{}'); } catch (e) { return {}; } })())};
// Folder colours; green is left for tags and gold for attachments, as Obsidian draws them.
const GPAL = ['#7c6cd6', '#d0743c', '#3f9a8c', '#c2557a', '#5f8fd6', '#b061c4', '#d05a4a', '#4aa5c4', '#9a7458', '#6c7fa0'];
const gcv = $('#gcv'), gx = gcv.getContext('2d');
function gshown(){ return TAB.cur === 'graph'; }
function gsave(){ localStorage.setItem('desk.graph', JSON.stringify(G.opt)); }
function gcss(v){ return getComputedStyle(document.body).getPropertyValue(v).trim(); }

async function graphLoad(){
  let d;
  try { d = await api('/api/desk/graph?sig=' + encodeURIComponent(G.sig)); } catch (e) { return; }
  if (!d.sig || (d.sig === G.sig && !d.nodes)) return;
  const old = G.by; G.sig = d.sig; G.by = {};
  // Keep where every known node is, so a new note joins the picture instead of reshuffling it.
  G.nodes = d.nodes.map((n, i) => {
    const o = old[n.id], a = i * 2.39996, r = 10 * Math.sqrt(i + .5);
    const m = Object.assign(n, o ? {x: o.x, y: o.y, vx: 0, vy: 0} : {x: r * Math.cos(a), y: r * Math.sin(a), vx: 0, vy: 0});
    G.by[n.id] = m; return m;
  });
  G.links = d.links.map(l => ({s: G.by[l.s], t: G.by[l.t]})).filter(l => l.s && l.t);
  const fc = {};
  G.nodes.forEach(n => { if (n.kind === 'note' && n.folder) fc[n.folder] = (fc[n.folder] || 0) + 1; });
  G.folders = Object.keys(fc).sort((a, b) => fc[b] - fc[a]);
  graphFilter(!Object.keys(old).length);
}

function gcolor(n){
  if (n.kind === 'tag') return '#5cb85c';
  if (n.kind === 'file') return '#e0b030';
  if (n.kind === 'ghost') return gcss('--dim');
  if (!G.opt.groups || !n.folder) return gcss('--dim');
  const i = G.folders.indexOf(n.folder);
  return i >= 0 && i < GPAL.length ? GPAL[i] : gcss('--dim');
}

function gcurrent(){ return typeof F !== 'undefined' && F.open && F.open.root === 'vault' ? F.open.path : ''; }

// Which nodes and links are drawn, from the toggles, the search and local mode.
function graphFilter(fit){
  const o = G.opt, q = G.q.trim().toLowerCase();
  const kindOk = n => n.kind === 'note' || (n.kind === 'tag' && o.tags) || (n.kind === 'file' && o.files) || (n.kind === 'ghost' && o.ghosts);
  let keep = new Set(G.nodes.filter(kindOk));
  let links = G.links.filter(l => keep.has(l.s) && keep.has(l.t));
  if (q) {
    let hit;
    if (q.startsWith('#')) {
      const tag = G.by['tag:' + q.slice(1)] || G.nodes.find(n => n.kind === 'tag' && n.name.toLowerCase() === q.slice(1));
      hit = new Set(G.links.filter(l => l.t === tag).map(l => l.s)); if (tag && o.tags) hit.add(tag);
    } else hit = new Set([...keep].filter(n => n.name.toLowerCase().includes(q) || (n.path || '').toLowerCase().includes(q)));
    keep = new Set([...keep].filter(n => hit.has(n)));
    links = links.filter(l => keep.has(l.s) && keep.has(l.t));
  }
  const cur = gcurrent();
  if (o.local && cur && G.by[cur] && keep.has(G.by[cur])) {
    const nb = new Map(); links.forEach(l => { (nb.get(l.s) || nb.set(l.s, []).get(l.s)).push(l.t); (nb.get(l.t) || nb.set(l.t, []).get(l.t)).push(l.s); });
    const seen = new Set([G.by[cur]]); let edge = [G.by[cur]];
    for (let d = 0; d < o.depth; d++) { const next = []; edge.forEach(n => (nb.get(n) || []).forEach(m => { if (!seen.has(m)) { seen.add(m); next.push(m); } })); edge = next; }
    keep = seen; links = links.filter(l => keep.has(l.s) && keep.has(l.t));
  }
  if (!o.orphans) {
    const linked = new Set(); links.forEach(l => { linked.add(l.s); linked.add(l.t); });
    if (cur && G.by[cur]) linked.add(G.by[cur]);
    keep = new Set([...keep].filter(n => linked.has(n)));
  }
  G.vis = [...keep]; G.vlinks = links; G.adj = {};
  const cnt = new Map();
  links.forEach(l => { cnt.set(l.s, (cnt.get(l.s) || 0) + 1); cnt.set(l.t, (cnt.get(l.t) || 0) + 1);
    (G.adj[l.s.id] = G.adj[l.s.id] || new Set()).add(l.t.id); (G.adj[l.t.id] = G.adj[l.t.id] || new Set()).add(l.s.id); });
  links.forEach(l => { const a = cnt.get(l.s), b = cnt.get(l.t); l.str = 1 / Math.min(a, b); l.bias = a / (a + b); });
  G.vis.forEach(n => { n.r = (G.opt.size / 10) * (3 + Math.sqrt(cnt.get(n) || 0) * 1.1); });
  const notes = G.vis.filter(n => n.kind === 'note').length;
  $('#graph .gcount').textContent = notes + ' notes · ' + links.length + ' links';
  if (fit) G.held = false;
  if (fit || G.opt.local) { for (let i = 0; i < 200 && G.alpha >= 0; i++) { G.alpha = Math.max(.02, 1 - i / 200); gtick(); } G.alpha = .3; gfit(); }
  else G.alpha = Math.max(G.alpha, .3);
  gwake();
}

// ---- forces, d3-force's: link springs, Barnes-Hut many-body, a pull to the centre
function gquad(ns){
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  ns.forEach(n => { if (n.x < x0) x0 = n.x; if (n.y < y0) y0 = n.y; if (n.x > x1) x1 = n.x; if (n.y > y1) y1 = n.y; });
  const cell = (x, y, s) => ({x, y, s, kids: null, bodies: [], m: 0, cx: 0, cy: 0});
  const root = cell(x0, y0, Math.max(x1 - x0, y1 - y0, 1) + 1);
  const slot = (q, n) => { const h = q.s / 2, i = (n.x >= q.x + h ? 1 : 0) + (n.y >= q.y + h ? 2 : 0);
    return q.kids[i] || (q.kids[i] = cell(q.x + (i & 1 ? h : 0), q.y + (i & 2 ? h : 0), h)); };
  ns.forEach(n => {
    let q = root, depth = 0;
    while (q.kids) { q = slot(q, n); depth++; }
    // A leaf holds one body; two at (nearly) one point stay together rather than split forever.
    while (q.bodies.length && depth < 30) { const b = q.bodies.pop(); q.kids = [null, null, null, null]; slot(q, b).bodies.push(b); q = slot(q, n); depth++; }
    q.bodies.push(n);
  });
  const agg = q => {
    if (q.kids) q.kids.forEach(k => { if (k) { agg(k); q.m += k.m; q.cx += k.cx * k.m; q.cy += k.cy * k.m; } });
    q.bodies.forEach(b => { q.m++; q.cx += b.x; q.cy += b.y; });
    if (q.m) { q.cx /= q.m; q.cy /= q.m; }
  };
  agg(root);
  return root;
}

function gtick(){
  const ns = G.vis, a = G.alpha, o = G.opt;
  G.vlinks.forEach(l => {
    let dx = l.t.x + l.t.vx - l.s.x - l.s.vx || 1e-6, dy = l.t.y + l.t.vy - l.s.y - l.s.vy || 1e-6;
    let d = Math.sqrt(dx * dx + dy * dy); d = (d - o.dist) / d * a * l.str; dx *= d; dy *= d;
    l.t.vx -= dx * l.bias; l.t.vy -= dy * l.bias; l.s.vx += dx * (1 - l.bias); l.s.vy += dy * (1 - l.bias);
  });
  if (ns.length) {
    const root = gquad(ns), str = -o.repel * 10, th2 = .81, far = 800 * 800;
    ns.forEach(n => {
      const st = [root];
      while (st.length) {
        const q = st.pop();
        const dx = q.cx - n.x, dy = q.cy - n.y, l2 = dx * dx + dy * dy;
        if (q.kids && q.s * q.s / th2 >= l2) { q.kids.forEach(k => k && st.push(k)); continue; }
        if (l2 > far) continue;
        if (q.kids) { const w = str * a * q.m / Math.max(l2, 1); n.vx += dx * w; n.vy += dy * w; continue; }
        q.bodies.forEach(b => {
          if (b === n) return;
          let bx = b.x - n.x, by = b.y - n.y;
          if (!bx && !by) { bx = (Math.random() - .5) * 1e-3; by = (Math.random() - .5) * 1e-3; }
          const w = str * a / Math.max(bx * bx + by * by, 1); n.vx += bx * w; n.vy += by * w;
        });
      }
    });
  }
  const c = o.center / 100;
  ns.forEach(n => {
    n.vx -= n.x * c * a; n.vy -= n.y * c * a;
    if (n === G.drag) { n.vx = n.vy = 0; return; }
    n.vx *= .6; n.vy *= .6; n.x += n.vx; n.y += n.vy;
  });
  G.alpha += (0 - G.alpha) * .0228;
}

function gfit(){
  if (!G.vis.length) return;
  const w = gcv.clientWidth, h = gcv.clientHeight;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  G.vis.forEach(n => { x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x); y1 = Math.max(y1, n.y); });
  const k = Math.min(w / (x1 - x0 + 80), h / (y1 - y0 + 80), 2.5);
  G.cam = {k: isFinite(k) && k > 0 ? k : 1, x: (x0 + x1) / 2, y: (y0 + y1) / 2};
}

// ---- drawing
function gdraw(){
  const dpr = devicePixelRatio || 1, w = gcv.clientWidth, h = gcv.clientHeight;
  if (gcv.width !== Math.round(w * dpr) || gcv.height !== Math.round(h * dpr)) { gcv.width = Math.round(w * dpr); gcv.height = Math.round(h * dpr); }
  const {x, y, k} = G.cam, fg = gcss('--fg'), dim = gcss('--dim'), line = gcss('--line'), acc = gcss('--accent'), bg = gcss('--bg');
  gx.setTransform(dpr, 0, 0, dpr, 0, 0); gx.fillStyle = bg; gx.fillRect(0, 0, w, h);
  gx.setTransform(dpr * k, 0, 0, dpr * k, dpr * (w / 2 - x * k), dpr * (h / 2 - y * k));
  const hov = G.hover, nb = hov ? (G.adj[hov.id] || new Set()) : null, cur = gcurrent();
  const lit = n => !hov || n === hov || nb.has(n.id);
  gx.lineWidth = 1 / Math.max(k, .5);
  G.vlinks.forEach(l => {
    const on = hov && (l.s === hov || l.t === hov);
    gx.globalAlpha = hov && !on ? .12 : on ? .9 : .6;
    gx.strokeStyle = on ? acc : line;
    gx.beginPath(); gx.moveTo(l.s.x, l.s.y); gx.lineTo(l.t.x, l.t.y); gx.stroke();
  });
  G.vis.forEach(n => {
    gx.globalAlpha = lit(n) ? 1 : .15;
    gx.beginPath(); gx.arc(n.x, n.y, n.r, 0, 6.2832);
    if (n.kind === 'ghost') { gx.strokeStyle = dim; gx.stroke(); }
    else { gx.fillStyle = n === hov ? acc : gcolor(n); gx.fill(); }
    if (n.id === cur) { gx.strokeStyle = acc; gx.lineWidth = 2 / k; gx.beginPath(); gx.arc(n.x, n.y, n.r + 3 / k, 0, 6.2832); gx.stroke(); gx.lineWidth = 1 / Math.max(k, .5); }
  });
  // Labels fade in as he zooms, as Obsidian's do; the hovered node and its neighbours always show.
  const t = G.opt.fade / 10, fade = Math.max(0, Math.min(1, (k - t) / (t * .6)));
  gx.textAlign = 'center'; gx.textBaseline = 'top'; gx.font = 11 * Math.max(.8, Math.min(k, 1.2)) / k + 'px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif';
  G.vis.forEach(n => {
    const show = hov ? (n === hov || nb.has(n.id)) : n.id === cur;
    const al = show ? 1 : hov ? 0 : fade;
    if (al <= .02) return;
    gx.globalAlpha = al; gx.fillStyle = n === hov ? fg : (show ? fg : dim);
    gx.fillText(n.kind === 'tag' ? '#' + n.name : n.name, n.x, n.y + n.r + 3 / k);
  });
  gx.globalAlpha = 1;
}

function gloop(){
  G.raf = 0;
  if (!gshown() || document.visibilityState !== 'visible') return;
  if (G.alpha > .005 || G.drag) { gtick(); if (!G.held) gfit(); }
  gdraw();
  if (G.alpha > .005 || G.drag) G.raf = requestAnimationFrame(gloop);
}
function gwake(){ if (!G.raf) G.raf = requestAnimationFrame(gloop); }

// ---- pointer: drag a node, pan the background, wheel zooms about the cursor
function gworld(e){ const r = gcv.getBoundingClientRect(), {x, y, k} = G.cam; return [(e.clientX - r.left - r.width / 2) / k + x, (e.clientY - r.top - r.height / 2) / k + y]; }
function ghit(e){
  const [wx, wy] = gworld(e), pad = 4 / G.cam.k; let best = null, bd = Infinity;
  G.vis.forEach(n => { const d = Math.hypot(n.x - wx, n.y - wy); if (d < n.r + pad && d < bd) { bd = d; best = n; } });
  return best;
}
gcv.addEventListener('pointerdown', e => {
  gcv.setPointerCapture(e.pointerId);
  const n = ghit(e); G.moved = 0;
  if (n) { G.drag = n; G.alpha = Math.max(G.alpha, .3); }
  else G.pan = {x: e.clientX, y: e.clientY, cx: G.cam.x, cy: G.cam.y};
  G.held = true;          // he has the view now; stop framing it for him
  gcv.classList.add('drag'); gwake();
});
gcv.addEventListener('pointermove', e => {
  if (G.drag) { const [wx, wy] = gworld(e); G.drag.x = wx; G.drag.y = wy; G.moved++; G.alpha = Math.max(G.alpha, .3); gwake(); return; }
  if (G.pan) { G.cam.x = G.pan.cx - (e.clientX - G.pan.x) / G.cam.k; G.cam.y = G.pan.cy - (e.clientY - G.pan.y) / G.cam.k; G.moved++; gwake(); return; }
  const n = ghit(e);
  if (n !== G.hover) { G.hover = n; gcv.classList.toggle('hov', !!n); gcv.title = n ? (n.path || (n.kind === 'tag' ? '#' + n.name : n.name + ' (no note yet)')) : ''; gwake(); }
});
gcv.addEventListener('pointerup', e => {
  const n = G.drag, click = G.moved < 3;
  G.drag = null; G.pan = null; gcv.classList.remove('drag');
  if (n && click) {
    if (n.kind === 'note' || n.kind === 'file') tabShow('files', {open: {root: 'vault', path: n.path}});
    else if (n.kind === 'tag') { G.q = '#' + n.name; $('#gq').value = G.q; graphFilter(true); }
  }
  gwake();
});
gcv.addEventListener('pointerleave', () => { if (G.hover && !G.drag) { G.hover = null; gwake(); } });
gcv.addEventListener('wheel', e => {
  e.preventDefault(); G.held = true;
  const [wx, wy] = gworld(e), k = Math.max(.05, Math.min(8, G.cam.k * Math.exp(-e.deltaY * .0015)));
  G.cam.x = wx - (wx - G.cam.x) * G.cam.k / k; G.cam.y = wy - (wy - G.cam.y) * G.cam.k / k; G.cam.k = k; gwake();
}, {passive: false});
new ResizeObserver(() => gwake()).observe(gcv);

// ---- controls
const GSET = [['Filters'], ['tags', 'Tags'], ['files', 'Attachments'], ['ghosts', 'Unresolved links'], ['orphans', 'Orphans'],
  ['Groups'], ['groups', 'Colour by folder'],
  ['Display'], ['fade', 'Text fade', 1, 20], ['size', 'Node size', 4, 30], ['depth', 'Local depth', 1, 5],
  ['Forces'], ['center', 'Centre force', 0, 20], ['repel', 'Repel force', 1, 30], ['dist', 'Link distance', 10, 200]];
function gsettings(){
  $('#gset').innerHTML = GSET.map(([k, label, lo, hi]) => !label ? '<h4>' + k + '</h4>'
    : lo === undefined ? '<label><span>' + label + '</span><input type="checkbox" data-g="' + k + '"' + (G.opt[k] ? ' checked' : '') + '></label>'
    : '<label><span>' + label + '</span><input type="range" data-g="' + k + '" min="' + lo + '" max="' + hi + '" value="' + G.opt[k] + '"></label>').join('')
    + (G.opt.groups ? '<div class="legend">' + G.folders.slice(0, GPAL.length).map((f, i) => '<span><i style="background:' + GPAL[i] + '"></i>' + esc(f) + '</span>').join('') + '</div>' : '')
    + '<p><button data-gact="reset">Reset</button> <button data-gact="fit">Fit</button></p>';
}
$('#gset').addEventListener('input', e => {
  const k = e.target.dataset.g; if (!k) return;
  G.opt[k] = e.target.type === 'checkbox' ? e.target.checked : +e.target.value; gsave();
  if (['center', 'repel', 'dist'].includes(k)) { G.alpha = Math.max(G.alpha, .5); gwake(); }
  else if (k === 'fade') gwake();
  else { graphFilter(k === 'depth'); if (k === 'groups') gsettings(); }
});
$('#gset').addEventListener('click', e => {
  const a = e.target.closest('[data-gact]')?.dataset.gact;
  if (a === 'reset') { G.opt = Object.assign({}, GDEF); gsave(); gsettings(); graphFilter(true); syncLocal(); }
  else if (a === 'fit') { G.held = false; gfit(); gwake(); }
});
$('#gopt').onclick = () => { gsettings(); $('#gset').classList.toggle('open'); };
function syncLocal(){ $('#glocal').classList.toggle('on', !!G.opt.local); }
$('#glocal').onclick = () => { G.opt.local = !G.opt.local; gsave(); syncLocal(); graphFilter(true); };
$('#gq').addEventListener('input', e => { G.q = e.target.value; graphFilter(); });
$('#gq').addEventListener('keydown', e => { if (e.key === 'Escape') { e.target.value = G.q = ''; graphFilter(); } if (e.key === 'Enter') { graphFilter(true); } });
syncLocal();

// The open file moves the local graph and the ring; a changed vault arrives every 20 s.
let gLast = null;
setInterval(() => {
  if (!gshown() || document.visibilityState !== 'visible') return;
  const cur = gcurrent();
  if (cur !== gLast) { gLast = cur; if (G.opt.local) graphFilter(true); else gwake(); }
}, 700);
setInterval(() => { if (gshown() && document.visibilityState === 'visible') graphLoad(); }, 20000);
function graphShow(){ if (!G.sig) graphLoad(); else gwake(); }
TAB.hooks.graph = {show(){ graphShow(); }};
"""


HTML = ('<div id="graph"><canvas id="gcv"></canvas>'
        '<div class="gctl"><input id="gq" type="search" placeholder="Search files, or #tag">'
        '<span class="gcount"></span>'
        '<button id="glocal" title="Only the open file and what links to it">Local</button>'
        '<button id="gopt" title="Filters, groups and forces">&#9881;</button></div>'
        '<div id="gset"></div></div>')


TITLE = 'Graph · Zipper'


def render(query=''):
    """(css, html, js) for the shell; the markup never depends on the query."""
    return GRAPH_CSS, HTML, GRAPH_JS
