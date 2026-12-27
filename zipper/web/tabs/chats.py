"""The Chats tab: every Discord-thread conversation, live. Behaviour lives in `desk.py`.

The sidebar is `chats_side.py`, the blocks a transcript is drawn as are
`chats_stream.py` (and `chats_agents.py` for subagents), the empty page's status
panel is `desk_stats.py`. A path or [[link]] clicked in a message opens in the
peek pane, beside the conversation and inside the chat's own width, with a
divider to drag; **Files** there opens it in the Files tab. Helpers (`$`, `api`,
`md`, the file renderer) are `common.py`'s.

He is present for a thread while this tab is in front and the thread is open:
the heartbeat runs only then, and leaving the tab says so at once, so a reply
that lands while he is on another tab pings his phone (`deskstate.py`).
"""
from .chats_stream import STREAM_CSS, STREAM_JS
from .chats_info import INFO_CSS, INFO_JS
from ..desk_stats import CSS as STATS_CSS
from .chats_side import SIDE_CSS, SIDE_JS

CSS = r"""
body{display:flex;font-size:16px;min-height:0}
a{color:var(--accent)}
#side{width:240px;flex:none;border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.shead{display:flex;align-items:center;gap:8px;padding:10px 12px 4px;min-height:40px}
.shead b{flex:1;font-size:13px;color:var(--dim);text-transform:uppercase;letter-spacing:.06em}
.shead button{padding:2px 10px;font-size:13px}
#list{overflow-y:auto;flex:1;padding:0 6px 12px}
#chatwrap{flex:1;display:flex;min-width:0;min-height:0}
/* The peek pane: a file beside the conversation, sharing the chat's width. */
#peekbar{flex:none;width:9px;margin:0 -4px;cursor:col-resize;position:relative;z-index:2;touch-action:none}
#peekbar:before{content:'';position:absolute;left:4px;top:0;bottom:0;width:1px;background:var(--line)}
#peekbar:hover:before,#peekbar.drag:before{background:var(--dim);width:3px;left:3px}
#peek{flex:none;width:50%;min-width:220px;max-width:calc(100% - 300px);display:flex;flex-direction:column;min-height:0}
#chatwrap.drag{user-select:none}
#chatwrap.drag iframe{pointer-events:none}
#chatwrap:not(.peeking) #peekbar,#chatwrap:not(.peeking) #peek{display:none}
@media(max-width:760px){#chatwrap.peeking #main{display:none}#chatwrap.peeking #peek{width:100%;max-width:none}
  #peekbar{display:none!important}}
#main{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#top{padding:10px 18px;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;min-height:46px}
#top .title{flex:1;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#top .state{font-size:13px;color:var(--dim)}
#top .cache{font-size:13px;color:var(--dim);white-space:nowrap}
#top .cache.soon{color:var(--warn)}
#log{flex:1;overflow-y:auto;padding:16px 18px 24px;overflow-anchor:none}
#log .inner{max-width:860px;margin:0 auto}
.msg{margin:14px 0}
.msg.user{background:var(--me);border-radius:10px;padding:8px 12px;white-space:pre-wrap;word-wrap:break-word}
.msg.user.pending{opacity:.55}
#think{display:flex;gap:5px;padding:6px 2px;margin:10px 0}
#think i{width:7px;height:7px;border-radius:50%;background:var(--dim);animation:think 1.2s ease-in-out infinite}
#think i:nth-child(2){animation-delay:.15s}
#think i:nth-child(3){animation-delay:.3s}
@keyframes think{0%,80%,100%{opacity:.2;transform:translateY(0)}40%{opacity:1;transform:translateY(-3px)}}
.msg.user.wake{background:none;border:1px dashed var(--line);color:var(--dim);font-size:13px}
.msg img.att{display:block;max-width:min(100%,420px);max-height:320px;border-radius:6px;margin:6px 0;cursor:zoom-in}
.msg.assistant{word-wrap:break-word}
.msg p,.md p{margin:.5em 0}
.msg pre,.tool pre,.md pre{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 10px;overflow-x:auto;font:12.5px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre}
.msg code,.md code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--card);border:1px solid var(--line);border-radius:4px;padding:0 3px}
.msg pre code,.md pre code{border:0;padding:0;background:none}
code.path{cursor:pointer;text-decoration:underline dotted var(--dim)}
.msg h1,.msg h2,.msg h3,.msg h4{font-size:15px;margin:.9em 0 .3em}
.msg ul,.msg ol,.md ul,.md ol{padding-left:1.4em;margin:.4em 0}
.msg table,.md table{border-collapse:collapse;margin:.6em 0;font-size:14px;display:block;overflow-x:auto}
.msg th,.msg td,.md th,.md td{border:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}
.msg li.task,.md li.task{list-style:none;margin-left:-1.1em}
.msg .sub,.md .sub{color:var(--dim);font-size:14px}
.msg blockquote,.md blockquote{margin:.5em 0;padding-left:10px;border-left:3px solid var(--line);color:var(--dim)}
.tool{margin:4px 0;font-size:13px;color:var(--dim)}
.tool summary{cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;list-style:none}
.tool summary::-webkit-details-marker{display:none}
.tool summary b{color:var(--fg);font-weight:600}
.tool .err{color:var(--warn)}
.tool pre{max-height:360px;overflow:auto;white-space:pre-wrap}
#err{color:var(--warn);font-size:13px;padding:0 18px}
#status{border-top:1px solid var(--line);padding:6px 18px 0;font-size:13px;color:var(--dim)}
#status:has(.inner:empty){display:none}
#status .inner{max-width:860px;margin:0 auto;display:flex;flex-direction:column;gap:2px}
#status .row{display:flex;gap:8px;align-items:center;min-width:0}
#status .row span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
#status .row b{font-weight:600;color:var(--fg);flex:none}
#status .dot{display:block;width:8px;height:8px;box-sizing:border-box;border-radius:50%;flex:none;border:1.5px solid var(--dim)}
#status .on .dot{border:0;background:var(--ok);animation:statusbeat 1.2s ease-in-out infinite}
#status .on.tester .dot{background:var(--accent)}
#status .on span{color:var(--fg)}
@keyframes statusbeat{0%,100%{opacity:.55}50%{opacity:1}}
#compose{padding:8px 18px 14px}
#compose .inner{max-width:860px;margin:0 auto}
#topics{display:flex;gap:6px;flex-wrap:wrap;align-items:center;font-size:13px;color:var(--dim);margin-bottom:8px}
#topics:empty{display:none}
#topics button{font:inherit;color:var(--dim);background:none;border:1px solid var(--line);border-radius:999px;padding:2px 10px;cursor:pointer}
#topics button:hover{color:var(--fg)}
#topics button.on{color:var(--fg);background:var(--line);border-color:var(--dim)}
#atts{display:flex;gap:8px;flex-wrap:wrap}
#atts:not(:empty){margin-bottom:8px}
.chip{position:relative}
.chip img{height:64px;border-radius:6px;border:1px solid var(--line);display:block}
.chip span{display:block;font-size:12px;color:var(--dim);padding:20px 10px;border:1px solid var(--line);border-radius:6px}
.chip b{position:absolute;top:-6px;right:-6px;background:var(--fg);color:var(--bg);border-radius:50%;width:18px;height:18px;font-size:12px;line-height:18px;text-align:center;cursor:pointer}
#box{width:100%;resize:none;font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:10px;padding:9px 12px;max-height:40vh;min-height:42px;display:block}
#box:focus{outline:none;border-color:var(--dim)}
#compose.drop #box{border-color:var(--accent);border-style:dashed}
.empty{color:var(--dim);text-align:center;margin-top:12vh}
#menu{display:none}
@media(max-width:760px){#side{display:none}body.lists #side{display:flex;width:100%}body.lists #chatwrap{display:none}#menu{display:inline-block}}
"""

JS = r"""
const S = {stream: null, sendErr: '', tid: '', offset: -1, tools: {}, pending: [], running: false, busy: false, atts: [], waiting: 0, topic: ''};

// Busy: a turn is running, or he sent a message whose turn has not been seen
// yet. The second is what makes Enter answer at once -- the server needs a few
// seconds to start `claude -p`, and until then `running` is still false. It
// ends when the turn is seen running, or its echo has landed (the pending bubble
// is gone) with no turn running -- one that started and ended between polls --
// or on an error, or after WAIT_MAX with none of those.
const WAIT_MAX = 30000;
function busy(running){
  if (running || S.sendErr) S.waiting = 0;
  if (S.waiting && Date.now() - S.waiting > WAIT_MAX) S.waiting = 0;
  const on = !!(running || S.waiting);
  $('#top .state').textContent = on ? 'working…' : '';
  $('#stop').style.display = running ? '' : 'none';
  status(running, on);
  let t = $('#think');
  if (!on) { t?.remove(); return; }
  if (!t) { t = document.createElement('div'); t.id = 'think'; t.title = 'Working'; t.innerHTML = '<i></i><i></i><i></i>'; }
  $('#log .inner').appendChild(t);         // always last, below anything new
}
const ATTACH = 'attached file saved here: ';

// ---- the status line above the composer: always says what is happening now.
// One row for this conversation's turn, and one per thing still running for it
// after the turn (a code review's tester, a subagent, a watched command), so a
// glance at the bottom of the page answers "is anything working?" without
// scrolling to find a block.
function doing(stream, latest){
  // The newest tool call that has not returned (or, with `latest`, the newest
  // at all: a tester's calls are often over between two polls).
  const open = Object.values(stream?.tools || {}).filter(t => latest || !t.done);
  const t = open[open.length - 1];
  if (!t) return '';
  const it = t.it, s = it.summary || '';
  if (t.agent) return 'Agent: ' + (s || 'working');
  if (it.name === 'Bash') return 'Running: ' + (s || 'a command');
  const v = {Read: 'Reading', Edit: 'Editing', Write: 'Writing', Grep: 'Searching', Glob: 'Searching',
             WebFetch: 'Fetching', WebSearch: 'Searching the web'}[it.name];
  const file = /^\//.test(s) ? s.split('/').pop() : s;
  return (v || it.name) + (file ? ' ' + file : '');
}
function status(running, on){
  const rows = [];
  if (running) rows.push(['on', 'Zipper', doing(S.stream) || 'Thinking…']);
  else if (on) rows.push(['on', 'Zipper', 'Starting…']);
  let review = false;
  REVIEWS.filter(r => !r.done && r.label).forEach(r => {
    review = true;
    const now = r.stage === 'tester' ? doing(r.stream, true) : '';
    rows.push(['on tester', 'Tester', 'round ' + r.round + ' · ' + r.label + (now ? ' · ' + now : '')]);
  });
  // The server's view, for what this page has no block for (a review asked
  // for further up than has loaded, a subagent, a watched command).
  if (S.background && !(review && /^reviewing/.test(S.background)))
    rows.push(['on tester', /^reviewing/.test(S.background) ? 'Tester' : 'Background', S.background]);
  if (!rows.length) rows.push(['', 'Zipper', 'Idle']);
  $('#status .inner').innerHTML = rows.map(([c, who, what]) =>
    '<div class="row ' + c + '"><i class="dot"></i><b>' + esc(who) + '</b><span title="' + esc(what) + '">' + esc(what) + '</span></div>').join('');
}

function atBottom(){ const l = $('#log'); return l.scrollHeight - l.scrollTop - l.clientHeight < 80; }

async function poll(){
  if (!S.tid || S.busy) return;
  S.busy = true;
  const tid = S.tid;
  try {
    const d = await api('/api/desk/log?t=' + encodeURIComponent(tid) + '&after=' + S.offset);
    if (tid !== S.tid || !d.items) return;
    const stick = atBottom() || S.offset < 0;
    S.stream = S.stream || new Stream($('#log .inner'));
    S.stream.session = d.session;
    if (S.offset < 0) { S.stream.reset(); REVIEWS.length = 0; SECRETS.length = 0; }
    d.items.forEach(it => S.stream.add(it));
    S.offset = d.offset;
    if (d.start != null && S.start == null) {
      S.start = d.start; edge();
      // The tail can be mostly tool output that draws next to nothing, leaving
      // nothing to scroll and so no scroll event: fill the view from here.
      if ($('#log').scrollTop < 300) setTimeout(earlier, 0);
    }
    S.pending.forEach(p => $('#log .inner').appendChild(p.el));
    if (stick && (d.items.length || S.pending.length)) $('#log').scrollTop = 1e9;
    if (S.running && !d.running) seenNow();      // a reply landed while he watched
    S.running = d.running;
    S.background = d.background || '';
    if (d.error || (S.waitEl && !S.waitEl.isConnected && !d.running)) S.waiting = 0;
    busy(d.running);
    $('#err').textContent = S.sendErr || (d.error ? 'Not delivered: ' + d.error : '');
  } catch (e) {} finally { S.busy = false; }
}

// ---- scrolling up: a long conversation is loaded from its end, a chunk at a time
function edge(note){
  const inner = $('#log .inner'); let e = inner.querySelector(':scope > .edge');
  if (!e) { e = document.createElement('div'); e.className = 'edge'; inner.prepend(e); }
  e.textContent = note || (S.start > 0 ? 'Scroll up for earlier messages' : 'Start of the conversation');
}
// `#log` has `overflow-anchor: none`: earlier() keeps the reader's place itself,
// and the browser's own anchoring on top of that moved the page twice as far.
async function earlier(){
  if (!S.tid || S.loadingUp || !(S.start > 0)) return;
  if (Date.now() - (S.upFailed || 0) < 5000) return;     // a failed load waits before trying again
  S.loadingUp = true;
  let ok = false;
  const tid = S.tid, log = $('#log'), inner = $('#log .inner');
  try {
    const d = await api('/api/desk/log?t=' + encodeURIComponent(tid) + '&before=' + S.start);
    if (tid !== S.tid || d.start == null) return;
    // The server always moves back; if it ever does not, stop rather than ask again forever.
    if (d.start >= S.start) { S.start = 0; edge('Could not load earlier messages'); return; }
    const box = document.createElement('div'), st = new Stream(box);
    (d.items || []).forEach(it => st.add(it));
    st.settle();
    const h = log.scrollHeight, first = inner.querySelector(':scope > .edge');
    const at = first ? first.nextSibling : inner.firstChild;   // fixed once, so order holds
    while (box.firstChild) inner.insertBefore(box.firstChild, at);
    log.scrollTop += log.scrollHeight - h;
    S.start = d.start; edge(); ok = true;
  } catch (e) { S.upFailed = Date.now(); } finally { S.loadingUp = false; }
  // A chunk of nothing but tool noise draws nothing; keep going until something shows.
  if (ok && S.tid === tid && log.scrollTop < 300 && S.start > 0) earlier();
}
$('#log').addEventListener('scroll', () => { if ($('#log').scrollTop < 300) earlier(); }, {passive: true});

// What he has typed and not sent stays in the box across reloads and thread
// switches: one draft per thread in localStorage ('new' for a conversation not
// yet started), saved as he types and dropped once it is sent.
function draftKey(tid){ return 'desk.draft.' + (tid || 'new'); }
function saveDraft(){
  if (S.draftFor == null) return;
  const v = $('#box').value;
  try { if (v.trim()) localStorage.setItem(draftKey(S.draftFor), v); else localStorage.removeItem(draftKey(S.draftFor)); } catch (e) {}
}
function loadDraft(tid){
  saveDraft();
  S.draftFor = tid || '';
  let v = ''; try { v = localStorage.getItem(draftKey(tid)) || ''; } catch (e) {}
  $('#box').value = v; grow();
}

function openConv(tid){
  if (S.draftFor !== (tid || '')) loadDraft(tid);
  S.tid = tid; S.sendErr = ''; S.offset = -1; S.start = null; S.tools = {}; S.pending = []; S.waiting = 0; S.waitEl = null; REVIEWS.length = 0; SECRETS.length = 0;
  if (S.stream) S.stream.group = null;
  CHATS.classList.remove('lists');
  $('#log .inner').innerHTML = tid ? '' : '<div class="empty">A new conversation opens its Discord thread silently when you send.<div id="stats"></div></div>';
  if (!tid) stats();
  topicPicker();
  $('#err').textContent = ''; $('#stop').style.display = 'none'; $('#top .state').textContent = '';
  S.background = ''; $('#status .inner').innerHTML = '';     // the old thread's rows, until this one polls
  SIDE.hold = ''; closeMenu();
  INFO.d = null; infoDraw(); infoLoad();
  loadList(); poll(); beat();
  // Moving with j/k keeps the keyboard on the list; anything else is about to type.
  if (!SIDE.keynav) $('#box').focus();
  SIDE.keynav = false;
}

// ---- the empty page: plan usage, the box and its services (desk_stats.py)
async function stats(){
  const el = $('#stats'); if (!el || S.tid) return;
  try { const d = await (await fetch('/api/desk/stats')).json(); if ($('#stats') === el) el.innerHTML = d.html || ''; } catch (e) {}
}
setInterval(() => { if (tabOn('chats') && !S.tid) stats(); }, 30000);

// ---- topic: a new conversation can open in a topic's channel, with its context
// (desk.py `send`). Only offered before the first message; after that the
// conversation is what it is.
async function topicPicker(){
  const el = $('#topics'); el.innerHTML = '';
  if (S.tid) return;
  let names = [];
  try { names = (await (await fetch('/api/desk/topics')).json()).topics || []; } catch (e) {}
  if (S.tid || !names.length) return;
  if (!names.includes(S.topic)) S.topic = '';
  el.innerHTML = '<span>Topic</span>' + ['', ...names].map(n =>
    '<button data-t="' + esc(n) + '"' + (n === S.topic ? ' class="on"' : '') + '>' + (n ? esc(n) : 'general') + '</button>').join('');
}
$('#topics').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  S.topic = b.dataset.t; $('#topics').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
  $('#box').focus();
});

// ---- attachments: paste or drop, saved on the box, sent as Discord's are
async function attach(file){
  const chip = document.createElement('div'); chip.className = 'chip';
  chip.innerHTML = file.type.startsWith('image/') ? '<img>' : '<span></span>';
  if (file.type.startsWith('image/')) chip.querySelector('img').src = URL.createObjectURL(file);
  else chip.querySelector('span').textContent = file.name;
  const x = document.createElement('b'); x.textContent = '×'; chip.appendChild(x);
  $('#atts').appendChild(chip);
  const a = {chip, path: '', ready: null};
  a.ready = fetch('/api/desk/upload', {method: 'POST', headers: {'X-Name': encodeURIComponent(file.name || 'pasted.png')}, body: file})
    // A refusal from nginx (413) is an HTML page, not JSON; it must still say why.
    .then(r => r.json().catch(() => ({ok: false, error: r.status === 413 ? 'too large' : 'HTTP ' + r.status})))
    .catch(e => ({ok: false, error: String(e.message || e)}))
    .then(d => { if (d.ok) a.path = d.path; else { chip.remove(); S.atts = S.atts.filter(z => z !== a); S.sendErr = $('#err').textContent = 'Upload failed: ' + (d.error || ''); } });
  x.onclick = () => { chip.remove(); S.atts = S.atts.filter(z => z !== a); };
  S.atts.push(a);
}
$('#box').addEventListener('paste', e => {
  const fs = [...(e.clipboardData?.files || [])];
  if (fs.length) { e.preventDefault(); fs.forEach(attach); }
});
['dragover', 'dragenter'].forEach(t => $('#compose').addEventListener(t, e => { e.preventDefault(); $('#compose').classList.add('drop'); }));
['dragleave', 'drop'].forEach(t => $('#compose').addEventListener(t, () => $('#compose').classList.remove('drop')));
$('#compose').addEventListener('drop', e => { e.preventDefault(); [...e.dataTransfer.files].forEach(attach); });

async function send(){
  // One send at a time: opening a new thread waits on Discord, and a second
  // Enter meanwhile used to open a second thread.
  if (S.sending) return;
  S.sending = true;
  try { await sendNow(); } finally { S.sending = false; }
}

async function sendNow(){
  const box = $('#box'), typed = box.value.trim(), from = S.tid || '';
  if (!typed && !S.atts.length) return;
  await Promise.all(S.atts.map(a => a.ready));
  const paths = S.atts.map(a => a.path).filter(Boolean);
  const text = [typed, paths.map(p => ATTACH + p).join('\n')].filter(Boolean).join('\n\n');
  if (!text) return;
  const atts = S.atts; S.atts = []; $('#atts').innerHTML = '';
  // Clear the draft it was typed in, not whatever box is in front now: he may
  // have switched threads while the uploads finished.
  if (S.draftFor === from || S.tid === from) { box.value = ''; grow(); }
  try { localStorage.removeItem(draftKey(from)); } catch (e) {}
  const el = document.createElement('div'); el.className = 'msg user pending'; userBody(el, text);
  const stopping = /^stop$/i.test(text);
  if (S.tid === from) {
    $('#log .inner').querySelector('.empty')?.remove();
    $('#log .inner').appendChild(el);
    if (!stopping) { S.sendErr = ''; S.waiting = Date.now(); S.waitEl = el; busy(S.running); }
    $('#log').scrollTop = 1e9;
  }
  // `from`, not S.tid: he may have switched threads while the uploads finished.
  const d = await api('/api/desk/send', {thread_id: from, text, topic: from ? '' : S.topic});
  if (!d.ok) {
    el.remove();
    // Unsent goes back to its own thread's draft, wherever he is now.
    if (S.draftFor === from) { box.value = typed; grow(); saveDraft(); }
    else { try { localStorage.setItem(draftKey(from), typed); } catch (e) {} }
    if (S.draftFor === from) atts.forEach(a => { $('#atts').appendChild(a.chip); S.atts.push(a); });
    S.sendErr = $('#err').textContent = d.error || 'not sent';
    if (S.tid === from) busy(S.running);
    return;
  }
  S.sendErr = '';
  if (d.note) { el.remove(); S.sendErr = $('#err').textContent = d.note; if (S.tid === from) busy(S.running); return; }
  if (/^stop$/i.test(text)) { el.remove(); }
  // The server has already moved the row (a settled thread comes back): show it
  // now rather than at the next six-second refresh.
  if (from || S.tid !== from) { if (S.tid === from) S.pending.push({text, el}); loadList(); return; }
  // The new conversation has a thread now, and what he types next is its draft.
  try { localStorage.removeItem(draftKey('')); } catch (e) {}
  S.draftFor = d.thread_id; saveDraft();
  S.topic = ''; $('#topics').innerHTML = '';
  // A repeat of a message that already opened a thread: go to that one.
  if (d.dup) { el.remove(); S.tid = d.thread_id; S.offset = -1; history.replaceState(null, '', '#' + d.thread_id); S.pending = []; loadList(); return; }
  S.tid = d.thread_id; S.offset = -1; history.replaceState(null, '', '#' + d.thread_id); S.pending = [{text, el}]; S.waiting = Date.now(); loadList();
}

function grow(){ const b = $('#box'); b.style.height = 'auto'; b.style.height = Math.min(b.scrollHeight, innerHeight * .4) + 'px'; }

// Presence: a heartbeat every 15 seconds while this tab is the one in front,
// whether or not the browser window is. Another tab of the app is leaving, and
// says so at once (the hook below); closing the page is the heartbeat stopping,
// counted after 90 seconds of silence.
// A beat while the window is visible also says he has seen the thread (chats_side.py).
function beat(){ if (S.tid && TAB.cur === 'chats') api('/api/desk/presence', {thread_id: S.tid, here: true, seen: document.visibilityState === 'visible' && S.tid !== SIDE.hold}); }

$('#box').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$('#box').addEventListener('input', () => { grow(); saveDraft(); });
$('#new').onclick = () => { history.pushState({tab: 'chats'}, '', '/chats'); openConv(''); };
$('#stop').onclick = () => api('/api/desk/send', {thread_id: S.tid, text: 'stop'});
$('#menu').onclick = () => CHATS.classList.toggle('lists');
addEventListener('hashchange', () => { if (TAB.cur === 'chats') openConv(location.hash.slice(1)); });
document.addEventListener('visibilitychange', () => { if (tabOn('chats')) { poll(); seenNow(); } });

setInterval(() => { if (tabOn('chats')) poll(); }, 1200);
setInterval(() => { if (tabOn('chats')) loadList(); }, 6000);
setInterval(beat, 15000);

// ---- the peek pane: a file clicked in the chat, beside it
const PEEK = {d: null};
async function peek(at){
  if (at.error) { S.sendErr = $('#err').textContent = at.error; return; }
  const d = await readFile(at.root, at.path);
  if (d.error) { S.sendErr = $('#err').textContent = 'Could not open ' + at.path + ': ' + d.error; return; }
  PEEK.d = d;
  $('#peek').innerHTML = fileHead(d, '<button data-pk="files" title="Open it in the Files tab">Files</button>'
    + (d.kind !== 'secret' ? '<button data-pk="raw" title="Open in a new browser tab">↗</button>' : '')
    + '<button data-pk="chat" title="Put this path in your message">→ chat</button>'
    + '<button data-pk="close" title="Close (Esc)">×</button>') + fileBody(d);
  $('#chatwrap').classList.add('peeking');
}
function unpeek(){ PEEK.d = null; $('#chatwrap').classList.remove('peeking'); $('#peek').innerHTML = ''; }
function insertPath(p){
  const box = $('#box'), at = box.selectionStart ?? box.value.length;
  const ins = (at && !/\s$/.test(box.value.slice(0, at)) ? ' ' : '') + p + ' ';
  box.value = box.value.slice(0, at) + ins + box.value.slice(at); grow(); saveDraft(); box.focus();
}
$('#peek').addEventListener('click', e => {
  const b = e.target.closest('[data-pk]'), d = PEEK.d; if (!b || !d) return;
  const k = b.dataset.pk;
  if (k === 'close') unpeek();
  else if (k === 'files') tabShow('files', {open: {root: d.root, path: d.path}});
  else if (k === 'raw') window.open(rawUrl(d.root, d.path), '_blank');
  else if (k === 'chat') insertPath(d.abs);
});
// The divider: drag to share the width; where it was left is kept per browser.
{
  const bar = $('#peekbar'), pane = $('#peek'), wrap = $('#chatwrap');
  const w = localStorage.getItem('chats.peekw'); if (w) pane.style.width = w;
  bar.addEventListener('pointerdown', e => {
    e.preventDefault(); bar.setPointerCapture(e.pointerId); bar.classList.add('drag'); wrap.classList.add('drag');
    const r = wrap.getBoundingClientRect();
    const move = ev => { pane.style.width = Math.min(80, Math.max(20, (r.right - ev.clientX) / r.width * 100)).toFixed(1) + '%'; };
    bar.addEventListener('pointermove', move);
    bar.addEventListener('pointerup', () => {
      bar.removeEventListener('pointermove', move); bar.classList.remove('drag'); wrap.classList.remove('drag');
      localStorage.setItem('chats.peekw', pane.style.width);
    }, {once: true});
  });
}

const CHATS = $('#tab-chats');
TAB.hooks.chats = {
  // Back in front: catch up at once, and he is here again.
  show(arg){
    const h = location.hash.slice(1);
    if (h !== S.tid) openConv(h); else { poll(); loadList(); beat(); seenNow(); }
    if (arg && arg.insert) insertPath(arg.insert);
  },
  // Gone to another tab: not here for this thread any more, from now.
  hide(){ if (S.tid) api('/api/desk/presence', {thread_id: S.tid, here: false}); },
  file(at){ peek(at); },
  url(){ return '/chats' + (S.tid ? '#' + S.tid : ''); },
};
openConv(location.hash.slice(1));
"""


HTML = ('<aside id="side"><div class="shead"><b>Chats</b>'
        '<button id="help" title="Shortcuts (?)" onclick="help()">?</button>'
        '<button id="new" title="New conversation (Ctrl/⌘+O)">+ New</button></div>'
        '<div id="list"></div><div id="settled" class="closed"></div></aside>'
        '<div id="chatwrap"><main id="main"><div id="top"><button id="menu">&#9776;</button>'
        '<span class="title"></span><span class="cache" title="The prompt cache: a reply before it expires is cheap; after, the whole conversation is re-read"></span><span class="state"></span>'
        '<button id="stop" style="display:none">Stop</button>'
        '<button id="infobtn" title="Info about this conversation" onclick="infoToggle()">ⓘ</button></div>'
        '<div id="log"><div class="inner"></div></div><div id="err"></div>'
        '<div id="status"><div class="inner"></div></div>'
        '<div id="compose"><div class="inner"><div id="topics"></div><div id="atts"></div>'
        '<textarea id="box" rows="1" placeholder="Message Zipper (paste or drop images)"></textarea>'
        '</div></div></main><div id="peekbar" title="Drag to resize"></div>'
        '<section id="peek" class="fview"></section><aside id="info"></aside></div>')


TITLE = 'Chats · Zipper'


def render(query=''):
    """(css, html, js) for the shell; the markup never depends on the query."""
    return CSS + STREAM_CSS + STATS_CSS + SIDE_CSS + INFO_CSS, HTML, STREAM_JS + SIDE_JS + INFO_JS + JS
