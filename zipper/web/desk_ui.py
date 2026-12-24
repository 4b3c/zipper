"""The desk page: markup, style and the chat script. Behaviour lives in `desk.py`.

The file browser and viewer are in `desk_files_ui.py`; the markdown renderer both
use is `MD` here. Plain JS with no build step, like the rest of the dashboard.
Text from a transcript or a file is never put on the page as HTML: `md()` escapes
first and then adds the few marks it understands.
"""
from .desk_files_ui import FILES_CSS, FILES_JS
from .desk_stream_ui import STREAM_CSS, STREAM_JS
from .desk_stats import CSS as STATS_CSS
from .desk_side_ui import SIDE_CSS, SIDE_JS
from .desk_graph_ui import GRAPH_CSS, GRAPH_JS

CSS = r"""
:root{--bg:#fbfaf8;--fg:#1c1a17;--dim:#6d675e;--line:#e2ded6;--card:#fff;--accent:#8c1d40;--warn:#b3541e;--ok:#3f6f4a;--me:#f1ece4;--sel:#e4dccf}
@media(prefers-color-scheme:dark){:root{--bg:#36383d;--fg:#e3e5e8;--dim:#b0b3b8;--line:#4a4d53;--card:#3f4147;--accent:#e98aa4;--warn:#e9a46e;--ok:#8cc598;--me:#45474d;--sel:#55585f}}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--fg);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;display:flex;flex-direction:column}
a{color:var(--accent)}
button{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button:hover{border-color:var(--dim)}
#bar{display:flex;align-items:center;gap:10px;padding:6px 12px;border-bottom:1px solid var(--line);flex:none}
#bar a.home{color:var(--dim);text-decoration:none;font-size:13px}
#bar b{margin-right:6px}
.toggles{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.toggles button{border:0;border-radius:0;background:none;color:var(--dim);padding:3px 14px;font-size:13px}
.toggles button + button{border-left:1px solid var(--line)}
.toggles button.on{background:var(--sel);color:var(--fg);font-weight:600}
#panes{flex:1;display:flex;min-height:0}
.pane{flex:1 1 0;display:flex;min-width:0;min-height:0}
body.c.f #files,body.c.g #graph,body.f.g #graph{border-left:1px solid var(--line)}
body:not(.c) #chats,body:not(.f) #files,body:not(.g) #graph{display:none}
#side,#fside{width:240px;flex:none;border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.shead{display:flex;align-items:center;gap:8px;padding:10px 12px 4px;min-height:40px}
.shead b{flex:1;font-size:13px;color:var(--dim);text-transform:uppercase;letter-spacing:.06em}
.shead button{padding:2px 10px;font-size:13px}
#list,#tree{overflow-y:auto;flex:1;padding:0 6px 12px}
#main{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#top{padding:10px 18px;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;min-height:46px}
#top .title{flex:1;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#top .state{font-size:13px;color:var(--dim)}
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
.msg.user img.att{display:block;max-width:min(100%,420px);max-height:320px;border-radius:6px;margin:6px 0;cursor:zoom-in}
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
@media(max-width:760px){#side{display:none}body.lists #side{display:flex;width:100%}body.lists #main{display:none}#menu{display:inline-block}}
"""

MD = r"""
function esc(s){return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

// Markdown, small: fences, inline marks, headings, lists and tasks, tables,
// quotes, rules, links, [[wikilinks]], and images relative to `opt.base` (a
// file's folder).
//
// **No rule ever sees another rule's output.** The text is escaped first, and
// every element a rule builds is swapped for a placeholder token at once, so a
// later rule cannot find a URL inside an attribute an earlier one wrote and
// split it open (a note's image alt text became an onerror handler that way).
// An attribute value must come from plain escaped text: a capture holding a
// token is refused, and NUL, the token marker, is stripped from the input.
// Only http(s) URLs become links or remote images.
function md(src, opt){
  opt = opt || {};
  const raw = (root, path) => '/api/files/raw?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path);
  const join = (dir, rel) => { const out = []; (dir ? dir.split('/') : []).concat(rel.split('/')).forEach(p => { if (p === '..') out.pop(); else if (p && p !== '.') out.push(p); }); return out.join('/'); };
  const unesc = t => t.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  const inl = t => {
    const toks = [];
    const put = h => '\u0000' + (toks.push(h) - 1) + '\u0000';
    const clean = v => !/\u0000/.test(v);
    let s = esc(String(t).replace(/\u0000/g, ''));
    s = s.replace(/`([^`\u0000]+)`/g, (m, c) => put(/^(~?\/|[\w.-]+\/)[^\s]*\.\w{1,6}(:\d+)?$|^\/[\w./ -]+$/.test(c)
          ? '<code class="path" data-p="' + c + '">' + c + '</code>' : '<code>' + c + '</code>'));
    s = s.replace(/!\[\[([^\]|\u0000]+)(\|[^\]\u0000]*)?\]\]/g, (m, n) => put('<a class="wiki" data-wiki="' + n + '">' + n + '</a>'));
    s = s.replace(/!\[([^\]]*)\]\(([^)\s\u0000]+)\)/g, (m, alt, u) => {
      if (!clean(alt)) return m;
      if (/^https?:\/\//.test(u)) return put('<img src="' + u + '" alt="' + alt + '">');
      if (opt.root && !/^[a-z]+:/i.test(u)) return put('<img src="' + esc(raw(opt.root, join(opt.base || '', unesc(u)))) + '" alt="' + alt + '">');
      return m;
    });
    s = s.replace(/\[\[([^\]|\u0000]+)\|([^\]]+)\]\]/g, (m, n, label) => put('<a class="wiki" data-wiki="' + n + '">' + label + '</a>'));
    s = s.replace(/\[\[([^\]\u0000]+)\]\]/g, (m, n) => put('<a class="wiki" data-wiki="' + n + '">' + n + '</a>'));
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s\u0000]+)\)/g, (m, label, u) => put('<a href="' + u + '" target="_blank" rel="noopener">' + label + '</a>'));
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)\u0000]+)/g, (m, pre, u) => pre + put('<a href="' + u + '" target="_blank" rel="noopener">' + u + '</a>'));
    s = s.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|[^*\w])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>');
    // Restore innermost-last: a link's label may hold an earlier token (`code` in a link).
    for (let n = 0; n < 4 && /\u0000/.test(s); n++) s = s.replace(/\u0000(\d+)\u0000/g, (m, i) => toks[+i]);
    return s.replace(/\u0000/g, '');
  };
  const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
  const out = []; const parts = String(src).split(/^```[^\n]*\n?/m);
  parts.forEach((chunk, i) => {
    if (i % 2) { out.push('<pre><code>' + esc(chunk.replace(/\n$/, '')) + '</code></pre>'); return; }
    // Lines are joined the way markdown joins them: a hard-wrapped paragraph is
    // one paragraph, and a wrapped bullet one bullet. A task's indented lines
    // are its description (the vault's task format), so they stay lines.
    let html = '', list = '', para = [], li = null;
    const flushP = () => { if (para.length) { html += '<p>' + inl(para.join(' ')) + '</p>'; para = []; } };
    const flushLi = () => { if (li) { html += li.open + inl(li.text.join(' ')) + li.sub.map(x => '<div class="sub">' + inl(x) + '</div>').join('') + '</li>'; li = null; } };
    const close = () => { flushP(); flushLi(); if (list) { html += '</' + list + '>'; list = ''; } };
    const item = (t, open, text, task) => { flushP(); flushLi(); if (list !== t) { if (list) html += '</' + list + '>'; html += '<' + t + '>'; list = t; } li = {open, text: [text], sub: [], task}; };
    const lines = chunk.split('\n');
    for (let k = 0; k < lines.length; k++) {
      const line = lines[k]; let m;
      if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[k + 1] || '') && (lines[k + 1] || '').includes('-')) {
        close(); html += '<table><tr>' + cells(line).map(c => '<th>' + inl(c) + '</th>').join('') + '</tr>';
        k += 2;
        while (k < lines.length && /^\s*\|/.test(lines[k])) { html += '<tr>' + cells(lines[k]).map(c => '<td>' + inl(c) + '</td>').join('') + '</tr>'; k++; }
        k--; html += '</table>'; continue;
      }
      const pad = n => n ? ' style="margin-left:' + Math.min(n, 12) * 6 + 'px"' : '';
      if ((m = line.match(/^(#{1,6})\s+(.*)/))) { close(); const n = Math.min(m[1].length, 4); html += '<h' + n + '>' + inl(m[2]) + '</h' + n + '>'; }
      else if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { close(); html += '<hr>'; }
      else if ((m = line.match(/^>\s?(.*)/))) { close(); html += '<blockquote>' + inl(m[1]) + '</blockquote>'; }
      else if ((m = line.match(/^(\s*)[-*]\s+\[([ xX])\]\s+(.*)/))) item('ul', '<li class="task"' + pad(m[1].length) + '>' + (m[2] === ' ' ? '☐ ' : '☑ '), m[3], true);
      else if ((m = line.match(/^(\s*)[-*+]\s+(.*)/))) item('ul', '<li' + pad(m[1].length) + '>', m[2], false);
      else if ((m = line.match(/^(\s*)\d+[.)]\s+(.*)/))) item('ol', '<li' + pad(m[1].length) + '>', m[2], false);
      else if (!line.trim()) { flushP(); flushLi(); }
      else if (li && /^\s{2,}\S/.test(line)) { if (li.task) li.sub.push(line.trim()); else li.text.push(line.trim()); }
      else if (li && !list) { para.push(line.trim()); }
      else { if (list) close(); para.push(line.trim()); }
    }
    close(); out.push(html);
  });
  return out.join('');
}
"""

JS = r"""
const $ = s => document.querySelector(s);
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

async function api(path, body){
  const r = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)} : {});
  if (r.status === 401 || r.redirected) { location.href = '/login?next=/desk'; return {}; }
  return r.json();
}

function ago(s){ if (s == null) return ''; if (s < 90) return 'now'; if (s < 5400) return Math.round(s/60)+'m'; if (s < 172800) return Math.round(s/3600)+'h'; return Math.round(s/86400)+'d'; }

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
    if (S.offset < 0) { S.stream.reset(); REVIEWS.length = 0; }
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
  S.tid = tid; S.sendErr = ''; S.offset = -1; S.start = null; S.tools = {}; S.pending = []; S.waiting = 0; S.waitEl = null; REVIEWS.length = 0;
  if (S.stream) S.stream.group = null;
  document.body.classList.remove('lists');
  $('#log .inner').innerHTML = tid ? '' : '<div class="empty">A new conversation opens its Discord thread silently when you send.<div id="stats"></div></div>';
  if (!tid) stats();
  topicPicker();
  $('#err').textContent = ''; $('#stop').style.display = 'none'; $('#top .state').textContent = '';
  S.background = ''; $('#status .inner').innerHTML = '';     // the old thread's rows, until this one polls
  SIDE.hold = ''; closeMenu();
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
setInterval(() => { if (document.visibilityState === 'visible' && !S.tid) stats(); }, 30000);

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

// Presence: a heartbeat every 15 seconds for as long as this page is open, in
// front or not. Leaving is the heartbeat stopping (tab closed, laptop shut);
// the server counts him gone after 90 seconds of silence.
// A beat while the tab is visible also says he has seen the thread (desk_side_ui.py).
function beat(){ if (S.tid) api('/api/desk/presence', {thread_id: S.tid, here: true, seen: document.visibilityState === 'visible' && S.tid !== SIDE.hold}); }

$('#box').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$('#box').addEventListener('input', () => { grow(); saveDraft(); });
$('#new').onclick = () => { history.pushState(null, '', '/desk'); openConv(''); };
$('#stop').onclick = () => api('/api/desk/send', {thread_id: S.tid, text: 'stop'});
$('#menu').onclick = () => document.body.classList.toggle('lists');
addEventListener('hashchange', () => { showPane('c', true); openConv(location.hash.slice(1)); });
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { poll(); seenNow(); } });

setInterval(() => { if (document.visibilityState === 'visible') poll(); }, 1200);
setInterval(() => { if (document.visibilityState === 'visible') loadList(); }, 6000);
setInterval(beat, 15000);
openConv(location.hash.slice(1));
"""


def page():
    return ('<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Desk · Zipper</title><style>%s</style></head><body class="c">'
            '<header id="bar"><a class="home" href="/" title="Dashboard">&larr;</a><b>Desk</b>'
            '<div class="toggles"><button data-pane="c" title="Show or hide the chats">Chats</button>'
            '<button data-pane="f" title="Show or hide the files">Files</button>'
            '<button data-pane="g" title="Show or hide the graph of the vault\'s links">Graph</button></div></header>'
            '<div id="panes">'
            '<section id="chats" class="pane">'
            '<aside id="side"><div class="shead"><b>Chats</b>'
            '<button id="help" title="Shortcuts (?)" onclick="help()">?</button>'
            '<button id="new" title="New conversation (c)">+ New</button></div>'
            '<div id="list"></div><div id="settled" class="closed"></div></aside>'
            '<main id="main"><div id="top"><button id="menu">&#9776;</button>'
            '<span class="title"></span><span class="state"></span>'
            '<button id="stop" style="display:none">Stop</button></div>'
            '<div id="log"><div class="inner"></div></div><div id="err"></div>'
            '<div id="status"><div class="inner"></div></div>'
            '<div id="compose"><div class="inner"><div id="topics"></div><div id="atts"></div>'
            '<textarea id="box" rows="1" placeholder="Message Zipper (paste or drop images)"></textarea>'
            '</div></div></main></section>'
            '<section id="files" class="pane">'
            '<aside id="fside"><div class="shead"><b>Files</b></div><div class="roots"></div>'
            '<div id="tree"></div></aside>'
            '<section id="view"><div class="vempty">Pick a file on the left.</div></section>'
            '</section>'
            '<section id="graph" class="pane"><canvas id="gcv"></canvas>'
            '<div class="gctl"><input id="gq" type="search" placeholder="Search files, or #tag">'
            '<span class="gcount"></span>'
            '<button id="glocal" title="Only the open file and what links to it">Local</button>'
            '<button id="gopt" title="Filters, groups and forces">&#9881;</button></div>'
            '<div id="gset"></div></section></div>'
            '<script>%s</script></body></html>') % (
                ''.join((CSS, FILES_CSS, STREAM_CSS, STATS_CSS, SIDE_CSS, GRAPH_CSS)),
                # The graph script reads the chat script's helpers and is read by the files script.
                ''.join((MD, STREAM_JS, SIDE_JS, JS, GRAPH_JS, FILES_JS)))
