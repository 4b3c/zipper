"""The Files tab: the vault, the code checkout and attachments, read only.

Served by `files.py` (`/api/files/*`). The tree expands in place, so siblings
and parents stay in view. A file is drawn by `common.py`'s `fileHead` and
`fileBody`, the same as the chat's peek pane; **→ chat** takes its path to the
Chats tab's message box.
"""

CSS = r"""
body{display:flex;font-size:16px;min-height:0}
a{color:var(--accent)}
#fside{width:240px;flex:none;border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
.shead{display:flex;align-items:center;gap:8px;padding:10px 12px 4px;min-height:40px}
.shead b{flex:1;font-size:13px;color:var(--dim);text-transform:uppercase;letter-spacing:.06em}
#tree{overflow-y:auto;flex:1;padding:0 6px 12px}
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
#ferr{color:var(--warn);font-size:13px;padding:6px 12px}
#ferr:empty{display:none}
@media(max-width:760px){#fside{width:100%;border-right:0}body.fopen #fside{display:none}body:not(.fopen) #view{display:none}}
"""

HTML = ('<aside id="fside"><div class="shead"><b>Files</b></div><div class="roots"></div>'
        '<div id="ferr"></div><div id="tree"></div></aside>'
        '<section id="view" class="fview"><div class="vempty">Pick a file on the left.</div></section>')

JS = r"""
// The tree: `F.exp` holds the folders open per root ("root:path"), `F.kids` their
// last listing. Every open folder is re-listed when the tree loads, so it is current.
const F = {root: localStorage.getItem('desk.root') || 'vault', open: null, kids: {},
           exp: new Set(JSON.parse(localStorage.getItem('desk.exp') || '[]'))};
const FILES = $('#tab-files');
const key = (root, path) => root + ':' + path;
function saveExp(){ localStorage.setItem('desk.exp', JSON.stringify([...F.exp])); }
function ferr(t){ $('#ferr').textContent = t || ''; }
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

async function openFile(root, path, quiet){
  const d = await readFile(root, path);
  if (d.error && quiet) { localStorage.removeItem('desk.open'); return; }
  if (d.error) { ferr('Could not open ' + path + ': ' + d.error); return; }
  ferr(''); F.open = d; localStorage.setItem('desk.open', JSON.stringify([d.root, d.path]));
  $('#view').innerHTML = fileHead(d, '<button data-act="chat" title="Put this path in your message">→ chat</button>'
    + (d.kind !== 'secret' ? '<button data-act="raw" title="Open in a new tab">↗</button>' : '')
    + '<button data-act="reload" title="Reload">⟳</button><button data-act="close" title="Close">×</button>') + fileBody(d);
  FILES.classList.add('fopen');
  reveal(d.root, d.path);
}

function closeFile(){
  F.open = null; localStorage.removeItem('desk.open');
  $('#view').innerHTML = '<div class="vempty">Pick a file on the left.</div>';
  FILES.classList.remove('fopen'); drawTree();
}

$('#view').addEventListener('click', e => {
  const b = e.target.closest('[data-act]'); if (!b || !F.open) return;
  const act = b.dataset.act;
  if (act === 'close') closeFile();
  else if (act === 'reload') openFile(F.open.root, F.open.path);
  else if (act === 'raw') window.open(rawUrl(F.open.root, F.open.path), '_blank');
  else if (act === 'chat') tabShow('chats', {insert: F.open.abs});
});

TAB.hooks.files = {
  show(arg){
    if (arg && arg.open) openFile(arg.open.root, arg.open.path);
    else if (!F.open && lastOpen()) openFile(...lastOpen(), true);
    else loadTree();
  },
  file(at){ if (at.error) ferr(at.error); else openFile(at.root, at.path); },
};
function lastOpen(){ try { return JSON.parse(localStorage.getItem('desk.open') || 'null'); } catch (e) { return null; } }
"""


TITLE = 'Files · Zipper'


def render(query=''):
    """(css, html, js) for the shell; the markup never depends on the query."""
    return CSS, HTML, JS
