"""The desk page: markup, style and script. Behaviour lives in `desk.py`.

Plain JS with no build step, like the rest of the dashboard. Text from a
transcript is never put on the page as HTML: `md()` escapes first and then adds
the few marks it understands.
"""

CSS = r"""
:root{--bg:#fbfaf8;--fg:#1c1a17;--dim:#6d675e;--line:#e2ded6;--card:#fff;--accent:#8c1d40;--warn:#b3541e;--ok:#3f6f4a;--me:#f1ece4}
@media(prefers-color-scheme:dark){:root{--bg:#171614;--fg:#ece8e1;--dim:#989186;--line:#2f2c28;--card:#1e1d1a;--accent:#e0708f;--warn:#e0965c;--ok:#7fb98b;--me:#26231f}}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;display:flex}
a{color:var(--accent)}
#side{width:270px;flex:none;border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
#side header{display:flex;align-items:center;gap:8px;padding:12px 12px 8px}
#side header a.home{color:var(--dim);text-decoration:none;font-size:13px}
#side header b{flex:1}
button{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button:hover{border-color:var(--dim)}
#list{overflow-y:auto;flex:1;padding:0 6px 12px}
.conv{display:block;padding:7px 8px;border-radius:6px;cursor:pointer;color:var(--fg);text-decoration:none}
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
.msg.assistant{word-wrap:break-word}
.msg.assistant p{margin:.5em 0}
.msg.assistant pre,.tool pre{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 10px;overflow-x:auto;font:12.5px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre}
.msg code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--card);border:1px solid var(--line);border-radius:4px;padding:0 3px}
.msg pre code{border:0;padding:0;background:none}
.msg h1,.msg h2,.msg h3,.msg h4{font-size:15px;margin:.9em 0 .3em}
.msg ul,.msg ol{padding-left:1.4em;margin:.4em 0}
.tool{margin:4px 0;font-size:13px;color:var(--dim)}
.tool summary{cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;list-style:none}
.tool summary::-webkit-details-marker{display:none}
.tool summary b{color:var(--fg);font-weight:600}
.tool .err{color:var(--warn)}
.tool pre{max-height:360px;overflow:auto;white-space:pre-wrap}
#err{color:var(--warn);font-size:13px;padding:0 18px}
#compose{border-top:1px solid var(--line);padding:10px 18px 14px}
#compose .inner{max-width:860px;margin:0 auto;display:flex;gap:8px;align-items:flex-end}
#box{flex:1;resize:none;font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:10px;padding:9px 12px;max-height:40vh;min-height:42px}
#box:focus{outline:none;border-color:var(--dim)}
.empty{color:var(--dim);text-align:center;margin-top:20vh}
@media(max-width:760px){#side{display:none}body.lists #side{display:flex;width:100%}body.lists #main{display:none}#menu{display:inline-block!important}}
#menu{display:none}
"""

JS = r"""
const $ = s => document.querySelector(s);
const S = {sendErr: '', tid: '', offset: -1, tools: {}, pending: [], running: false, lastInput: Date.now(), busy: false};

function esc(s){return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

// A small markdown: fences, inline code, bold, italics, headings, lists, links.
// Everything is escaped first, so a transcript can never inject markup.
function md(src){
  const out = []; const parts = String(src).split(/^```[^\n]*\n?/m);
  parts.forEach((chunk, i) => {
    if (i % 2) { out.push('<pre><code>' + esc(chunk.replace(/\n$/, '')) + '</code></pre>'); return; }
    let html = '', list = '';
    const close = () => { if (list) { html += '</' + list + '>'; list = ''; } };
    chunk.split('\n').forEach(line => {
      let m;
      const inl = t => esc(t)
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
        .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>')
        .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
        .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
      if ((m = line.match(/^(#{1,4})\s+(.*)/))) { close(); html += '<h4>' + inl(m[2]) + '</h4>'; }
      else if ((m = line.match(/^\s*[-*]\s+(.*)/))) { if (list !== 'ul') { close(); html += '<ul>'; list = 'ul'; } html += '<li>' + inl(m[1]) + '</li>'; }
      else if ((m = line.match(/^\s*\d+[.)]\s+(.*)/))) { if (list !== 'ol') { close(); html += '<ol>'; list = 'ol'; } html += '<li>' + inl(m[1]) + '</li>'; }
      else if (!line.trim()) { close(); html += '\n'; }
      else { close(); html += '<p>' + inl(line) + '</p>'; }
    });
    close(); out.push(html);
  });
  return out.join('');
}

function ago(s){ if (s == null) return ''; if (s < 90) return 'now'; if (s < 5400) return Math.round(s/60)+'m'; if (s < 172800) return Math.round(s/3600)+'h'; return Math.round(s/86400)+'d'; }

async function api(path, body){
  const r = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)} : {});
  if (r.status === 401 || r.redirected) { location.href = '/login?next=/desk'; return {}; }
  return r.json();
}

async function loadList(){
  const d = await api('/api/desk/list'); if (!d.conversations) return;
  $('#list').innerHTML = d.conversations.map(c =>
    `<a class="conv${c.thread_id === S.tid ? ' on' : ''}" href="#${c.thread_id}">
       <div class="t">${esc(c.title)}</div>
       <div class="m">${c.running ? '<span class="run">working</span> · ' : ''}${ago(c.idle_for)}${c.desk ? ' · desk' : ''}${c.tokens ? ' · ' + Math.round(c.tokens/1000) + 'k' : ''}</div></a>`).join('');
  const cur = d.conversations.find(c => c.thread_id === S.tid);
  $('#top .title').textContent = cur ? cur.title : (S.tid ? 'conversation' : 'New conversation');
}

function atBottom(){ const l = $('#log'); return l.scrollHeight - l.scrollTop - l.clientHeight < 80; }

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
    el.textContent = it.wake ? 'a background task finished' : it.text.replace(/^\u{1F5A5}️?\s*/u, '');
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
  if (S.tid && S.tid !== tid) api('/api/desk/presence', {thread_id: S.tid, here: false});
  S.tid = tid; S.sendErr = ''; S.offset = -1; S.tools = {}; S.pending = [];
  document.body.classList.remove('lists');
  $('#log .inner').innerHTML = tid ? '' : '<div class="empty">A new conversation opens its Discord thread silently when you send.</div>';
  $('#err').textContent = ''; $('#stop').style.display = 'none'; $('#top .state').textContent = '';
  loadList(); poll(); beat(); $('#box').focus();
}

async function send(){
  const box = $('#box'); const text = box.value.trim(); if (!text) return;
  box.value = ''; grow();
  const el = document.createElement('div'); el.className = 'msg user pending'; el.textContent = text;
  $('#log .inner').querySelector('.empty')?.remove();
  $('#log .inner').appendChild(el); $('#log').scrollTop = 1e9;
  const d = await api('/api/desk/send', {thread_id: S.tid, text});
  if (!d.ok) { el.remove(); box.value = text; grow(); S.sendErr = $('#err').textContent = d.error || 'not sent'; return; }
  S.sendErr = '';
  if (d.note) { el.remove(); S.sendErr = $('#err').textContent = d.note; return; }
  if (/^stop$/i.test(text)) { el.remove(); }
  if (!S.tid) { S.tid = d.thread_id; S.offset = -1; history.replaceState(null, '', '#' + d.thread_id); S.pending = [{text, el}]; loadList(); return; }
  S.pending.push({text, el});
}

function grow(){ const b = $('#box'); b.style.height = 'auto'; b.style.height = Math.min(b.scrollHeight, innerHeight * .4) + 'px'; }

// Presence: he is here while this tab is visible and he has touched it in the
// last three minutes. Stopping is how the server learns he left -- a hidden tab
// says so at once; a shut laptop says nothing, and a minute later counts as gone.
function beat(){
  if (!S.tid) return;
  const here = document.visibilityState === 'visible' && Date.now() - S.lastInput < 180000;
  api('/api/desk/presence', {thread_id: S.tid, here});
}
['keydown','mousemove','mousedown','wheel','touchstart'].forEach(e => addEventListener(e, () => { S.lastInput = Date.now(); }, {passive: true}));
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { S.lastInput = Date.now(); poll(); } beat(); });

$('#box').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$('#box').addEventListener('input', grow);
$('#new').onclick = () => { history.pushState(null, '', '/desk'); openConv(''); };
$('#stop').onclick = () => api('/api/desk/send', {thread_id: S.tid, text: 'stop'});
$('#menu').onclick = () => document.body.classList.toggle('lists');
addEventListener('hashchange', () => openConv(location.hash.slice(1)));

setInterval(() => { if (document.visibilityState === 'visible') poll(); }, 1200);
setInterval(() => { if (document.visibilityState === 'visible') loadList(); }, 6000);
setInterval(beat, 15000);
openConv(location.hash.slice(1));
"""


def page():
    return ('<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Desk · Zipper</title><style>%s</style></head><body>'
            '<aside id="side"><header><a class="home" href="/">&larr;</a><b>Desk</b>'
            '<button id="new" title="New conversation">+ New</button></header>'
            '<div id="list"></div></aside>'
            '<main id="main"><div id="top"><button id="menu">&#9776;</button>'
            '<span class="title"></span><span class="state"></span>'
            '<button id="stop" style="display:none">Stop</button></div>'
            '<div id="log"><div class="inner"></div></div><div id="err"></div>'
            '<div id="compose"><div class="inner">'
            '<textarea id="box" rows="1" placeholder="Message Zipper"></textarea>'
            '</div></div></main><script>%s</script></body></html>') % (CSS, JS)
