"""Files on the desk: browse the vault and the code, and read any file in place.

The point is the loop it replaces: asking for a file, getting it as a Discord
attachment, downloading it, deleting it, and doing that again after every
change. Here the file is read where it lives, so a refresh shows the new version.

**Read only.** Nothing here writes. The vault's rules about who edits what
(locks, one conversation per file) live in the conversations, and a second
writer would have to answer to all of them.

**Three roots and nothing else:** the vault, this code checkout (which holds
every worktree under `data/work/`), and the folder Discord and desk attachments
are saved to. A path is resolved and must still be inside its root afterwards,
so `..` and symlinks cannot reach `.env` or the rest of the box.

**Served bytes never run on the dashboard's origin.** A vault can hold HTML or
SVG, and opening one as a page here would run its script with his session. So
raw files go out with `nosniff` and a sandboxing CSP, and anything that is not
an image or a PDF is labelled plain text.
"""
import os, json, mimetypes, tempfile

from .base import *
from .base import core

HIDE = {'.git', '__pycache__', '.DS_Store', '.obsidian', '.trash', 'node_modules'}
# Key material is listed (so he knows it is there) but never served.
SECRET_SUFFIX = ('.pem', '.key', '.p12', '.age')
SECRET_NAMES = {'.env', 'id_rsa', 'id_ed25519'}
TEXT_MAX = 1_000_000
RAW_INLINE = {'image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp',
              'image/x-icon', 'image/svg+xml', 'application/pdf'}
ATTACH_DIR = os.path.join(tempfile.gettempdir(), 'zipper-discord-files')


def roots():
    """Name -> directory. The code root is the checkout this server runs from."""
    out = {'vault': core.VAULT, 'code': os.path.dirname(HERE)}
    if os.path.isdir(ATTACH_DIR):
        out['attachments'] = ATTACH_DIR
    return out


SECRET_WORDS = ('token', 'secret', 'credential', 'password')


def _secret(name):
    """Key material by its name. A machine file whose name says token or secret
    counts (`data/gh-app-token.json` is the GitHub App's live token); a note
    does not, so `Tokens and costs.md` still opens."""
    low = name.lower()
    if name in SECRET_NAMES or low.startswith('.env') or low.endswith(SECRET_SUFFIX):
        return True
    return any(w in low for w in SECRET_WORDS) and not low.endswith(('.md', '.markdown'))


def resolve(root, rel):
    """The real path of `rel` under `root`, or ValueError if it leaves the root."""
    base = roots().get(root)
    if not base:
        raise ValueError('no such root')
    base = os.path.realpath(base)
    p = os.path.realpath(os.path.join(base, (rel or '').lstrip('/')))
    if p != base and not p.startswith(base + os.sep):
        raise ValueError('outside the root')
    if any(part in ('.git',) for part in os.path.relpath(p, base).split(os.sep)):
        raise ValueError('hidden')
    return p


def where(path):
    """(root, rel) for an absolute path, or None: lets the chat open a path it mentions."""
    real = os.path.realpath(path)
    for name, base in roots().items():
        base = os.path.realpath(base)
        if real == base or real.startswith(base + os.sep):
            return name, os.path.relpath(real, base)
    return None


def listing(root, rel=''):
    p = resolve(root, rel)
    if not os.path.isdir(p):
        raise ValueError('not a folder')
    out = []
    for name in os.listdir(p):
        if name in HIDE:
            continue
        full = os.path.join(p, name)
        try:
            st = os.stat(full)
        except OSError:
            continue
        isdir = os.path.isdir(full)
        out.append({'name': name, 'dir': isdir, 'size': 0 if isdir else st.st_size,
                    'mtime': int(st.st_mtime), 'secret': (not isdir) and _secret(name)})
    out.sort(key=lambda e: (not e['dir'], e['name'].lower()))
    return {'root': root, 'path': _rel(root, p), 'entries': out}


def _rel(root, p):
    r = os.path.relpath(p, os.path.realpath(roots()[root]))
    return '' if r == '.' else r


def kind(name):
    ext = os.path.splitext(name)[1].lower()
    if ext in ('.md', '.markdown'):
        return 'markdown'
    mime = mimetypes.guess_type(name)[0] or ''
    if mime == 'application/pdf':
        return 'pdf'
    if mime.startswith('image/'):
        return 'image'
    if mime.startswith(('video/',)):
        return 'video'
    if mime.startswith(('audio/',)):
        return 'audio'
    return 'text'


def read(root, rel):
    """A file as the viewer wants it: text inline, anything else by reference."""
    p = resolve(root, rel)
    if not os.path.isfile(p):
        raise ValueError('not a file')
    name = os.path.basename(p)
    st = os.stat(p)
    res = {'root': root, 'path': _rel(root, p), 'name': name, 'size': st.st_size,
           'mtime': int(st.st_mtime), 'kind': kind(name), 'abs': p}
    if _secret(name):
        return dict(res, kind='secret')
    if res['kind'] in ('markdown', 'text'):
        with open(p, 'rb') as fh:
            raw = fh.read(TEXT_MAX + 1)
        if b'\0' in raw[:8192]:
            return dict(res, kind='binary')
        res['truncated'] = len(raw) > TEXT_MAX
        res['text'] = raw[:TEXT_MAX].decode('utf-8', 'replace')
    return res


def find(name):
    """A vault note by its wikilink name: `[[Pantry]]`, `[[Meta/Schema]]`, `[[x.png]]`."""
    name = (name or '').split('|')[0].split('#')[0].strip()
    if not name:
        return None
    base = os.path.realpath(core.VAULT)
    want = name if os.path.splitext(name)[1] else name + '.md'
    direct = os.path.join(base, want)
    if os.path.isfile(direct):
        return _rel('vault', direct)
    tail = os.sep + os.path.basename(want).lower()
    for d, dirs, files in os.walk(base):
        dirs[:] = [x for x in dirs if x not in HIDE]
        for f in files:
            full = os.path.join(d, f)
            if (os.sep + f.lower()) == tail and full.lower().endswith(want.lower()):
                return _rel('vault', full)
    return None


def serve_raw(handler, root, rel):
    """The bytes, with the headers that keep them from acting as a page."""
    p = resolve(root, rel)
    name = os.path.basename(p)
    if not os.path.isfile(p) or _secret(name):
        raise ValueError('not served')
    mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    if mime not in RAW_INLINE and not mime.startswith(('video/', 'audio/')):
        mime = 'text/plain; charset=utf-8'
    size = os.path.getsize(p)
    handler.send_response(200)
    handler.send_header('Content-Type', mime)
    handler.send_header('Content-Length', str(size))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    if mime != 'application/pdf':
        # A PDF is drawn by the browser's own viewer, which a sandbox breaks;
        # it runs no page script either way.
        handler.send_header('Content-Security-Policy', 'sandbox; default-src \'none\'; '
                            'img-src \'self\' data:; style-src \'unsafe-inline\'; media-src \'self\'')
    handler.end_headers()
    with open(p, 'rb') as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            handler.wfile.write(chunk)


def get(handler):
    """GET /api/files/*. True if handled."""
    path, _, query = handler.path.partition('?')
    if not path.startswith('/api/files/'):
        return False
    q = urllib.parse.parse_qs(query)
    root = (q.get('root') or ['vault'])[0]
    rel = (q.get('path') or [''])[0]
    if q.get('abs'):
        # An absolute path, as a conversation mentions one: found in whichever
        # root holds it, and refused like any other path if none does.
        w = where(q['abs'][0])
        root, rel = w if w else ('', '')
    try:
        if path == '/api/files/roots':
            res = {'roots': list(roots())}
        elif path == '/api/files/list':
            res = listing(root, rel)
        elif path == '/api/files/read':
            res = read(root, rel)
        elif path == '/api/files/find':
            res = {'path': find((q.get('name') or [''])[0])}
        elif path == '/api/files/where':
            w = where((q.get('abs') or [''])[0])
            res = {'root': w[0], 'path': w[1]} if w else {'root': None}
        elif path == '/api/files/raw':
            serve_raw(handler, root, rel)
            return True
        else:
            handler._send(404, json.dumps({'error': 'no such route'}), 'application/json')
            return True
    except (ValueError, OSError) as e:
        handler._send(400, json.dumps({'error': str(e)}), 'application/json')
        return True
    handler._send(200, json.dumps(res), 'application/json')
    return True
