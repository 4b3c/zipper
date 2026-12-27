"""zipper.secret

Putting a secret into `.env` without it passing through a Claude conversation.

    zipper secret NAME            print a one-time link to a page with one password field
    zipper secret NAME --tty      ask in this terminal instead, with a hidden prompt
    zipper secret NAME --check    say whether it is set (never what it is)

Anything typed into a Claude chat is saved in the transcript, and Claude Code has no
hidden input box. So Claude runs `zipper secret NAME`, which starts a small page in the
background and returns at once with its link; the operator opens it, pastes the value,
and it goes straight into `.env`. Claude only ever learns that it was saved.

The page is deliberately narrow: one random, unguessable path; one submission, then it
shuts down; ten minutes, then it shuts down anyway; loopback only unless `--host` says
otherwise. **In a container with a dashboard** (`ZIPPER_DASHBOARD_URL` set by `zipper
init`) the page takes a port in 8860-8869 and the link goes through the dashboard,
`<dashboard>/s/<port>/<token>`, behind its password: the person opens it in the browser
they are already using, wherever that is (docker/nginx.py). It writes through
`setup.env_set`, the same writer as everything else, so `.env` stays 600.
"""
import getpass, html, os, secrets, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from . import core

LIFETIME = 600
NAME_OK = set('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_')

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>zipper: %(name)s</title>
<style>%(css)s</style>
<h2>%(name)s</h2>
<p>Paste the value. It is written to this zipper's <code>.env</code> and never shown to Claude.</p>
<form method="post"><input type="password" name="value" autofocus autocomplete="off">
<button>Save</button></form>
<p class="s">This page works once and closes in ten minutes.</p>"""

DONE = """<!doctype html><meta charset="utf-8"><title>saved</title>
<style>%(css)s</style>
<h2>Saved %(name)s.</h2><p>You can close this tab and tell Claude it's done.</p>"""


# The app's palette, so this page looks like the rest of Zipper.
from .web import theme
_CSS = theme.PALETTE + theme.BASE + (
    'body{max-width:32em;margin:4em auto;padding:0 1em}'
    'input{font:inherit;width:100%;padding:.5em .7em;color:var(--fg);background:var(--card);'
    'border:1px solid var(--line);border-radius:6px}input:focus{outline:none;border-color:var(--dim)}'
    'button{margin-top:1em;padding:.45em 1.2em}.s{color:var(--dim);font-size:.9em}'
    'code{font:14px var(--mono)}')


def valid_name(name):
    return bool(name) and set(name) <= NAME_OK and not name[0].isdigit()


def serve(name, host, port, token, lifetime=LIFETIME):
    """Serve the page until one value is saved or `lifetime` passes. Returns True if saved."""
    from .setup import env_set
    saved = threading.Event()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass                        # the path is the secret's key; keep it out of logs

        def _send(self, code, body):
            b = body.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path != '/' + token or saved.is_set():
                return self._send(404, 'gone')
            self._send(200, PAGE % {'name': html.escape(name), 'css': _CSS})

        def do_POST(self):
            if self.path != '/' + token or saved.is_set():
                return self._send(404, 'gone')
            n = int(self.headers.get('Content-Length') or 0)
            value = parse_qs(self.rfile.read(n).decode('utf-8')).get('value', [''])[0].strip()
            if not value:
                return self._send(200, PAGE % {'name': html.escape(name), 'css': _CSS})
            try:
                env_set(name, value)
            except ValueError:
                # A line break or control character: it would write a second line.
                return self._send(200, PAGE % {'name': html.escape(name), 'css': _CSS})
            saved.set()
            self._send(200, DONE % {'name': html.escape(name), 'css': _CSS})

    srv = HTTPServer((host, port), H)
    srv.timeout = 1
    end = time.time() + lifetime
    while not saved.is_set() and time.time() < end:
        srv.handle_request()
    srv.server_close()
    return saved.is_set()


def _free_port(host):
    import socket
    s = socket.socket()
    s.bind((host, 0))
    port = s.getsockname()[1]
    s.close()
    return port


PROXY_PORTS = range(8860, 8870)


def _proxy_port():
    import socket
    for port in PROXY_PORTS:
        s = socket.socket()
        try:
            s.bind(('127.0.0.1', port))
            return port
        except OSError:
            continue
        finally:
            s.close()
    return None


def dashboard_url():
    """The dashboard's own address when secret pages can go through it, else ''."""
    if not os.environ.get('ZIPPER_NGINX'):
        return ''
    return (core.cfg('ZIPPER_DASHBOARD_URL') or '').rstrip('/')


def start_page(name, host='127.0.0.1'):
    """Start the page in a detached process; return its URL at once."""
    token = secrets.token_urlsafe(24)
    dash = dashboard_url() if host == '127.0.0.1' else ''
    port = _proxy_port() if dash else None
    if port:
        _spawn(name, '127.0.0.1', port, token)
        return '%s/s/%d/%s' % (dash, port, token)
    port = _free_port(host)
    _spawn(name, host, port, token)
    return 'http://%s:%d/%s' % (host, port, token)


def _spawn(name, host, port, token):
    subprocess.Popen([sys.executable, '-m', 'zipper', '_secret_page', name, host, str(port), token],
                     start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.3)


def ask_discord(name, label, calendar=False, kind=None):
    """Post a button in this conversation's thread that opens a private form
    (bot/secretask.py). Returns the exit code."""
    tid = os.environ.get('ZIPPER_DISCORD_THREAD')
    if not tid:
        print('secret: --discord works in a Discord conversation; here, use the page '
              '(`zipper secret %s`)' % name)
        return 1
    from . import chat
    kind = kind or ('calendar' if calendar else 'env')
    try:
        res = chat._bot('/secretask', {'thread_id': tid, 'name': name, 'label': label or name,
                                        'kind': kind})
    except Exception as e:
        body = getattr(e, 'read', lambda: b'')()
        print('secret: the bot refused: %s %s' % (e, body.decode('utf-8', 'replace')[:200]))
        return 1
    print('Posted a button in this thread, and the same form under this command on the '
          'desk; he can answer either. Whatever they paste goes straight to %s; you '
          'will get a "[secret] ..." message saying it was saved, never the value. '
          'End your turn now.' % {'calendar': 'the "%s" calendar' % name,
                                  'google': 'the Google sign-in'}.get(kind, '.env as ' + name))
    return 0


def cmd_secret(a):
    name = a.name.strip()
    if getattr(a, 'discord', None) is not None:
        return ask_discord(name, a.discord, calendar=a.calendar)
    if getattr(a, 'calendar', False):
        print('secret: --calendar goes with --discord')
        return 1
    if not valid_name(name):
        print('secret: %r is not a variable name (A-Z, 0-9, _)' % name)
        return 1
    if a.check:
        print('%s is %s' % (name, 'set' if core.cfg(name) else 'NOT set'))
        return 0
    if a.tty:
        v = getpass.getpass('%s (hidden): ' % name).strip()
        if not v:
            print('nothing entered; unchanged')
            return 1
        from .setup import env_set
        try:
            env_set(name, v)
        except ValueError as e:
            print('secret: not saved -- %s' % e)
            return 1
        print('saved %s to %s' % (name, core.ENV_FILE))
        return 0
    url = start_page(name, a.host)
    print('Open this link and paste %s there (works once, for ten minutes):' % name)
    print('  %s' % url)
    if a.host in ('127.0.0.1', 'localhost') and '/s/' not in url:
        print('On another computer? Forward the port first: ssh -L %s:127.0.0.1:%s <this machine>,'
              % (url.split(':')[2].split('/')[0], url.split(':')[2].split('/')[0]))
        print('or run `zipper secret %s --tty` in a terminal on this machine.' % name)
    print('Then: `zipper secret %s --check`.' % name)
    return 0


def cmd_secret_page(a):
    """The detached page process (`zipper _secret_page`)."""
    return 0 if serve(a.name, a.host, int(a.port), a.token) else 1
