"""What every tab can use: the helpers, the markdown renderer, and how a file is drawn.

Loaded once, right after the shell's script and before any tab's. The tabs are
plain scripts sharing one global scope, so these are globals on purpose: `$`,
`esc`, `api`, `ago`, `md()`, and the file helpers both the Files tab and the
chat's peek pane draw with. Text from a transcript or a file is never put on
the page as HTML: `md()` escapes first and then adds the few marks it
understands.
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

COMMON_JS = r"""
const $ = s => document.querySelector(s);

async function api(path, body){
  const r = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)} : {});
  if (r.status === 401 || r.redirected) { location.href = '/login?next=' + encodeURIComponent(location.pathname); return {}; }
  return r.json();
}

function ago(s){ if (s == null) return ''; if (s < 90) return 'now'; if (s < 5400) return Math.round(s/60)+'m'; if (s < 172800) return Math.round(s/3600)+'h'; return Math.round(s/86400)+'d'; }

// ---- files, wherever they are shown (the Files tab, the chat's peek pane)
function size(n){ return n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(0) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
function rawUrl(root, path){ return '/api/files/raw?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path); }
function frontmatter(text){
  const m = text.match(/^---\n([\s\S]*?)\n---\n?/);
  return m ? [m[1], text.slice(m[0].length)] : ['', text];
}
function readFile(root, path){
  return api('/api/files/read?root=' + encodeURIComponent(root) + '&path=' + encodeURIComponent(path));
}
// The file's header line and its body, from a /api/files/read answer. `acts`
// is the buttons' markup, which differs by where the file is shown.
function fileHead(d, acts){
  return '<div class="vhead"><div class="vt"><b>' + esc(d.name) + '</b><span>' + esc(d.root + ' / ' + d.path) + ' · ' + size(d.size) + ' · ' + new Date(d.mtime * 1000).toLocaleString() + '</span></div>' + acts + '</div>';
}
function fileBody(d){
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
  return '<div class="vbody' + (full ? ' full' : '') + '">' + body + '</div>';
}

// Where a path in a message, or a [[link]], points: {root, path} or {error}.
async function locate(p){
  p = p.replace(/:\d+$/, '').replace(/^~\//, '/');
  if (p.startsWith('/')) {
    const d = await api('/api/files/where?abs=' + encodeURIComponent(p));
    return d.root ? {root: d.root, path: d.path} : {error: 'Not a file the desk can show: ' + p};
  }
  for (const root of ['vault', 'code']) {
    const d = await readFile(root, p);
    if (!d.error) return {root, path: p};
  }
  return {error: 'No file at ' + p};
}
async function locateWiki(name){
  const d = await api('/api/files/find?name=' + encodeURIComponent(name));
  return d.path ? {root: 'vault', path: d.path} : {error: 'No note named ' + name};
}
// One listener for the whole app: a path or [[link]] clicked goes to the tab in
// front if it can show files (Chats peeks, Files opens), else to Files.
document.addEventListener('click', async e => {
  const c = e.target.closest('code.path'), w = !c && e.target.closest('a.wiki');
  if (!c && !w) return;
  e.preventDefault();
  const at = c ? await locate(c.dataset.p) : await locateWiki(w.dataset.wiki);
  const h = TAB.hooks[TAB.cur];
  if (h && h.file) h.file(at, e.target);
  else if (!at.error) tabShow('files', {open: at});
});
"""


# What a file and a rendered note look like, in any tab (Files, the chat's peek).
# Not scoped: these classes belong to no one tab.
COMMON_CSS = r"""
.fview{flex:1;min-width:0;display:flex;flex-direction:column;min-height:0;background:var(--bg)}
.fview .vempty{color:var(--dim);text-align:center;margin-top:12vh}
.fview .vhead{display:flex;gap:6px;align-items:center;padding:8px 12px;border-bottom:1px solid var(--line);min-height:46px}
.fview .vhead .vt{flex:1;min-width:0}
.fview .vhead .vt b{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fview .vhead .vt span{display:block;font-size:12px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fview .vhead button{padding:3px 8px;font-size:13px}
.fview .vbody{flex:1;overflow:auto;padding:14px 18px}
.fview .vbody.full{padding:0;display:flex}
.fview iframe{border:0;flex:1;width:100%;height:100%;background:#fff}
.fview .vbody > img,.fview .vbody > video{max-width:100%;display:block;margin:0 auto}
.fview pre.src{margin:0;font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre;tab-size:4}
.fview .fm{font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--dim);border:1px solid var(--line);border-radius:6px;padding:6px 10px;margin:0 auto 10px;max-width:860px;white-space:pre-wrap}
.fview .md{max-width:860px;margin:0 auto}
.fview .md img{max-width:100%}
.fview .note{color:var(--dim)}
.fview a{color:var(--accent)}
.md p{margin:.5em 0}
.md pre{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 10px;overflow-x:auto;font:12.5px/1.45 var(--mono);white-space:pre}
.md code{font:13px var(--mono);background:var(--card);border:1px solid var(--line);border-radius:4px;padding:0 3px}
.md pre code{border:0;padding:0;background:none}
code.path{cursor:pointer;text-decoration:underline dotted var(--dim)}
.md ul,.md ol{padding-left:1.4em;margin:.4em 0}
.md table{border-collapse:collapse;margin:.6em 0;font-size:14px;display:block;overflow-x:auto}
.md th,.md td{border:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}
.md li.task{list-style:none;margin-left:-1.1em}
.md .sub{color:var(--dim);font-size:14px}
.md blockquote{margin:.5em 0;padding-left:10px;border-left:3px solid var(--line);color:var(--dim)}
"""
