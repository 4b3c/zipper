"""The info pane: a column on the right of the conversation saying what is true about it.

Model and context, the prompt cache, what zipper has done in it (messages, tool
calls, agents, compactions), the work it has out (code reviews and their verdicts,
vault files it holds, its next wakeup) and the plan's usage meters. The numbers come
from `/api/desk/info` (zipper/web/desk_info.py); the cache, state and wakeup from the
sidebar's row for the thread (`SIDE.rows`), which already polls.

Drawn as gauges, the style he picked from three on 2026-12-26: the numbers that run
out (context, cache, plan) fill and drain; the counts are tiles; reviews, held files,
a wakeup and background work are pills. The ⓘ toggle in the top bar hides it; the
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
#info .ring{display:flex;align-items:center;gap:14px;padding:4px 0 10px}
#info .ring svg{flex:none}
#info .ring b{display:block;font-size:22px;font-weight:600;line-height:1.1}
#info .meter{margin:10px 0}
#info .meter .lbl{display:flex;justify-content:space-between;font-size:12px;color:var(--dim)}
#info .meter .lbl b{color:var(--fg);font-weight:600}
#info .tiles{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:12px 0}
#info .tile{border:1px solid var(--line);border-radius:8px;padding:7px 9px;background:var(--card)}
#info .tile b{display:block;font-size:17px;font-weight:600}
#info .tile span{font-size:11.5px;color:var(--dim)}
#info .ichips{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
#info .ich{border:1px solid var(--line);border-radius:999px;padding:2px 9px;font-size:12px;white-space:nowrap}
#info .model{font-size:12px;color:var(--dim);margin-bottom:2px}
"""

INFO_JS = r"""
const INFO = {d: null, tid: '', busy: false};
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
  const secs = c.wake ? c.wake - SIDE.now : 0;      // ago() says 'now' under 90s
  const wake = c.wake && job ? (secs < 90 ? 'wakes in a minute' : 'wakes in ' + ago(secs)) : !c.wake && c.after ? 'wakes after a command' : '';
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
  el.innerHTML = infoBody(d, infoRow());
}

function planBars(d, cls){
  return (d.plan || []).map(m => '<div class="' + cls + '"><div class="lbl"><span>' + esc(m.name === 'session' ? '5-hour limit' : m.name === 'week' ? 'Weekly limit' : m.name)
    + '</span><span><b>' + Math.round(m.pct) + '%</b>' + (m.resets ? ' · resets in ' + esc(until(m.resets)) : '') + '</span></div>'
    + '<div class="bar' + (m.pct > 80 ? ' warn' : '') + '"><i style="width:' + Math.min(100, m.pct) + '%"></i></div></div>').join('');
}

// The numbers that run out, drawn as things that fill and drain: a context ring,
// the cache and plan bars, then tiles for the counts and pills for the work it has out.
function infoBody(d, r){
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
    .concat(r.wake ? ['<span class="ich" title="' + esc(r.c.note || r.c.after || '') + '">' + esc(r.wake) + '</span>'] : [])
    .concat(r.c.background ? ['<span class="ich live">' + esc(r.c.background) + '</span>'] : []);
  if (chips.length) h += '<div class="dim" style="font-size:12px">Out in the world</div><div class="ichips">' + chips.join('') + '</div>';
  return h;
}

$('#chatwrap').classList.toggle('noinfo', !infoShown());
setInterval(() => { if (tabOn('chats') && S.tid && infoShown()) infoLoad(); }, 10000);
// The sidebar's row (cache, state) moves between info loads: redraw from it.
setInterval(() => { if (tabOn('chats') && INFO.d) infoDraw(); }, 5000);
"""
