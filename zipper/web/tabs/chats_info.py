"""The info pane: a column on the right of the conversation saying what is true about it.

Model and context, the prompt cache, what zipper has done in it (messages, tool
calls, agents, compactions), the work it has out (code reviews and their verdicts,
vault files it holds, its next wakeup) and the plan's usage meters. The numbers come
from `/api/desk/info` (zipper/web/desk_info.py); the cache, state and wakeup from the
sidebar's row for the thread (`SIDE.rows`), which already polls.

Three ways to draw it while he picks one, chosen by `?info=a|b|c` on the page and
remembered: **a** an inspector (labelled rows in sections), **b** gauges (a context
ring, draining bars, tiles), **c** a story (what is happening now and what the
conversation has done, in sentences). The toggle in the top bar hides it; the
choice is kept in localStorage.

Loaded after the sidebar script and before the chat script: `S` belongs to the chat
script and is read at call time.
"""

INFO_CSS = r"""
#info{flex:none;width:272px;border-left:1px solid var(--line);overflow-y:auto;min-height:0;padding:12px 14px 20px;font-size:13px;color:var(--fg)}
#chatwrap.noinfo #info{display:none}
#infobtn{padding:2px 9px;font-size:13px}
#chatwrap:not(.noinfo) #infobtn,#infobtn.on{background:var(--sel)}
@media(max-width:1100px){#chatwrap.peeking #info{display:none}}
@media(max-width:760px){#info,#infobtn{display:none!important}}
#info .dim{color:var(--dim)}
#info .good{color:var(--ok)} #info .bad{color:var(--warn)} #info .live{color:var(--ok)}
#info a{color:var(--accent);text-decoration:none} #info a:hover{text-decoration:underline}
#info .bar{height:6px;border-radius:3px;background:var(--line);overflow:hidden;margin:5px 0 2px}
#info .bar > i{display:block;height:100%;background:var(--dim);border-radius:3px}
#info .bar.warn > i{background:var(--warn)} #info .bar.ok > i{background:var(--ok)}
#info code{font:12px var(--mono)}
/* a: inspector */
#info.a h4{margin:14px 0 6px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);font-weight:600}
#info.a h4:first-child{margin-top:2px}
#info.a .kv{display:flex;gap:10px;padding:2px 0;align-items:baseline}
#info.a .kv > span:first-child{color:var(--dim);flex:none;width:100px}
#info.a .kv > span:last-child{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#info.a .pr{display:block;padding:3px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
/* b: gauges */
#info.b .ring{display:flex;align-items:center;gap:14px;padding:4px 0 10px}
#info.b .ring svg{flex:none}
#info.b .ring b{display:block;font-size:22px;font-weight:600;line-height:1.1}
#info.b .meter{margin:10px 0}
#info.b .meter .lbl{display:flex;justify-content:space-between;font-size:12px;color:var(--dim)}
#info.b .meter .lbl b{color:var(--fg);font-weight:600}
#info.b .tiles{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:12px 0}
#info.b .tile{border:1px solid var(--line);border-radius:8px;padding:7px 9px;background:var(--card)}
#info.b .tile b{display:block;font-size:17px;font-weight:600}
#info.b .tile span{font-size:11.5px;color:var(--dim)}
#info.b .ichips{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
#info.b .ich{border:1px solid var(--line);border-radius:999px;padding:2px 9px;font-size:12px;white-space:nowrap}
#info.b .model{font-size:12px;color:var(--dim);margin-bottom:2px}
/* c: story */
#info.c .now{border:1px solid var(--line);border-radius:8px;background:var(--card);padding:10px 12px;margin-bottom:12px}
#info.c .now .head{font-weight:600;margin-bottom:4px}
#info.c p{margin:0 0 9px;line-height:1.45}
#info.c ol{list-style:none;margin:0;padding:0 0 0 12px;border-left:2px solid var(--line)}
#info.c li{position:relative;padding:0 0 10px 6px;line-height:1.4}
#info.c li:before{content:'';position:absolute;left:-18px;top:5px;width:8px;height:8px;border-radius:50%;background:var(--dim)}
#info.c li.good:before{background:var(--ok)} #info.c li.bad:before{background:var(--warn)}
#info.c li .t{display:block;font-size:11.5px;color:var(--dim)}
#info.c h4{margin:14px 0 8px;font-size:12px;color:var(--dim);font-weight:600}
"""

INFO_JS = r"""
const INFO = {d: null, tid: '', busy: false,
  style: (() => { const q = new URLSearchParams(location.search).get('info');
    try { if (q) localStorage.setItem('desk.info.style', q); return q || localStorage.getItem('desk.info.style') || 'a'; } catch (e) { return q || 'a'; } })()};
function infoShown(){ try { return localStorage.getItem('desk.info') !== '0'; } catch (e) { return true; } }
function infoToggle(){
  const on = !infoShown();
  try { localStorage.setItem('desk.info', on ? '1' : '0'); } catch (e) {}
  $('#chatwrap').classList.toggle('noinfo', !on);
  if (on) infoLoad();
}
function kfmt(n){ n = +n || 0; return n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'M' : n >= 1e3 ? Math.round(n / 1e3) + 'k' : String(n); }
function mb(n){ return n >= 1 << 20 ? (n / (1 << 20)).toFixed(1) + ' MB' : Math.round(n / 1024) + ' KB'; }
function since(iso){
  if (!iso) return '';
  const t = Date.parse(iso);      // the registry's times are local and naive, as Date.parse reads them
  return isNaN(t) ? '' : ago(Math.max(0, (Date.now() - t) / 1000));
}
function until(iso){
  const t = Date.parse(iso || ''); if (isNaN(t)) return '';
  const m = Math.max(0, Math.round((t - Date.now()) / 60000));
  return m < 90 ? m + 'm' : m < 2880 ? Math.round(m / 60) + 'h' : Math.round(m / 1440) + 'd';
}
function modelName(m){
  const x = (m || '').match(/claude-([a-z]+)-(\d+)-(\d+)/);
  return x ? x[1][0].toUpperCase() + x[1].slice(1) + ' ' + x[2] + '.' + x[3] : (m || 'unknown');
}
const REVIEW_SAY = {merged: ['merged', 'good'], rejected: ['rejected', 'bad'], superseded: ['superseded', ''],
  queued: ['queued', 'live'], reviewing: ['in review', 'live'], merging: ['merging', 'live']};
function reviewSay(r){
  if (r.state === 'rejected' && r.stage === 'stale') return ['needs a rebase', 'bad'];
  return REVIEW_SAY[r.state] || [r.state || '?', ''];
}
// What the sidebar knows about this thread right now.
function infoRow(){
  const c = SIDE.rows[S.tid] || {}, left = cacheLeft(c);
  const state = c.working ? 'working' : c.failed ? 'failed' : c.snoozed ? 'snoozed' : c.settled ? 'settled' : 'idle';
  // desk_list's row: `wake` is an epoch (a `zipper later` job or a snooze), `note` and
  // `after` sit beside it. A snooze has neither, and its state already says snoozed.
  const job = !!(c.note || c.after);
  const wake = c.wake && job ? ago(Math.max(0, c.wake - SIDE.now)) : !c.wake && c.after ? 'after a command' : '';
  return {c, left, state, wake};
}

async function infoLoad(){
  if (!S.tid || !infoShown() || INFO.busy) { if (!S.tid) $('#info').innerHTML = ''; return; }
  INFO.busy = true;
  const tid = S.tid;
  try {
    const d = await api('/api/desk/info?t=' + encodeURIComponent(tid));
    if (tid !== S.tid) return;
    INFO.d = d.ok ? d : null; INFO.tid = tid;
    infoDraw();
  } catch (e) {} finally { INFO.busy = false; }
}
function infoDraw(){
  const el = $('#info'); if (!el) return;
  const d = INFO.d;
  if (!S.tid || !d || INFO.tid !== S.tid) { el.innerHTML = S.tid ? '<p class="dim">Nothing known about this conversation yet.</p>' : ''; return; }
  el.className = INFO.style;
  el.innerHTML = (INFO_DRAW[INFO.style] || INFO_DRAW.a)(d, infoRow());
}

function ctxBar(d){
  const pct = d.window ? Math.min(100, 100 * d.context / d.window) : 0;
  return '<div class="bar' + (pct > 80 ? ' warn' : '') + '"><i style="width:' + pct.toFixed(1) + '%"></i></div>';
}
function cacheSay(r){ return r.c.working ? 'warm (a turn is running)' : r.left != null ? 'warm · ' + r.left + 'm left' : 'cold · next reply re-reads it'; }
function planBars(d, cls){
  return (d.plan || []).map(m => '<div class="' + cls + '"><div class="lbl"><span>' + esc(m.name === 'session' ? '5-hour limit' : m.name === 'week' ? 'Weekly limit' : m.name)
    + '</span><span><b>' + Math.round(m.pct) + '%</b>' + (m.resets ? ' · resets in ' + esc(until(m.resets)) : '') + '</span></div>'
    + '<div class="bar' + (m.pct > 80 ? ' warn' : '') + '"><i style="width:' + Math.min(100, m.pct) + '%"></i></div></div>').join('');
}

const INFO_DRAW = {
  // a: an inspector -- labelled rows in sections, like an issue's sidebar.
  a(d, r){
    const kv = (k, v, cls) => '<div class="kv"><span>' + esc(k) + '</span><span' + (cls ? ' class="' + cls + '"' : '') + ' title="' + esc(String(v).replace(/<[^>]+>/g, '')) + '">' + v + '</span></div>';
    let h = '<h4>Model</h4>' + kv('Model', esc(modelName(d.model))) + kv('Window', kfmt(d.window) + ' tokens')
      + '<h4>Context</h4>' + kv('In use', kfmt(d.context) + ' · ' + (d.window ? Math.round(100 * d.context / d.window) : 0) + '%') + ctxBar(d)
      + kv('Cache', esc(cacheSay(r)), r.left != null || r.c.working ? 'good' : '') + kv('Compacted', d.compactions ? d.compactions + '×' : 'never')
      + '<h4>Conversation</h4>' + kv('State', esc(r.state), r.state === 'working' ? 'live' : r.state === 'failed' ? 'bad' : '')
      + kv('Started', esc(since(d.started)) + ' ago') + kv('Opened from', d.from === 'desk' ? 'the desk' : 'Discord')
      + (d.topic ? kv('Topic', esc(d.topic)) : '')
      + kv('Your messages', d.messages) + kv('Tool calls', d.tools) + (d.agents ? kv('Agents', d.agents) : '')
      + kv('Written', kfmt(d.output) + ' tokens') + kv('Transcript', mb(d.bytes))
      + kv('Session', '<code>' + esc((d.session || '').slice(0, 8)) + '</code>');
    if (d.reviews.length || d.held.length || r.wake || r.c.background) {
      h += '<h4>Work</h4>';
      d.reviews.forEach(x => { const [s, c] = reviewSay(x); h += '<a class="pr" href="' + esc(x.url) + '" target="_blank" title="' + esc(x.title) + '">#' + esc(x.pr) + ' <span class="' + c + '">' + esc(s) + '</span> · ' + esc(x.title) + '</a>'; });
      d.held.forEach(f => { h += kv('Holds', '<code>' + esc(f) + '</code>'); });
      if (r.wake) h += kv('Wakes in', esc(r.wake));
      if (r.c.background) h += kv('Running', esc(r.c.background), 'live');
    }
    if ((d.plan || []).length) h += '<h4>Plan</h4>' + d.plan.map(m => kv(m.name === 'session' ? '5-hour' : m.name === 'week' ? 'Weekly' : m.name,
      Math.round(m.pct) + '%' + (m.resets ? ' · resets ' + esc(until(m.resets)) : ''), m.pct > 80 ? 'bad' : '')).join('');
    return h;
  },
  // b: gauges -- the numbers that run out, drawn as things that fill and drain.
  b(d, r){
    const pct = d.window ? Math.min(100, 100 * d.context / d.window) : 0, R = 30, C = 2 * Math.PI * R;
    const ring = '<svg width="76" height="76" viewBox="0 0 76 76"><circle cx="38" cy="38" r="' + R + '" fill="none" stroke="var(--line)" stroke-width="8"/>'
      + '<circle cx="38" cy="38" r="' + R + '" fill="none" stroke="' + (pct > 80 ? 'var(--warn)' : 'var(--ok)') + '" stroke-width="8" stroke-linecap="round" stroke-dasharray="'
      + (C * pct / 100).toFixed(1) + ' ' + C.toFixed(1) + '" transform="rotate(-90 38 38)"/>'
      + '<text x="38" y="43" text-anchor="middle" font-size="15" font-weight="600" fill="var(--fg)">' + Math.round(pct) + '%</text></svg>';
    const cachePct = r.c.working ? 100 : r.left != null ? Math.min(100, 100 * r.left * 60 / (d.cache_life || 3600)) : 0;
    let h = '<div class="model">' + esc(modelName(d.model)) + ' · ' + kfmt(d.window) + ' window</div>'
      + '<div class="ring">' + ring + '<div><b>' + kfmt(d.context) + '</b><span class="dim">of context in use' + (d.compactions ? ' · compacted ' + d.compactions + '×' : '') + '</span></div></div>'
      + '<div class="meter"><div class="lbl"><span>Prompt cache</span><span><b>' + esc(r.c.working ? 'warm' : r.left != null ? r.left + 'm' : 'cold') + '</b></span></div>'
      + '<div class="bar ok"><i style="width:' + cachePct + '%"></i></div></div>'
      + planBars(d, 'meter')
      + '<div class="tiles">'
      + [[d.messages, 'your messages'], [d.tools, 'tool calls'], [kfmt(d.output), 'tokens written'], [mb(d.bytes), 'transcript'],
         [since(d.started), 'since it started'], [d.agents, 'agents']].map(([v, l]) => '<div class="tile"><b>' + esc(String(v)) + '</b><span>' + esc(l) + '</span></div>').join('')
      + '</div>';
    const chips = d.reviews.map(x => { const [s, c] = reviewSay(x); return '<a class="ich" href="' + esc(x.url) + '" target="_blank" title="' + esc(x.title) + '">#' + esc(x.pr) + ' <span class="' + c + '">' + esc(s) + '</span></a>'; })
      .concat(d.held.map(f => '<span class="ich" title="' + esc(f) + '">holds ' + esc(f.split('/').pop()) + '</span>'))
      .concat(r.wake ? ['<span class="ich">wakes in ' + esc(r.wake) + '</span>'] : [])
      .concat(r.c.background ? ['<span class="ich live">' + esc(r.c.background) + '</span>'] : []);
    if (chips.length) h += '<div class="dim" style="font-size:12px">Out in the world</div><div class="ichips">' + chips.join('') + '</div>';
    return h;
  },
  // c: a story -- what is happening now, then what this conversation has done.
  c(d, r){
    const pct = d.window ? Math.round(100 * d.context / d.window) : 0;
    const now = r.c.working ? 'Zipper is working.' + (r.c.background ? ' ' + esc(r.c.background) + '.' : '')
      : r.state === 'failed' ? 'The last turn failed.' : r.c.background ? 'Idle, with ' + esc(r.c.background) + '.' : 'Idle, waiting for you.';
    let h = '<div class="now"><div class="head">' + now + '</div>'
      + '<p>' + esc(modelName(d.model)) + ', carrying <b>' + kfmt(d.context) + '</b> of its ' + kfmt(d.window) + ' window (' + pct + '%).</p>' + ctxBar(d)
      + '<p class="dim" style="margin-top:6px">' + (r.c.working ? 'The cache is warm.' : r.left != null ? 'The cache is warm for ' + r.left + ' more minutes; a reply now is cheap.' : 'The cache has expired: the next reply re-reads all ' + kfmt(d.context) + '.') + '</p>'
      + ((d.plan || []).length ? '<p class="dim">Plan: ' + d.plan.map(m => (m.name === 'session' ? '5-hour' : m.name === 'week' ? 'weekly' : m.name) + ' ' + Math.round(m.pct) + '%').join(', ') + ' used.</p>' : '')
      + '</div>';
    h += '<p>' + (d.from === 'desk' ? 'Started here' : 'Started in Discord') + ' ' + esc(since(d.started)) + ' ago' + (d.topic ? ' in ' + esc(d.topic) : '')
      + '. You sent ' + d.messages + ' message' + (d.messages === 1 ? '' : 's') + '; Zipper made ' + d.tools + ' tool call' + (d.tools === 1 ? '' : 's')
      + (d.agents ? ' and ran ' + d.agents + ' agent' + (d.agents === 1 ? '' : 's') : '') + (d.compactions ? ', and the context was compacted ' + d.compactions + '×' : '') + '.</p>';
    const ev = [];
    d.reviews.forEach(x => { const [s, c] = reviewSay(x); ev.push({at: x.at, cls: c, t: ago(Math.max(0, d.now - x.at)) + ' ago',
      html: '<a href="' + esc(x.url) + '" target="_blank">#' + esc(x.pr) + '</a> ' + esc(x.title) + ' · <span class="' + c + '">' + esc(s) + (x.round > 1 ? ' (round ' + x.round + ')' : '') + '</span>'}); });
    ev.sort((a, b) => b.at - a.at);
    const pending = [];
    if (r.wake) pending.push((r.wake === 'after a command' ? 'Wakes itself after a command' : 'Wakes itself in ' + esc(r.wake)) + (r.c.note ? ': ' + esc(r.c.note) : '') + '.');
    d.held.forEach(f => pending.push('Holds <code>' + esc(f) + '</code> until the turn ends.'));
    if (pending.length) h += '<h4>Waiting on</h4>' + pending.map(p => '<p>' + p + '</p>').join('');
    if (ev.length) h += '<h4>Code it proposed</h4><ol>' + ev.map(e => '<li class="' + e.cls + '">' + e.html + '<span class="t">' + esc(e.t) + '</span></li>').join('') + '</ol>';
    return h;
  },
};

$('#chatwrap').classList.toggle('noinfo', !infoShown());
setInterval(() => { if (tabOn('chats') && S.tid && infoShown()) infoLoad(); }, 10000);
// The sidebar's row (cache, state) moves between info loads: redraw from it.
setInterval(() => { if (tabOn('chats') && INFO.d) infoDraw(); }, 5000);
"""
