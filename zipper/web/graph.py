"""The desk's graph: every vault note as a node, every link between notes as an edge.

Obsidian's graph view, read from the files rather than from Obsidian, so it works
without it. Links resolve the way Obsidian resolves them: `[[Name]]` is the note
with that file name wherever it sits (the shortest path when several share it),
`[[Folder/Name]]` a path ending that way, and `#heading`, `^block` and `|alias`
are dropped. Relative markdown links (`[x](Other.md)`) count too. A link inside a
code fence or inline code is an example, not a link.

**Read only, and nothing is cached on disk.** The graph is rebuilt when any
note's mtime or the set of files changes, and kept in memory until then.

`Inbox/` is machine state, not notes, and the generated `Meta/` views link
everything they list, so both are left out: the graph is what he wrote.
"""
import json, os, re, threading, urllib.parse

from .base import core
from .files import HIDE

SKIP = HIDE | {'Inbox'}
WIKI = re.compile(r'!?\[\[([^\]\n]+?)\]\]')
MDLINK = re.compile(r'\[[^\]\n]*\]\(([^)\s]+?)\)')
INLINE_CODE = re.compile(r'`[^`\n]*`')
TAG = re.compile(r'(?:^|\s)#([A-Za-z][\w/-]*)')

_lock = threading.Lock()
_cache = {'sig': None, 'graph': None}


def _files(base):
    """Every file under the vault worth a node, as vault-relative paths with mtimes."""
    out = {}
    for d, dirs, names in os.walk(base):
        rel_d = os.path.relpath(d, base)
        dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith('.')]
        for n in names:
            if n.startswith('.'):
                continue
            p = os.path.join(d, n)
            # A symlink out of the vault is not a note, and its text is not ours to read.
            if os.path.islink(p) and not os.path.realpath(p).startswith(base + os.sep):
                continue
            try:
                out[os.path.normpath(os.path.join(rel_d, n))] = os.stat(p).st_mtime
            except OSError:
                pass
    return out


def _generated(text):
    return re.search(r'^view_kind:\s*generated\s*$', text[:600], re.M) is not None


def _strip_code(text):
    return INLINE_CODE.sub('', '\n'.join(core.defenced(text.split('\n'))))


class Resolver:
    """Obsidian's link resolution over a fixed set of vault paths."""

    def __init__(self, paths):
        self.paths = set(paths)
        self.by_name = {}
        for p in sorted(paths, key=lambda p: (p.count('/'), len(p), p)):
            self.by_name.setdefault(os.path.basename(p).lower(), []).append(p)
        self.lower = {p.lower(): p for p in paths}

    def wiki(self, target):
        t = target.split('|')[0].split('#')[0].split('^')[0].strip()
        if not t:
            return None
        cands = [t] if os.path.splitext(t)[1].lower() in _EXTS else [t + '.md', t]
        for c in cands:
            c = os.path.normpath(c.lstrip('/'))
            if c.lower() in self.lower:
                return self.lower[c.lower()]
            hits = self.by_name.get(os.path.basename(c).lower(), [])
            want = '/' + c.lower()
            for h in hits:
                if ('/' + h.lower()).endswith(want):
                    return h
        return None

    def relative(self, src, href):
        if re.match(r'^[a-z]+:', href, re.I) or href.startswith('#'):
            return None
        href = urllib.parse.unquote(href.split('#')[0])
        if not href:
            return None
        p = os.path.normpath(os.path.join(os.path.dirname(src), href))
        return self.lower.get(p.lower()) or self.wiki(href)


# Extensions that make a link name a file as written; anything else is a note name.
_EXTS = {'.md', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.pdf', '.mp3', '.mp4',
         '.mov', '.wav', '.m4a', '.webm', '.csv', '.txt', '.json', '.html', '.tex', '.docx'}


def build(base=None):
    """{nodes, links} for the vault at `base`.

    A node is a note (`kind: note`), an attachment some note links (`file`), a link
    to a note that does not exist (`ghost`, Obsidian's unresolved), or a tag
    (`tag`). The page decides which kinds to draw.
    """
    base = os.path.realpath(base or core.VAULT)
    allf = _files(base)
    notes = sorted(p for p in allf if p.endswith('.md'))
    res = Resolver(list(allf))
    nodes, links = {}, set()

    def node(nid, kind, path=''):
        if nid not in nodes:
            name = os.path.basename(path)[:-3] if kind == 'note' else (
                os.path.basename(path) if kind == 'file' else nid.split(':', 1)[1])
            nodes[nid] = {'id': nid, 'name': name, 'kind': kind, 'path': path,
                          'folder': path.split('/')[0] if '/' in path else ''}
        return nid

    texts = {}
    for p in notes:
        try:
            with open(os.path.join(base, p), encoding='utf-8', errors='replace') as fh:
                texts[p] = fh.read(2_000_000)
        except OSError:
            pass
    # Generated views are neither sources nor targets: a link to Status is not a link to a note he wrote.
    generated = {p for p, t in texts.items() if _generated(t)}
    for p, text in texts.items():
        if p in generated:
            continue
        src = node(p, 'note', p)
        pairs, body = core.parse_fm(text)
        fm = core.fm_dict(pairs)
        tags = {t.strip().strip('"\'#') for t in core.as_list(fm.get('tags', ''))}
        cbody = _strip_code(body)
        tags |= set(TAG.findall(cbody))
        clean = text[:len(text) - len(body)] + '\n' + cbody      # frontmatter links count too
        targets = []
        for m in WIKI.finditer(clean):
            r = res.wiki(m.group(1))
            if r:
                targets.append(r)
            else:
                name = m.group(1).split('|')[0].split('#')[0].strip()
                if name:
                    targets.append('ghost:' + name)
        for m in MDLINK.finditer(clean):
            r = res.relative(p, m.group(1))
            if r:
                targets.append(r)
        for t in targets:
            if t in generated:
                continue
            if t.startswith('ghost:'):
                node(t, 'ghost')
            elif t.endswith('.md'):
                node(t, 'note', t)
            else:
                node(t, 'file', t)
            if t != src:
                links.add((src, t))
        for t in tags:
            # A Slack message id (`#C0BUQ44LAUT-1795476227`) looks like a tag; Obsidian would draw it, nobody wants it.
            if t and not re.search(r'\d{5,}', t):
                links.add((src, node('tag:' + t, 'tag')))

    deg = {}
    for a, b in links:
        deg[a] = deg.get(a, 0) + 1
        deg[b] = deg.get(b, 0) + 1
    for n in nodes.values():
        n['deg'] = deg.get(n['id'], 0)
    return {'nodes': list(nodes.values()),
            'links': [{'s': a, 't': b} for a, b in sorted(links)]}


def graph():
    """The current graph, rebuilt only when a file changed."""
    base = os.path.realpath(core.VAULT)
    sig = hash(frozenset(_files(base).items()))
    with _lock:
        if _cache['sig'] != sig:
            _cache['graph'] = build(base)
            _cache['graph']['sig'] = str(sig)
            _cache['sig'] = sig
        return _cache['graph']


def get(handler):
    """GET /api/desk/graph. True if handled."""
    path, _, query = handler.path.partition('?')
    if path != '/api/desk/graph':
        return False
    sig = (urllib.parse.parse_qs(query).get('sig') or [''])[0]
    g = graph()
    body = {'sig': g['sig']} if sig and sig == g['sig'] else g
    handler._send(200, json.dumps(body), 'application/json')
    return True
