"""The desk's files: a browser in the sidebar and a viewer beside the chat.

Served by `files.py`. The viewer sits next to the conversation rather than over
it, because the reason to open a file is usually to talk about it. This script
runs after the chat script and uses its `$`, `api`, `esc` and `md`.
"""

FILES_CSS = r"""
.crumbs{padding:2px 8px 6px;font-size:13px;color:var(--dim);word-break:break-all}
.crumbs a{cursor:pointer;color:var(--dim)}
.crumbs a:hover{color:var(--fg)}
.roots{display:flex;gap:4px;padding:0 6px 6px}
.roots button{font-size:12px;padding:2px 8px;color:var(--dim)}
.roots button.on{color:var(--fg);border-color:var(--dim)}
.ent{display:flex;gap:6px;padding:4px 8px;border-radius:6px;cursor:pointer;font-size:14px;align-items:baseline}
.ent:hover{background:var(--me)}
.ent.on{background:var(--me);box-shadow:inset 3px 0 0 var(--accent)}
.ent .n{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ent .s{font-size:11px;color:var(--dim)}
.ent.dir .n{font-weight:600}
#view{width:min(48vw,820px);flex:none;border-left:1px solid var(--line);display:flex;flex-direction:column;min-height:0;background:var(--bg)}
#view .vhead{display:flex;gap:6px;align-items:center;padding:8px 12px;border-bottom:1px solid var(--line);min-height:46px}
#view .vhead .vt{flex:1;min-width:0}
#view .vhead .vt b{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#view .vhead .vt span{display:block;font-size:12px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#view .vhead button{padding:3px 8px;font-size:13px}
#view .vbody{flex:1;overflow:auto;padding:14px 18px}
#view .vbody.full{padding:0;display:flex}
#view iframe{border:0;flex:1;width:100%;height:100%;background:#fff}
#view .vbody > img,#view .vbody > video{max-width:100%;display:block;margin:0 auto}
#view pre.src{margin:0;font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre;tab-size:4}
#view .fm{font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--dim);border:1px solid var(--line);border-radius:6px;padding:6px 10px;margin-bottom:10px;white-space:pre-wrap}
#view .md img{max-width:100%}
#view .note{color:var(--dim)}
@media(max-width:760px){#view{position:fixed;inset:0;width:auto;z-index:5}}
"""

FILES_JS = r"""
const F = {root: localStorage.getItem('desk.root') || 'vault', path: localStorage.getItem('desk.path') || '', open: null};

function size(n){ return n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
function rawUrl(root, path){ return '/api/files/raw?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path); }

function showTab(t){
  document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  $('#list').style.display = t === 'chats' ? '' : 'none';
  $('#tree').style.display = t === 'files' ? '' : 'none';
  localStorage.setItem('desk.tab', t);
  if (t === 'files') loadTree();
}

async function loadTree(){
  const [r, d] = await Promise.all([api('/api/files/roots'),
    api('/api/files/list?root=' + encodeURIComponent(F.root) + '&path=' + encodeURIComponent(F.path))]);
  if (d.error) { F.path = ''; localStorage.setItem('desk.path', ''); if (d.error !== 'no such root') return loadTree(); F.root = 'vault'; return loadTree(); }
  const parts = d.path ? d.path.split('/') : [];
  let html = '<div class="roots">' + (r.roots || []).map(x => '<button data-root="' + esc(x) + '"' + (x === F.root ? ' class="on"' : '') + '>' + esc(x) + '</button>').join('') + '</div>';
  html += '<div class="crumbs"><a data-to="">' + esc(F.root) + '</a>' + parts.map((p, i) => ' / <a data-to="' + esc(parts.slice(0, i + 1).join('/')) + '">' + esc(p) + '</a>').join('') + '</div>';
  if (parts.length) html += '<div class="ent dir" data-to="' + esc(parts.slice(0, -1).join('/')) + '"><span class="n">..</span></div>';
  d.entries.forEach(e => {
    const rel = (d.path ? d.path + '/' : '') + e.name;
    const on = F.open && F.open.root === F.root && F.open.path === rel;
    html += e.dir ? '<div class="ent dir" data-to="' + esc(rel) + '"><span class="n">' + esc(e.name) + '/</span></div>'
                  : '<div class="ent' + (on ? ' on' : '') + '" data-file="' + esc(rel) + '"><span class="n">' + (e.secret ? '🔒 ' : '') + esc(e.name) + '</span><span class="s">' + size(e.size) + '</span></div>';
  });
  $('#tree').innerHTML = html;
}

$('#tree').addEventListener('click', e => {
  const t = e.target.closest('[data-root],[data-to],[data-file]'); if (!t) return;
  if (t.dataset.root) { F.root = t.dataset.root; F.path = ''; }
  else if (t.dataset.to !== undefined) F.path = t.dataset.to;
  else return openFile(F.root, t.dataset.file);
  localStorage.setItem('desk.root', F.root); localStorage.setItem('desk.path', F.path);
  loadTree();
});
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => showTab(b.dataset.tab));

function frontmatter(text){
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/);
  return m ? [m[1], text.slice(m[0].length)] : ['', text];
}

async function openFile(root, path){
  const d = await api('/api/files/read?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path));
  if (d.error) { S.sendErr = $('#err').textContent = 'Could not open ' + path + ': ' + d.error; return; }
  F.open = d;
  const v = $('#view'); v.style.display = '';
  const dir = d.path.includes('/') ? d.path.slice(0, d.path.lastIndexOf('/')) : '';
  let body = '', full = false;
  if (d.kind === 'markdown') {
    const [fm, rest] = frontmatter(d.text);
    body = (fm ? '<div class="fm">' + esc(fm) + '</div>' : '') + '<div class="md">' + md(rest, {root: d.root, base: dir}) + '</div>';
  } else if (d.kind === 'text') body = '<pre class="src">' + esc(d.text) + '</pre>';
  else if (d.kind === 'image') body = '<img src="' + esc(rawUrl(d.root, d.path)) + '">';
  else if (d.kind === 'pdf') { body = '<iframe src="' + esc(rawUrl(d.root, d.path)) + '"></iframe>'; full = true; }
  else if (d.kind === 'video') body = '<video controls src="' + esc(rawUrl(d.root, d.path)) + '"></video>';
  else if (d.kind === 'audio') body = '<audio controls src="' + esc(rawUrl(d.root, d.path)) + '"></audio>';
  else if (d.kind === 'secret') body = '<p class="note">Key material. Listed so you know it is here, never shown.</p>';
  else body = '<p class="note">Binary file, ' + size(d.size) + '. <a target="_blank" href="' + esc(rawUrl(d.root, d.path)) + '">Download</a></p>';
  if (d.truncated) body += '<p class="note">Showing the first 1 MB.</p>';
  v.innerHTML = '<div class="vhead"><div class="vt"><b>' + esc(d.name) + '</b><span>' + esc(d.root + ' / ' + d.path) + ' · ' + size(d.size) + ' · ' + new Date(d.mtime * 1000).toLocaleString() + '</span></div>'
    + '<button data-act="chat" title="Put this path in your message">→ chat</button>'
    + (d.kind !== 'secret' ? '<button data-act="raw" title="Open in a new tab">↗</button>' : '')
    + '<button data-act="reload" title="Reload">⟳</button><button data-act="close" title="Close">×</button></div>'
    + '<div class="vbody' + (full ? ' full' : '') + '">' + body + '</div>';
  if ($('#tree').style.display !== 'none') loadTree();
}

$('#view').addEventListener('click', e => {
  const b = e.target.closest('[data-act]'); if (!b || !F.open) return;
  const act = b.dataset.act;
  if (act === 'close') { $('#view').style.display = 'none'; F.open = null; if ($('#tree').style.display !== 'none') loadTree(); }
  else if (act === 'reload') openFile(F.open.root, F.open.path);
  else if (act === 'raw') window.open(rawUrl(F.open.root, F.open.path), '_blank');
  else if (act === 'chat') { const box = $('#box'); const at = box.selectionStart ?? box.value.length; const ins = (at && !/\s$/.test(box.value.slice(0, at)) ? ' ' : '') + F.open.abs + ' '; box.value = box.value.slice(0, at) + ins + box.value.slice(at); grow(); box.focus(); }
});

// A path or [[link]] anywhere on the page opens in the viewer.
async function openAbs(p){
  const d = await api('/api/files/where?abs=' + encodeURIComponent(p));
  if (d.root) openFile(d.root, d.path);
  else { S.sendErr = $('#err').textContent = 'Not a file the desk can show: ' + p; }
}
async function openPath(p){
  p = p.replace(/:\d+$/, '').replace(/^~\//, '/');
  if (p.startsWith('/')) return openAbs(p);
  for (const root of ['vault', 'code']) {
    const d = await api('/api/files/read?root=' + root + '&path=' + encodeURIComponent(p));
    if (!d.error) return openFile(root, p);
  }
  S.sendErr = $('#err').textContent = 'No file at ' + p;
}
document.addEventListener('click', async e => {
  const c = e.target.closest('code.path'); if (c) { e.preventDefault(); return openPath(c.dataset.p); }
  const w = e.target.closest('a.wiki'); if (!w) return;
  e.preventDefault();
  const d = await api('/api/files/find?name=' + encodeURIComponent(w.dataset.wiki));
  if (d.path) openFile('vault', d.path); else { S.sendErr = $('#err').textContent = 'No note named ' + w.dataset.wiki; }
});

if (localStorage.getItem('desk.tab') === 'files') showTab('files');
"""
