"""The desk page: markup, style and the chat script. Behaviour lives in `desk.py`.

The file browser and viewer are in `desk_files_ui.py`; the markdown renderer both
use is `MD` here. Plain JS with no build step, like the rest of the dashboard.
Text from a transcript or a file is never put on the page as HTML: `md()` escapes
first and then adds the few marks it understands.
"""
from .desk_files_ui import FILES_CSS, FILES_JS

CSS = r"""
:root{--bg:#fbfaf8;--fg:#1c1a17;--dim:#6d675e;--line:#e2ded6;--card:#fff;--accent:#8c1d40;--warn:#b3541e;--ok:#3f6f4a;--me:#f1ece4}
@media(prefers-color-scheme:dark){:root{--bg:#171614;--fg:#ece8e1;--dim:#989186;--line:#2f2c28;--card:#1e1d1a;--accent:#e0708f;--warn:#e0965c;--ok:#7fb98b;--me:#26231f}}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;display:flex}
a{color:var(--accent)}
#side{width:270px;flex:none;border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
#side header{display:flex;align-items:center;gap:8px;padding:12px 12px 6px}
#side header a.home{color:var(--dim);text-decoration:none;font-size:13px}
#side header b{flex:1}
.tabs{display:flex;gap:4px;padding:0 12px 8px}
.tabs button{flex:1;padding:3px 0;font-size:13px;color:var(--dim)}
.tabs button.on{color:var(--fg);border-color:var(--dim)}
button{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button:hover{border-color:var(--dim)}
#list,#tree{overflow-y:auto;flex:1;padding:0 6px 12px}
.day{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);padding:12px 8px 3px}
.conv{display:block;padding:6px 8px;border-radius:6px;cursor:pointer;color:var(--fg);text-decoration:none}
.conv:hover{background:var(--me)}
.conv.on{background:var(--me);box-shadow:inset 3px 0 0 var(--accent)}
.conv .t{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px}
.conv .m{font-size:12px;color:var(--dim)}
.conv .run{color:var(--ok)}
#main{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#top{padding:10px 18px;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;min-height:46px}
#top .title{flex:1;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#top .state{font-size:13px;color:var(--dim)}
#log{flex:1;overflow-y:auto;padding:16px 18px 24px}
#log .inner{max-width:860px;margin:0 auto}
.msg{margin:14px 0}
.msg.user{background:var(--me);border-radius:10px;padding:8px 12px;white-space:pre-wrap;word-wrap:break-word}
.msg.user.pending{opacity:.55}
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
.msg blockquote,.md blockquote{margin:.5em 0;padding-left:10px;border-left:3px solid var(--line);color:var(--dim)}
.tool{margin:4px 0;font-size:13px;color:var(--dim)}
.tool summary{cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;list-style:none}
.tool summary::-webkit-details-marker{display:none}
.tool summary b{color:var(--fg);font-weight:600}
.tool .err{color:var(--warn)}
.tool pre{max-height:360px;overflow:auto;white-space:pre-wrap}
#err{color:var(--warn);font-size:13px;padding:0 18px}
#compose{border-top:1px solid var(--line);padding:10px 18px 14px}
#compose .inner{max-width:860px;margin:0 auto}
#atts{display:flex;gap:8px;flex-wrap:wrap}
#atts:not(:empty){margin-bottom:8px}
.chip{position:relative}
.chip img{height:64px;border-radius:6px;border:1px solid var(--line);display:block}
.chip span{display:block;font-size:12px;color:var(--dim);padding:20px 10px;border:1px solid var(--line);border-radius:6px}
.chip b{position:absolute;top:-6px;right:-6px;background:var(--fg);color:var(--bg);border-radius:50%;width:18px;height:18px;font-size:12px;line-height:18px;text-align:center;cursor:pointer}
#box{width:100%;resize:none;font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:10px;padding:9px 12px;max-height:40vh;min-height:42px;display:block}
#box:focus{outline:none;border-color:var(--dim)}
#compose.drop #box{border-color:var(--accent);border-style:dashed}
.empty{color:var(--dim);text-align:center;margin-top:20vh}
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
    let html = '', list = '';
    const close = () => { if (list) { html += '</' + list + '>'; list = ''; } };
    const lines = chunk.split('\n');
    for (let k = 0; k < lines.length; k++) {
      const line = lines[k]; let m;
      if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[k + 1] || '') && (lines[k + 1] || '').includes('-')) {
        close(); html += '<table><tr>' + cells(line).map(c => '<th>' + inl(c) + '</th>').join('') + '</tr>';
        k += 2;
        while (k < lines.length && /^\s*\|/.test(lines[k])) { html += '<tr>' + cells(lines[k]).map(c => '<td>' + inl(c) + '</td>').join('') + '</tr>'; k++; }
        k--; html += '</table>'; continue;
      }
      if ((m = line.match(/^(#{1,6})\s+(.*)/))) { close(); const n = Math.min(m[1].length, 4); html += '<h' + n + '>' + inl(m[2]) + '</h' + n + '>'; }
      else if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { close(); html += '<hr>'; }
      else if ((m = line.match(/^>\s?(.*)/))) { close(); html += '<blockquote>' + inl(m[1]) + '</blockquote>'; }
      else if ((m = line.match(/^(\s*)[-*]\s+\[([ xX])\]\s+(.*)/))) { if (list !== 'ul') { close(); html += '<ul>'; list = 'ul'; } html += '<li style="list-style:none;margin-left:' + (m[1].length * 6 - 16) + 'px">' + (m[2] === ' ' ? '☐ ' : '☑ ') + inl(m[3]) + '</li>'; }
      else if ((m = line.match(/^(\s*)[-*]\s+(.*)/))) { if (list !== 'ul') { close(); html += '<ul>'; list = 'ul'; } html += '<li' + (m[1].length ? ' style="margin-left:' + m[1].length * 6 + 'px"' : '') + '>' + inl(m[2]) + '</li>'; }
      else if ((m = line.match(/^\s*\d+[.)]\s+(.*)/))) { if (list !== 'ol') { close(); html += '<ol>'; list = 'ol'; } html += '<li>' + inl(m[1]) + '</li>'; }
      else if (!line.trim()) { close(); html += '\n'; }
      else if (list && /^\s{2,}\S/.test(line)) { html += '<div style="margin-left:1em;color:var(--dim)">' + inl(line.trim()) + '</div>'; }
      else { close(); html += '<p>' + inl(line) + '</p>'; }
    }
    close(); out.push(html);
  });
  return out.join('');
}
"""

JS = r"""
const $ = s => document.querySelector(s);
const S = {sendErr: '', tid: '', offset: -1, tools: {}, pending: [], running: false, busy: false, atts: []};
const ATTACH = 'attached file saved here: ';

async function api(path, body){
  const r = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)} : {});
  if (r.status === 401 || r.redirected) { location.href = '/login?next=/desk'; return {}; }
  return r.json();
}

function ago(s){ if (s == null) return ''; if (s < 90) return 'now'; if (s < 5400) return Math.round(s/60)+'m'; if (s < 172800) return Math.round(s/3600)+'h'; return Math.round(s/86400)+'d'; }

// Which day a conversation was last active, in his own timezone (the browser's).
function dayOf(ts){
  if (!ts) return 'Older';
  const d = new Date(ts * 1000), t = new Date(); t.setHours(0, 0, 0, 0);
  const days = Math.round((t - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  if (days <= 0) return 'Today';
  if (days === 1) return 'Yesterday';
  if (days < 7) return d.toLocaleDateString(undefined, {weekday: 'long'});
  return d.toLocaleDateString(undefined, {weekday: 'short', month: 'short', day: 'numeric'});
}

async function loadList(){
  const d = await api('/api/desk/list'); if (!d.conversations) return;
  let html = '', last = null;
  d.conversations.forEach(c => {
    const day = dayOf(c.last);
    if (day !== last) { html += '<div class="day">' + esc(day) + '</div>'; last = day; }
    html += `<a class="conv${c.thread_id === S.tid ? ' on' : ''}" href="#${c.thread_id}">
       <div class="t">${esc(c.title)}</div>
       <div class="m">${c.running ? '<span class="run">working</span> · ' : ''}${ago(c.idle_for)}${c.desk ? ' · desk' : ''}${c.tokens ? ' · ' + Math.round(c.tokens/1000) + 'k' : ''}</div></a>`;
  });
  $('#list').innerHTML = html;
  const cur = d.conversations.find(c => c.thread_id === S.tid);
  $('#top .title').textContent = cur ? cur.title : (S.tid ? 'conversation' : 'New conversation');
}

function atBottom(){ const l = $('#log'); return l.scrollHeight - l.scrollTop - l.clientHeight < 80; }

const IMG = /\.(png|jpe?g|gif|webp|bmp)$/i;
function userBody(el, text){
  text.replace(/^\u{1F5A5}️?\s*/u, '').split('\n').forEach((line, i, all) => {
    if (line.startsWith(ATTACH)) {
      const p = line.slice(ATTACH.length).trim(), src = '/api/files/raw?abs=' + encodeURIComponent(p);
      if (IMG.test(p)) { const im = document.createElement('img'); im.className = 'att'; im.src = src; im.onclick = () => openAbs(p); el.appendChild(im); }
      else { const a = document.createElement('code'); a.className = 'path'; a.dataset.p = p; a.textContent = p.split('/').pop(); el.appendChild(a); el.appendChild(document.createTextNode('\n')); }
    } else el.appendChild(document.createTextNode(line + (i < all.length - 1 ? '\n' : '')));
  });
}

function add(it){
  const inner = $('#log .inner');
  if (it.kind === 'result') {
    const t = S.tools[it.id]; if (!t) return;
    const pre = document.createElement('pre'); if (it.error) pre.className = 'err';
    pre.textContent = it.text || '(no output)'; t.appendChild(pre);
    if (it.error) t.querySelector('summary').classList.add('err');
    return;
  }
  let el;
  if (it.kind === 'tool') {
    el = document.createElement('details'); el.className = 'tool';
    el.innerHTML = `<summary>▸ <b>${esc(it.name)}</b> ${esc(it.summary)}</summary><pre>${esc(it.input)}</pre>`;
    S.tools[it.id] = el;
  } else if (it.kind === 'user') {
    const i = S.pending.findIndex(p => it.text.endsWith(p.text));
    if (i >= 0) { S.pending[i].el.remove(); S.pending.splice(i, 1); }
    el = document.createElement('div'); el.className = 'msg user' + (it.wake ? ' wake' : '');
    if (it.wake) el.textContent = 'a background task finished'; else userBody(el, it.text);
  } else {
    el = document.createElement('div'); el.className = 'msg assistant'; el.innerHTML = md(it.text);
  }
  inner.appendChild(el);
}

async function poll(){
  if (!S.tid || S.busy) return;
  S.busy = true;
  const tid = S.tid;
  try {
    const d = await api('/api/desk/log?t=' + encodeURIComponent(tid) + '&after=' + S.offset);
    if (tid !== S.tid || !d.items) return;
    const stick = atBottom() || S.offset < 0;
    if (S.offset < 0) $('#log .inner').innerHTML = '';
    d.items.forEach(add);
    S.offset = d.offset;
    S.pending.forEach(p => $('#log .inner').appendChild(p.el));
    if (stick && (d.items.length || S.pending.length)) $('#log').scrollTop = 1e9;
    S.running = d.running;
    $('#top .state').textContent = d.running ? 'working…' : '';
    $('#stop').style.display = d.running ? '' : 'none';
    $('#err').textContent = S.sendErr || (d.error ? 'Not delivered: ' + d.error : '');
  } catch (e) {} finally { S.busy = false; }
}

function openConv(tid){
  S.tid = tid; S.sendErr = ''; S.offset = -1; S.tools = {}; S.pending = [];
  document.body.classList.remove('lists');
  $('#log .inner').innerHTML = tid ? '' : '<div class="empty">A new conversation opens its Discord thread silently when you send.</div>';
  $('#err').textContent = ''; $('#stop').style.display = 'none'; $('#top .state').textContent = '';
  loadList(); poll(); beat(); $('#box').focus();
}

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
    .then(r => r.json()).then(d => { if (d.ok) a.path = d.path; else { chip.remove(); S.atts = S.atts.filter(z => z !== a); S.sendErr = $('#err').textContent = 'Upload failed: ' + (d.error || ''); } });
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
  const box = $('#box'); const typed = box.value.trim();
  if (!typed && !S.atts.length) return;
  await Promise.all(S.atts.map(a => a.ready));
  const paths = S.atts.map(a => a.path).filter(Boolean);
  const text = [typed, paths.map(p => ATTACH + p).join('\n')].filter(Boolean).join('\n\n');
  if (!text) return;
  const atts = S.atts; S.atts = []; $('#atts').innerHTML = '';
  box.value = ''; grow();
  const el = document.createElement('div'); el.className = 'msg user pending'; userBody(el, text);
  $('#log .inner').querySelector('.empty')?.remove();
  $('#log .inner').appendChild(el); $('#log').scrollTop = 1e9;
  const d = await api('/api/desk/send', {thread_id: S.tid, text});
  if (!d.ok) { el.remove(); box.value = typed; grow(); atts.forEach(a => { $('#atts').appendChild(a.chip); S.atts.push(a); }); S.sendErr = $('#err').textContent = d.error || 'not sent'; return; }
  S.sendErr = '';
  if (d.note) { el.remove(); S.sendErr = $('#err').textContent = d.note; return; }
  if (/^stop$/i.test(text)) { el.remove(); }
  if (!S.tid) { S.tid = d.thread_id; S.offset = -1; history.replaceState(null, '', '#' + d.thread_id); S.pending = [{text, el}]; loadList(); return; }
  S.pending.push({text, el});
}

function grow(){ const b = $('#box'); b.style.height = 'auto'; b.style.height = Math.min(b.scrollHeight, innerHeight * .4) + 'px'; }

// Presence: a heartbeat every 15 seconds for as long as this page is open, in
// front or not. Leaving is the heartbeat stopping (tab closed, laptop shut);
// the server counts him gone after 90 seconds of silence.
function beat(){ if (S.tid) api('/api/desk/presence', {thread_id: S.tid, here: true}); }

$('#box').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$('#box').addEventListener('input', grow);
$('#new').onclick = () => { showTab('chats'); history.pushState(null, '', '/desk'); openConv(''); };
$('#stop').onclick = () => api('/api/desk/send', {thread_id: S.tid, text: 'stop'});
$('#menu').onclick = () => document.body.classList.toggle('lists');
addEventListener('hashchange', () => openConv(location.hash.slice(1)));
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') poll(); });

setInterval(() => { if (document.visibilityState === 'visible') poll(); }, 1200);
setInterval(() => { if (document.visibilityState === 'visible') loadList(); }, 6000);
setInterval(beat, 15000);
openConv(location.hash.slice(1));
"""


def page():
    return ('<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Desk · Zipper</title><style>%s%s</style></head><body>'
            '<aside id="side"><header><a class="home" href="/">&larr;</a><b>Desk</b>'
            '<button id="new" title="New conversation">+ New</button></header>'
            '<div class="tabs"><button data-tab="chats" class="on">Chats</button>'
            '<button data-tab="files">Files</button></div>'
            '<div id="list"></div><div id="tree" style="display:none"></div></aside>'
            '<main id="main"><div id="top"><button id="menu">&#9776;</button>'
            '<span class="title"></span><span class="state"></span>'
            '<button id="stop" style="display:none">Stop</button></div>'
            '<div id="log"><div class="inner"></div></div><div id="err"></div>'
            '<div id="compose"><div class="inner"><div id="atts"></div>'
            '<textarea id="box" rows="1" placeholder="Message Zipper (paste or drop images)"></textarea>'
            '</div></div></main>'
            '<section id="view" style="display:none"></section>'
            '<script>%s%s%s</script></body></html>') % (CSS, FILES_CSS, MD, JS, FILES_JS)
