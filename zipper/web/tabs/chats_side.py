"""The desk's sidebar: shelves, status dots, row menu, shortcuts and undo.

The shelves and dots are decided on the server (`desk_list.py`); this draws
them and sends his choices back (`/api/desk/mark`). Snooze times are computed
here, in the browser's timezone, and sent as an absolute timestamp, because the
browser is where his clock is.

Loaded before the chat script, so it only declares: `S` and `PEEK` belong to the
chat script and are read at call time, never at load; `$` and `api` are `common.py`'s.
"""

SIDE_CSS = r"""
:root{--amber:#b8860b;--bad:#c0392b}
@media(prefers-color-scheme:dark){:root{--amber:#d9a441;--bad:#e5685a}}
.shelf{display:flex;gap:6px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);padding:12px 8px 3px}
.shelf i{font-style:normal;opacity:.7}
.conv{display:flex;align-items:flex-start;gap:7px;padding:6px 6px 6px 8px;border-radius:6px;cursor:pointer;color:var(--fg);text-decoration:none}
.conv:hover,.conv.menu{background:var(--me)}
.conv.on,.conv.on:hover{background:var(--sel)}
.conv .body{flex:1;min-width:0}
.conv .t{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px}
.conv .m{font-size:12px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.conv.dim .t{opacity:.72}
/* Unread: a reply he has not opened, while its cache is warm. A tint, not a bar. */
.conv.unread{background:color-mix(in srgb,var(--ok) 11%,transparent)}
.conv.unread .t{font-weight:600}
.conv.unread:hover{background:color-mix(in srgb,var(--ok) 17%,transparent)}
.conv .ttl{white-space:pre}
.conv.unread + .conv.unread{margin-top:2px}
.conv .ttl.soon{color:var(--warn)}
.conv .sdot{width:7px;height:7px;border-radius:50%;flex:none;margin-top:8px}
.sdot.working{background:var(--dim);animation:pulse 1.4s ease-in-out infinite}
.sdot.unseen{background:var(--ok)}
.sdot.needs{background:var(--amber)}
.sdot.failed{background:var(--bad)}
.sdot.bg{box-shadow:inset 0 0 0 1.5px var(--dim);animation:pulse 2.4s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:.2}50%{opacity:1}}
.conv .act{visibility:hidden;border:0;background:none;padding:0 3px;color:var(--dim);font-size:16px;line-height:20px}
.conv:hover .act,.conv.menu .act{visibility:visible}
.conv .act:hover{color:var(--fg)}
.conv .act.done{font-size:14px}
.conv.gone{opacity:0;max-height:0;padding-top:0;padding-bottom:0;overflow:hidden;transition:opacity .12s,max-height .15s,padding .15s}
#list .more{display:block;width:calc(100% - 16px);margin:4px 8px;font-size:12px;color:var(--dim);background:none;border:1px dashed var(--line)}
#list .none{color:var(--dim);font-size:13px;padding:12px 8px}
#settled{flex:none;display:flex;flex-direction:column;min-height:0;max-height:50%;border-top:1px solid var(--line);padding:0 6px}
#settled:empty{display:none}
#settled .shelf{width:100%;border:0;background:none;cursor:pointer;padding:9px 8px;text-align:left}
#settled .shelf:hover{color:var(--fg)}
#settled .shelf b{font-weight:400;margin-left:auto;transition:transform .15s}
#settled.closed .shelf b{transform:rotate(-90deg)}
#settled .rows{overflow-y:auto;padding-bottom:8px}
#settled.closed .rows{display:none}
#settled .more{display:block;width:calc(100% - 16px);margin:4px 8px;font-size:12px;color:var(--dim);background:none;border:1px dashed var(--line)}
#rowmenu{position:fixed;z-index:30;background:var(--card);border:1px solid var(--line);border-radius:8px;box-shadow:0 6px 24px rgba(0,0,0,.18);padding:4px;min-width:200px;font-size:13px}
#rowmenu button{display:flex;gap:12px;width:100%;border:0;background:none;text-align:left;padding:5px 8px;border-radius:5px}
#rowmenu button:hover{background:var(--me)}
#rowmenu kbd,#keys kbd{margin-left:auto;font:12px ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--dim)}
#rowmenu .sep{height:1px;background:var(--line);margin:4px 2px}
#rowmenu .lab{font-size:11px;color:var(--dim);padding:4px 8px 2px;text-transform:uppercase;letter-spacing:.06em}
#toast{position:fixed;left:16px;bottom:16px;z-index:31;background:var(--fg);color:var(--bg);border-radius:8px;padding:7px 12px;font-size:13px;display:flex;gap:12px;align-items:center}
#toast button{background:none;border:0;color:inherit;text-decoration:underline;padding:0}
#keys{position:fixed;inset:0;z-index:40;background:rgba(0,0,0,.35);display:flex;align-items:center;justify-content:center}
#keys .box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px;min-width:320px;font-size:14px}
#keys .box div{display:flex;gap:24px;padding:3px 0}
#keys h3{margin:0 0 8px;font-size:15px}
#keys p{margin:10px 0 0;color:var(--dim);font-size:12px;max-width:320px}
"""

SIDE_JS = r"""
var SIDE = {active: 40, settled: 10, order: [], rows: {}, undo: null, menu: '', hold: '', now: 0, keynav: false};
var SIDE_STEP = {active: 40, settled: 10};
// Settled is a drawer at the foot of the sidebar, shut unless he opened it; the
// choice outlives a reload.
var SETTLED_OPEN = localStorage.getItem('desk.settledOpen') === '1';
function toggleSettled(){
  SETTLED_OPEN = !SETTLED_OPEN;
  localStorage.setItem('desk.settledOpen', SETTLED_OPEN ? '1' : '0');
  loadList();
}

function shortWhen(ts){
  if (!ts) return '';
  const d = new Date(ts * 1000), t = new Date(), hm = d.toLocaleTimeString(undefined, {hour: '2-digit', minute: '2-digit'});
  if (d.toDateString() === t.toDateString()) return hm;
  const tom = new Date(t); tom.setDate(t.getDate() + 1);
  if (d.toDateString() === tom.toDateString()) return 'tomorrow ' + hm;
  return d.toLocaleDateString(undefined, {weekday: 'short', month: 'short', day: 'numeric'}) + ' ' + hm;
}

// Minutes of warm cache left, or null when it has expired.
function cacheLeft(c){ return c && c.expires > SIDE.now ? Math.max(1, Math.ceil((c.expires - SIDE.now) / 60)) : null; }

function rowHtml(c){
  const bg = !c.working && c.background;
  const dot = c.needs ? 'needs' : c.failed ? 'failed' : c.working ? 'working' : c.unseen ? 'unseen' : bg ? 'bg' : '';
  const tip = {needs: 'Needs you', failed: 'Last turn failed: ' + c.failed, working: 'Working', unseen: 'New since you looked', bg: 'Still going: ' + c.background}[dot] || '';
  let m;
  if (c.shelf === 'snoozed') m = (c.wake ? (c.note || c.after ? 'wakeup ' : 'wakes ') + shortWhen(c.wake) : 'wakeup after a command') + (c.note ? ' · ' + c.note : '');
  else if (c.shelf === 'settled') m = 'settled ' + ago(SIDE.now - c.at);
  else if (bg) m = c.background + (c.desk ? ' · desk' : '');
  else m = (c.working ? 'working' : c.failed ? 'failed · ' + ago(SIDE.now - c.at) : ago(SIDE.now - c.at));
  // The prompt cache, counting down while it is warm: the same hour the Discord
  // thread's "cache expires in ~5m" notice is about. Second on the line, so the
  // ellipsis takes the desk mark and the size first.
  const left = cacheLeft(c), ttl = left == null || c.working || bg || c.shelf === 'snoozed' || c.shelf === 'settled' ? ''
    : '<span class="ttl' + (left <= 10 ? ' soon' : '') + '" title="Prompt cache expires in ' + left + ' min; after that a reply re-reads the whole conversation"> · cache ' + left + 'm</span>';
  const tail = c.shelf === 'snoozed' || c.shelf === 'settled' || bg ? '' : (c.desk ? ' · desk' : '') + (c.tokens ? ' · ' + Math.round(c.tokens / 1000) + 'k' : '');
  const cls = 'conv' + (c.thread_id === S.tid ? ' on' : '') + (c.shelf === 'unread' ? ' unread' : '') + (c.dim ? ' dim' : '') + (SIDE.menu === c.thread_id ? ' menu' : '');
  return `<a class="${cls}" href="#${esc(c.thread_id)}" data-t="${esc(c.thread_id)}"><span class="sdot ${dot}" title="${esc(tip)}"></span>
     <div class="body"><div class="t">${esc(c.title)}</div><div class="m">${esc(m)}${ttl}${esc(tail)}</div></div>
     <button class="act done" data-do="${c.settled ? 'unsettle' : 'settle'}" title="${c.settled ? 'Unsettle (' + MOD + 'E)' : 'Settle (' + MOD + 'E)'}" tabindex="-1">${c.settled ? '↺' : '✓'}</button>
     <button class="act" title="Actions (right-click)" tabindex="-1">⋯</button></a>`;
}

async function loadList(){
  const d = await api('/api/desk/list?active=' + SIDE.active + '&settled=' + SIDE.settled + '&t=' + encodeURIComponent(S.tid || ''));
  if (!d.shelves) return;
  SIDE.now = d.now; SIDE.rows = {}; SIDE.order = [];
  let html = '', foot = '';
  const more = sh => sh.rows.length < sh.total ? '<button class="more" data-shelf="' + sh.key + '">Show more (' + (sh.total - sh.rows.length) + ')</button>' : '';
  d.shelves.forEach(sh => {
    if (!sh.total) return;
    if (sh.key === 'settled') {
      // Shut, its rows are out of j/k's reach as well as out of sight.
      let rows = '';
      sh.rows.forEach(c => { SIDE.rows[c.thread_id] = c; if (SETTLED_OPEN) SIDE.order.push(c.thread_id); rows += rowHtml(c); });
      foot = '<button class="shelf" onclick="toggleSettled()" title="Show or hide settled chats">' + esc(sh.title) + ' <i>' + sh.total + '</i><b>▾</b></button>'
        + '<div class="rows">' + rows + more(sh) + '</div>';
      return;
    }
    html += '<div class="shelf">' + esc(sh.title) + ' <i>' + sh.total + '</i></div>';
    sh.rows.forEach(c => { SIDE.rows[c.thread_id] = c; SIDE.order.push(c.thread_id); html += rowHtml(c); });
    html += more(sh);
  });
  if (d.current) SIDE.rows[d.current.thread_id] = d.current;
  if (INFO.d) infoDraw();              // the info pane reads this row (chats_info.py)
  $('#list').innerHTML = html || (foot ? '<div class="none">Nothing open.</div>' : '<div class="none">No conversations yet.</div>');
  const st = $('#settled'), keep = st.querySelector('.rows')?.scrollTop || 0;
  st.innerHTML = foot; st.classList.toggle('closed', !SETTLED_OPEN);
  if (st.querySelector('.rows')) st.querySelector('.rows').scrollTop = keep;
  const cur = SIDE.rows[S.tid];
  $('#top .title').textContent = cur ? cur.title : (S.tid ? 'conversation' : 'New conversation');
  const left = cacheLeft(cur), ce = $('#top .cache');
  ce.textContent = !S.tid || !cur || cur.working ? '' : left != null ? 'cache expires in ~' + left + 'm' : 'cache expired';
  ce.classList.toggle('soon', left != null && left <= 10);
}

// He has this thread in front of him: open, and the tab visible. A thread he
// just marked unread is held until he opens one again, or the next beat would
// mark it read under him.
function seenNow(){
  if (S.tid && S.tid !== SIDE.hold && tabOn('chats'))
    api('/api/desk/presence', {thread_id: S.tid, here: true, seen: true});
}

// ---- snooze presets, in his own timezone
function presets(){
  const now = new Date(), at = (d, h) => { const x = new Date(d); x.setHours(h, 0, 0, 0); return x; };
  const tom = new Date(now); tom.setDate(now.getDate() + 1);
  let eve = at(now, 18), eveL = 'Today 18:00';
  if (eve <= now) { eve = at(tom, 18); eveL = 'Tomorrow 18:00'; }
  const mon = new Date(now); mon.setDate(now.getDate() + (((8 - now.getDay()) % 7) || 7));
  return [['1 hour', +now + 36e5], ['3 hours', +now + 3 * 36e5], [eveL, +eve],
          ['Tomorrow 09:00', +at(tom, 9)], ['Monday 09:00', +at(mon, 9)]];
}

function closeMenu(){ $('#rowmenu')?.remove(); if (SIDE.menu) { document.querySelector('.conv.menu')?.classList.remove('menu'); SIDE.menu = ''; } }

function openMenu(tid, x, y){
  closeMenu();
  const c = SIDE.rows[tid]; if (!c) return;
  SIDE.menu = tid;
  document.querySelector('.conv[data-t="' + CSS.escape(tid) + '"]')?.classList.add('menu');
  const b = (label, key, fn) => { const e = document.createElement('button'); e.innerHTML = esc(label) + '<kbd>' + esc(key) + '</kbd>'; e.onclick = ev => { ev.stopPropagation(); fn(); }; return e; };
  const m = document.createElement('div'); m.id = 'rowmenu';
  const sep = () => { const s = document.createElement('div'); s.className = 'sep'; m.appendChild(s); };
  m.appendChild(b(c.pinned ? 'Unpin' : 'Pin', 'p', () => act(tid, c.pinned ? 'unpin' : 'pin')));
  m.appendChild(b(c.settled ? 'Unsettle' : 'Settle', 'e', () => act(tid, c.settled ? 'unsettle' : 'settle')));
  m.appendChild(b('Mark unread', 'u', () => act(tid, 'unread')));
  sep();
  const lab = document.createElement('div'); lab.className = 'lab'; lab.textContent = 'Snooze until'; m.appendChild(lab);
  presets().forEach(([l, t], i) => m.appendChild(b(l, String(i + 1), () => act(tid, 'snooze', t))));
  if (c.snoozed) m.appendChild(b('Unsnooze', '0', () => act(tid, 'unsnooze')));
  $('#tab-chats').appendChild(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(4, Math.min(x, innerWidth - r.width - 8)) + 'px';
  m.style.top = Math.max(4, Math.min(y, innerHeight - r.height - 8)) + 'px';
}

const ACT_SAID = {pin: 'Pinned', unpin: 'Unpinned', settle: 'Settled', unsettle: 'Unsettled',
                  snooze: 'Snoozed', unsnooze: 'Unsnoozed', unread: 'Marked unread'};
// The row answers at once: one that is leaving its shelf folds away and the
// toast shows before the server has replied, which then redraws the list. A
// refusal redraws it too, so a row folded in error comes back.
const ACT_MOVES = {settle: 1, unsettle: 1, snooze: 1, pin: 1, unpin: 1};
async function act(tid, action, until){
  closeMenu();
  if (!tid || !SIDE.rows[tid]) return;
  if (ACT_MOVES[action]) document.querySelector('.conv[data-t="' + CSS.escape(tid) + '"]')?.classList.add('gone');
  toast((ACT_SAID[action] || 'Done') + (action === 'snooze' ? ' until ' + shortWhen(until / 1000) : ''));
  const d = await api('/api/desk/mark', {thread_id: tid, action, until: until ? until / 1000 : undefined}).catch(() => ({}));
  if (!d.ok) { toast(d.error || 'That did not work'); loadList(); return; }
  SIDE.undo = {tid, state: d.before};
  if (action === 'unread') SIDE.hold = tid;
  if ($('#toast') && !$('#toast button')) { const u = document.createElement('button'); u.textContent = 'Undo'; u.onclick = undo; $('#toast').appendChild(u); }
  loadList();
}
async function undo(){
  const u = SIDE.undo; if (!u) return;
  SIDE.undo = null;
  const d = await api('/api/desk/mark', {thread_id: u.tid, action: 'restore', state: u.state});
  toast(d.ok ? 'Undone' : (d.error || 'Could not undo')); loadList();
}

function toast(text, canUndo){
  $('#toast')?.remove(); clearTimeout(SIDE.toastT);
  const t = document.createElement('div'); t.id = 'toast'; t.textContent = text;
  if (canUndo) { const u = document.createElement('button'); u.textContent = 'Undo'; u.onclick = undo; t.appendChild(u); }
  $('#tab-chats').appendChild(t);
  SIDE.toastT = setTimeout(() => t.remove(), 6000);
}

// Every shortcut holds Ctrl (⌘ on a Mac), so a key typed into the message box is
// always just a letter, and a stray letter with the box unfocused does nothing.
// Only ⌘ on a Mac: there Ctrl+E and Ctrl+K are the text box's own line keys. C is
// copy, so a new conversation is O.
const MAC = /Mac|iPhone|iPad/.test(navigator.userAgentData?.platform || navigator.platform || '');
const MOD = MAC ? '⌘' : 'Ctrl+';
const KEYS = [[MOD + 'J  /  Alt+↓', 'Next conversation'], [MOD + 'K  /  Alt+↑', 'Previous conversation'],
  [MOD + 'E', 'Settle or unsettle'], [MOD + 'P', 'Pin or unpin'], [MOD + 'S', 'Snooze: then 1–5, or 0 to unsnooze'],
  [MOD + 'U', 'Mark unread'], [MOD + 'O', 'New conversation'], [MOD + 'Z', 'Undo the last sidebar action (outside the message box)'],
  [MOD + '/', 'This list'], ['Esc', 'Close a menu, or leave the message box']];
function help(){
  if ($('#keys')) { $('#keys').remove(); return; }
  const o = document.createElement('div'); o.id = 'keys';
  o.innerHTML = '<div class="box"><h3>Shortcuts</h3>' + KEYS.map(([k, w]) => '<div><span>' + esc(w) + '</span><kbd>' + esc(k) + '</kbd></div>').join('')
    + '<p>They work while you type, too, except ' + MOD + 'Z, which undoes your typing there. Right-click a conversation for the same menu.</p></div>';
  o.onclick = () => o.remove();
  $('#tab-chats').appendChild(o);
}

function step(dir){
  const o = SIDE.order; if (!o.length) return;
  const i = o.indexOf(S.tid);
  const next = o[i < 0 ? (dir > 0 ? 0 : o.length - 1) : Math.max(0, Math.min(o.length - 1, i + dir))];
  if (next && next !== S.tid) { SIDE.keynav = true; document.activeElement?.blur(); location.hash = '#' + next; }
}

function sideKey(k){
  const c = SIDE.rows[S.tid];
  if (k === 'j') step(1);
  else if (k === 'k') step(-1);
  else if (k === 'o') $('#new').click();
  else if (k === 'z') undo();
  else if (k === '/') help();
  else if (!c) return false;
  else if (k === 'e') act(S.tid, c.settled ? 'unsettle' : 'settle');
  else if (k === 'p') act(S.tid, c.pinned ? 'unpin' : 'pin');
  else if (k === 'u') act(S.tid, 'unread');
  else if (k === 's') { const r = document.querySelector('.conv.on')?.getBoundingClientRect(); openMenu(S.tid, r ? r.right - 8 : 250, r ? r.top : 80); }
  else return false;
  return true;
}

document.addEventListener('keydown', e => {
  if (TAB.cur !== 'chats') return;      // the shortcuts belong to this tab
  const typing = !!(e.target.closest && e.target.closest('textarea,input,select,[contenteditable]'));
  if (e.key === 'Escape') {
    // Esc in the message box hands the keyboard to the shortcuts.
    if (!SIDE.menu && !$('#keys') && typing) e.target.blur();
    else if (!SIDE.menu && !$('#keys') && PEEK.d) unpeek();
    closeMenu(); $('#keys')?.remove(); return;
  }
  if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    e.preventDefault(); step(e.key === 'ArrowDown' ? 1 : -1); return;
  }
  // The snooze menu is open: its digits, wherever the focus is.
  if (SIDE.menu && !e.ctrlKey && !e.metaKey && !e.altKey && /^[0-5]$/.test(e.key)) {
    const tid = SIDE.menu, p = presets()[+e.key - 1];
    e.preventDefault();
    if (e.key === '0') { if (SIDE.rows[tid]?.snoozed) act(tid, 'unsnooze'); }
    else act(tid, 'snooze', p[1]);
    return;
  }
  const mod = MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
  if (!mod || e.altKey || e.shiftKey) return;
  const k = e.key.toLowerCase();
  if (k === 'z' && typing) return;      // the box's own undo
  // Ours even when there is nothing to act on, so ⌘S never saves the page or ⌘P prints it.
  if ('jkepsuoz/'.includes(k) && k.length === 1) { e.preventDefault(); sideKey(k); }
});

document.addEventListener('click', e => { if (!e.target.closest('#rowmenu')) closeMenu(); });
document.getElementById('side').addEventListener('click', e => {
  const more = e.target.closest('.more');
  if (more) { const k = more.dataset.shelf; SIDE[k] += SIDE_STEP[k]; loadList(); return; }
  const done = e.target.closest('.act.done');
  if (done) { e.preventDefault(); e.stopPropagation(); act(done.closest('.conv').dataset.t, done.dataset.do); return; }
  const btn = e.target.closest('.act');
  if (btn) {
    e.preventDefault(); e.stopPropagation();
    const tid = btn.closest('.conv').dataset.t;
    if (SIDE.menu === tid) { closeMenu(); return; }
    const r = btn.getBoundingClientRect(); openMenu(tid, r.right - 8, r.bottom + 2);
  }
});
document.getElementById('side').addEventListener('contextmenu', e => {
  const row = e.target.closest('.conv'); if (!row) return;
  e.preventDefault(); openMenu(row.dataset.t, e.clientX, e.clientY);
});
"""
