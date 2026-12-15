"""The desk's files half and the toggles that show either half or both.

Served by `files.py`. Chats, Files and Graph are independent toggles: each one on
takes a share of the width, left to right in that order, and none shows nothing.
Files sit beside the conversation rather than over it, because the reason to open
a file is usually to talk about it. The tree expands in place, so siblings and
parents stay in view. This script runs after the chat script and uses its `$`,
`api`, `esc` and `md`.
"""

FILES_CSS = r"""
.roots{display:flex;gap:4px;padding:0 8px 6px;flex-wrap:wrap}
.roots button{font-size:12px;padding:2px 8px;color:var(--dim)}
.roots button.on{color:var(--fg);background:var(--sel);border-color:var(--sel)}
.ent{display:flex;gap:4px;padding:3px 8px;border-radius:6px;cursor:pointer;font-size:14px;align-items:baseline}
.ent:hover{background:var(--me)}
.ent.on,.ent.on:hover{background:var(--sel)}
.ent .c{width:1em;flex:none;color:var(--dim);font-size:11px;text-align:center}
.ent .n{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ent .s{font-size:11px;color:var(--dim)}
.ent.dir .n{font-weight:600}
.ent.none{cursor:default;color:var(--dim);font-size:13px}
.ent.none:hover{background:none}
#view{flex:1;min-width:0;display:flex;flex-direction:column;min-height:0;background:var(--bg)}
#view .vempty{color:var(--dim);text-align:center;margin-top:12vh}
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
#view .fm{font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--dim);border:1px solid var(--line);border-radius:6px;padding:6px 10px;margin:0 auto 10px;max-width:860px;white-space:pre-wrap}
#view .md{max-width:860px;margin:0 auto}
#view .md img{max-width:100%}
#view .note{color:var(--dim)}
@media(max-width:760px){#fside{width:100%;border-right:0}body.fopen #fside{display:none}body:not(.fopen) #view{display:none}}
"""

FILES_JS = r"""
// Which panes show: 'c' chats, 'f' files, 'g' graph, any mix. Narrow screens show one.
const NARROW = matchMedia('(max-width:760px)');
const PANES = ['c', 'f', 'g'];
function showPane(k, on){
  if (on === undefined) on = !document.body.classList.contains(k);
  if (on && NARROW.matches) PANES.forEach(x => document.body.classList.remove(x));
  document.body.classList.toggle(k, on);
  document.querySelectorAll('.toggles button').forEach(b => b.classList.toggle('on', document.body.classList.contains(b.dataset.pane)));
  localStorage.setItem('desk.panes', PANES.filter(x => document.body.classList.contains(x)).join(''));
  if (k === 'f' && on) { if (!F.open && lastOpen()) openFile(...lastOpen(), true); else loadTree(); }
  if (k === 'g' && on) graphShow();
}
function lastOpen(){ try { return JSON.parse(localStorage.getItem('desk.open') || 'null'); } catch (e) { return null; } }
document.querySelectorAll('.toggles button').forEach(b => b.onclick = () => showPane(b.dataset.pane));

// The tree: `F.exp` holds the folders open per root ("root:path"), `F.kids` their
// last listing. Every open folder is re-listed when the tree loads, so it is current.
const F = {root: localStorage.getItem('desk.root') || 'vault', open: null, kids: {},
           exp: new Set(JSON.parse(localStorage.getItem('desk.exp') || '[]'))};
const key = (root, path) => root + ':' + path;
function saveExp(){ localStorage.setItem('desk.exp', JSON.stringify([...F.exp])); }

function size(n){ return n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
function rawUrl(root, path){ return '/api/files/raw?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path); }

async function list(root, path){
  const d = await api('/api/files/list?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path));
  if (d.error) { delete F.kids[key(root, path)]; if (path) F.exp.delete(key(root, path)); return false; }
  F.kids[key(root, path)] = d.entries; return true;
}

async function loadTree(){
  const r = await api('/api/files/roots');
  if (r.roots && !r.roots.includes(F.root)) F.root = r.roots[0] || 'vault';
  $('#fside .roots').innerHTML = (r.roots || []).map(x => '<button data-root="' + esc(x) + '"' + (x === F.root ? ' class="on"' : '') + '>' + esc(x) + '</button>').join('');
  const open = [''].concat([...F.exp].filter(k => k.startsWith(F.root + ':')).map(k => k.slice(F.root.length + 1)));
  await Promise.all(open.map(p => list(F.root, p)));
  saveExp(); drawTree();
}

function drawTree(){
  const rows = [];
  const walk = (path, depth) => {
    const ents = F.kids[key(F.root, path)];
    if (!ents) return;
    if (!ents.length && depth) rows.push('<div class="ent none" style="padding-left:' + (8 + depth * 14) + 'px"><span class="c"></span><span class="n">empty</span></div>');
    ents.forEach(e => {
      const rel = (path ? path + '/' : '') + e.name, pad = ' style="padding-left:' + (8 + depth * 14) + 'px"';
      if (e.dir) {
        const ex = F.exp.has(key(F.root, rel));
        rows.push('<div class="ent dir" data-dir="' + esc(rel) + '"' + pad + '><span class="c">' + (ex ? '▾' : '▸') + '</span><span class="n">' + esc(e.name) + '</span></div>');
        if (ex) walk(rel, depth + 1);
      } else {
        const on = F.open && F.open.root === F.root && F.open.path === rel;
        rows.push('<div class="ent' + (on ? ' on' : '') + '" data-file="' + esc(rel) + '"' + pad + '><span class="c"></span><span class="n">' + (e.secret ? '🔒 ' : '') + esc(e.name) + '</span><span class="s">' + size(e.size) + '</span></div>');
      }
    });
  };
  walk('', 0);
  $('#tree').innerHTML = rows.join('');
}

$('#fside').addEventListener('click', async e => {
  const t = e.target.closest('[data-root],[data-dir],[data-file]'); if (!t) return;
  if (t.dataset.root) { F.root = t.dataset.root; localStorage.setItem('desk.root', F.root); return loadTree(); }
  if (t.dataset.file) return openFile(F.root, t.dataset.file);
  const k = key(F.root, t.dataset.dir);
  if (F.exp.has(k)) F.exp.delete(k);
  else { F.exp.add(k); await list(F.root, t.dataset.dir); }
  saveExp(); drawTree();
});

// Open every folder above a file, so the file it shows is in view in the tree.
async function reveal(root, path){
  const parts = path.split('/').slice(0, -1);
  for (let i = 1; i <= parts.length; i++) F.exp.add(key(root, parts.slice(0, i).join('/')));
  F.root = root; localStorage.setItem('desk.root', root);
  await loadTree();
  $('#tree .ent.on')?.scrollIntoView({block: 'nearest'});
}

function frontmatter(text){
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/);
  return m ? [m[1], text.slice(m[0].length)] : ['', text];
}

async function openFile(root, path, quiet){
  const d = await api('/api/files/read?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path));
  if (d.error && quiet) { localStorage.removeItem('desk.open'); return; }
  if (d.error) { S.sendErr = $('#err').textContent = 'Could not open ' + path + ': ' + d.error; return; }
  F.open = d; localStorage.setItem('desk.open', JSON.stringify([d.root, d.path]));
  const v = $('#view');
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
  document.body.classList.add('fopen');
  if (!document.body.classList.contains('f')) showPane('f', true);
  reveal(d.root, d.path);
}

function closeFile(){
  F.open = null; localStorage.removeItem('desk.open');
  $('#view').innerHTML = '<div class="vempty">Pick a file on the left.</div>';
  document.body.classList.remove('fopen'); drawTree();
}

$('#view').addEventListener('click', e => {
  const b = e.target.closest('[data-act]'); if (!b || !F.open) return;
  const act = b.dataset.act;
  if (act === 'close') closeFile();
  else if (act === 'reload') openFile(F.open.root, F.open.path);
  else if (act === 'raw') window.open(rawUrl(F.open.root, F.open.path), '_blank');
  else if (act === 'chat') {
    showPane('c', true);
    const box = $('#box'); const at = box.selectionStart ?? box.value.length; const ins = (at && !/\s$/.test(box.value.slice(0, at)) ? ' ' : '') + F.open.abs + ' ';
    box.value = box.value.slice(0, at) + ins + box.value.slice(at); grow(); saveDraft(); box.focus();
  }
});

// A path or [[link]] anywhere on the page opens in the files half, turning it on.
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

// Come back the way it was left: the same halves, and the same file open.
{
  const panes = localStorage.getItem('desk.panes') ?? (localStorage.getItem('desk.tab') === 'files' ? 'f' : 'c');
  document.body.classList.remove('c');
  [...panes].filter(k => PANES.includes(k)).forEach(k => showPane(k, true));
  if (!panes) showPane('c', false);
}
"""
