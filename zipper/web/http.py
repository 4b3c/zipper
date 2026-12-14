"""The HTTP handler and the entry point.

Routing, the SSE endpoint, the JSON API, and `main()`. Every branch here
delegates: nothing in this module decides anything about the vault.

Split out of `zipper/serve.py` on 2026-09-07. That file had grown to 2,788
lines, which meant no part of it could be read without loading all of it.
"""
from .base import *
from .base import box, core, canvas, chat, inputs, conversations, events, gh, google, hours, ics, metrics, usage
from .conv import (PASTE_DIR, TTYD, _prune_pastes, _queue_prompt, close_conversation,
                   conversation_rows,
                   current_conversation, new_conversation, newest_buffer,
                   open_conversation, start_session)
from . import extapi, desk
from .data import close_task, delete_task, toggle_done, week_worklist, worklist_at
from .live import live_sig
from .feed import (SUBS, SUBS_LOCK, do_refresh, emit_diff, feed_load, feed_mark,
                   feed_mark_all, feed_rows, feed_watch, notes_watch, publish,
                   snapshot_data)
from .render import _list_page, _views_page, views_blob
from . import home, login
from .. import claudelogin, convhead, stopturn, turnstatus


# ---------------------------------------------------------------- http

SRV = {'server': None, 'clients': 0, 'quit_timer': None, 'daemon': False, 'dashboard': True}

# With the dashboard scoop off this process is only the core's relay: the bot hands
# each Discord message in here, and scoops post readings. Everything else is a page.
RELAY_GET = ('/api/conversations', '/health')
LOGIN_LOCK = threading.Lock()
RELAY_POST = ('/discord', '/api/canvas', '/api/hours', '/api/msg')


def _relay_only_refuses(method, path):
    if SRV['dashboard']:
        return False
    if method == 'GET':
        return path not in RELAY_GET
    return path not in RELAY_POST and not path.startswith('/api/inputs/')

def _maybe_quit():
    """Last tab closed -> stop. A reload also drops the SSE stream, so wait a
    beat before believing it: a grace window tells a reload from a real close."""
    if SRV['clients'] > 0:
        return
    if SRV.get('daemon'):
        return          # always-on: the browser is a viewer, not the owner
    print('no clients left - shutting down')
    threading.Thread(target=SRV['server'].shutdown, daemon=True).start()

def client_gone():
    SRV['clients'] -= 1
    if SRV['quit_timer']:
        SRV['quit_timer'].cancel()
    SRV['quit_timer'] = threading.Timer(4.0, _maybe_quit)
    SRV['quit_timer'].daemon = True
    SRV['quit_timer'].start()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (self.address_string(), fmt % args))

    def _stop(self, tid):
        """`stop` in a thread: end its turn and queue, then ask what to do instead.
        With nothing running, say so and start nothing -- a bare "stop" is not a task."""
        tid = str(tid)
        if not (convhead.turn_running(tid) or turnstatus._turn_process(tid)):
            chat.discord_send('Nothing is running, so there is nothing to stop.', thread_id=tid)
            self._send(200, json.dumps({'ok': True, 'stopped': []}), 'application/json')
            return
        pids = stopturn.stop(tid)
        chat.discord_typing(False, tid)
        chat.discord_status(False, tid, label='stopped')    # bot/status.py STOPPED
        chat.discord_send(stopturn.ASK, thread_id=tid)
        publish('status', 'stopped     thread %s (%d process(es))' % (tid, len(pids)))
        self._send(200, json.dumps({'ok': True, 'stopped': pids}), 'application/json')

    def _send(self, code, body, ctype='text/html; charset=utf-8'):
        raw = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(raw)

    def _redirect(self, where, cookie=None):
        self.send_response(303)
        self.send_header('Location', where)
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.send_header('Content-Length', '0')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def _login_get(self):
        """/login, /logout and nginx's /auth/check. True if this request was one."""
        path, _, query = self.path.partition('?')
        if path == '/auth/check':
            # nginx's auth_request: 204 lets the request through, 401 sends it to /login.
            self._send(204 if login.valid(self.headers.get('Cookie')) else 401, b'')
        elif path == '/login':
            # nginx appends the original URI unescaped, so `next` is everything after
            # it: a page with its own `&` query must come back whole.
            nxt = query.split('next=', 1)[1] if query.startswith('next=') else '/'
            self._send(200, login.page(nxt))
        elif path == '/logout':
            self._redirect('/login', login.set_cookie(
                '', 0, secure=login.over_https(self.headers)))
        else:
            return False
        return True

    def _login_post(self):
        n = int(self.headers.get('Content-Length', 0) or 0)
        form = urllib.parse.parse_qs(self.rfile.read(min(n, 8192)).decode('utf-8', 'replace'))
        get = lambda k: (form.get(k) or [''])[0]
        nxt = login.safe_next(get('next'))
        # One check at a time, and a wrong one holds the line for a second: requests
        # are served in parallel, so a sleep alone would not slow parallel guesses.
        with LOGIN_LOCK:
            ok = login.check(get('username'), get('password'))
            if not ok:
                time.sleep(1)
        if ok:
            self._redirect(nxt, login.set_cookie(
                login.make(), secure=login.over_https(self.headers)))
        else:
            self._send(401, login.page(nxt, 'Wrong username or password.'))

    def _ext(self, name):
        """Serve a built extension artifact. Two filenames, nothing else.

        Firefox will not install an .xpi served as anything but
        `application/x-xpinstall`; as octet-stream it downloads it as a file
        instead, which looks like the update silently doing nothing.
        """
        root = ext.OUT   # data/ext/, where `zipper ext build` writes
        # A browser-supplied path joined to a directory: refuse anything that is
        # not a plain filename, rather than trusting normalisation to save us.
        if not name or '/' in name or '\\' in name or name.startswith('.'):
            return self._send(404, json.dumps({'error': 'no such artifact'}),
                              'application/json')
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            return self._send(404, json.dumps({'error': 'no such artifact'}),
                              'application/json')
        ctype = ('application/x-xpinstall' if name.endswith('.xpi')
                 else 'application/json')
        # Log who asked. Every request arrives from 127.0.0.1 because
        # `tailscale serve` proxies them, so the request line alone cannot tell
        # one machine from another -- and "the download succeeded but nothing
        # installed" is a question about *which* browser, on which OS.
        ua = self.headers.get('User-Agent', '-')
        sys.stderr.write('ext: %s <- %s | %s\n' % (
            name, self.headers.get('X-Forwarded-For', 'local'), ua))
        sys.stderr.flush()
        with open(path, 'rb') as fh:
            self._send(200, fh.read(), ctype)

    def do_OPTIONS(self):
        self._send(204, b'')

    def do_GET(self):
        core.TODAY = datetime.date.today()
        if self.path == '/health':
            self._send(200, json.dumps({'ok': True, 'dashboard': SRV['dashboard']}),
                       'application/json')
            return
        if _relay_only_refuses('GET', self.path):
            self._send(404, 'the dashboard scoop is off', 'text/plain; charset=utf-8')
            return
        if self._login_get():
            return
        if desk.get(self):              # /desk and /api/desk/* (zipper/web/desk.py)
            return
        if self.path == '/' or self.path.startswith('/?'):
            # The front page. `?day=` selects which day the schedule draws;
            # anything else is ignored rather than guessed at.
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            day = (q.get('day') or [''])[0]
            if not re.match(r'^\d{4}-\d{2}-\d{2}$', day or ''):
                day = None
            self._send(200, home.page(day))
        elif self.path == '/events':
            self._events()
        elif self.path.split('?')[0] == '/api/tmuxbuffer':
            # Claude Code does its own mouse selection -- that is why xterm sees
            # none -- and copies what you highlight into a *tmux* buffer, saying
            # "copied N chars to tmux buffer". That text lives on the box. This
            # hands the newest one to the page so it can put it on the operator's
            # actual clipboard, which is the thing they asked for.
            q = urllib.parse.parse_qs(self.path.partition('?')[2])
            seen = (q.get('seen') or [''])[0]
            self._send(200, json.dumps(newest_buffer(seen)), 'application/json')
        elif self.path.split('?')[0] == '/api/usage':
            q = urllib.parse.parse_qs(self.path.partition('?')[2])
            self._send(200, json.dumps(usage.read(force=bool(q.get('force')))),
                       'application/json')
        elif self.path == '/api/conversations':
            self._send(200, json.dumps({'conversations': conversation_rows()}),
                       'application/json')
        elif self.path.split('?')[0] == '/api/state':
            with LOCK:
                st = dict(STATE)
            st['ages'] = {k: ago(v) for k, v in freshness().items()}
            q = urllib.parse.parse_qs(self.path.partition('?')[2])
            path = (q.get('path') or [''])[0]
            st['sig'] = live_sig((q.get('day') or [None])[0],
                                 path[3:].strip('/') if path.startswith('/p/') else '')
            st['clients'] = SRV['clients']
            self._send(200, json.dumps(st), 'application/json')
        elif self.path.split('?')[0] == '/oauth/google/callback':
            # Where Google sends them back. This is the only unauthenticated
            # path that writes a credential, so it does exactly one thing with
            # exactly one input and says so in plain text -- they are looking at
            # this page in a browser, not at a JSON body.
            q = urllib.parse.parse_qs(self.path.split('?', 1)[-1])
            code = (q.get('code') or [''])[0]
            err = (q.get('error') or [''])[0]
            if err:
                msg = 'Google refused: %s' % err
            elif not code:
                msg = 'No code in the callback. Start again from `zipper google --auth`.'
            else:
                try:
                    google.exchange(code)
                    msg = ('Authorized. The refresh token is in .env — this '
                           'page can be closed, and it will not be needed again.')
                except Exception as e:
                    msg = 'Exchange failed: %s' % e
            self._send(200, msg, 'text/plain; charset=utf-8')
        elif self.path.split('?')[0] == '/api/hours':
            # What the sheet is missing. The extension asks on page load and
            # writes these rows; it never decides what an hour is. Times are
            # already rendered in their convention (24h only across noon), so
            # the browser copies cells and does no arithmetic.
            self._send(200, json.dumps({'pending': hours.to_write(),
                                        'sheet_id': hours.SHEET_ID,
                                        'tab': hours._load().get('sheet', {}).get('tab')}),
                       'application/json')
        elif self.path.split('?')[0] == '/api/canvasfiles':
            # Which of a course's files the box already has, so the extension
            # sends only new or changed ones.
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                self._send(200, json.dumps(extapi.have((q.get('course') or [''])[0])),
                           'application/json')
            except ValueError as e:
                self._send(400, json.dumps({'ok': False, 'error': str(e)}), 'application/json')
        elif self.path.split('?')[0] == '/api/worklist':
            # What the extension draws in Canvas' sidebar: this Monday-Sunday
            # week, Canvas only, built on the same `week_canvas` behind the
            # dashboard's week card so "this week" means one thing. The
            # selection is made here and not in the browser for the same reason
            # the ordering is -- two surfaces that decide for themselves what
            # counts as this week will disagree, and the sidebar is the one
            # place they would not think to doubt it.
            # Log the caller for the same reason `/ext/` does: `tailscale serve`
            # makes every request arrive from 127.0.0.1, so without this a rate
            # measured here cannot be attributed to a machine -- and "is the
            # panel refetching too often" is a question about one browser.
            sys.stderr.write('worklist: %s | %s\n' % (
                self.headers.get('X-Forwarded-For', 'local'),
                self.headers.get('User-Agent', '-')[:60]))
            sys.stderr.flush()
            # `?offset=N` is weeks from this one. The browser names a step, not a
            # date, so which Monday a week starts on is decided here alone.
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                offset = max(-52, min(52, int((q.get('offset') or ['0'])[0])))
            except ValueError:
                offset = 0
            self._send(200, json.dumps(worklist_at(offset)), 'application/json')
        elif self.path == '/ext' or self.path.startswith('/ext/'):
            # The extension's own update channel. Firefox polls `updates.json`
            # on its own schedule and fetches the `.xpi` named there, so this is
            # the only route on this server whose caller is a browser's add-on
            # manager rather than a page. Served from data/ext/, written by
            # `zipper ext build`.
            self._ext(self.path[5:].strip('/'))
        elif self.path == '/views' or self.path.startswith('/views/'):
            key = self.path[7:].strip('/') or (views_blob().get('pages') or [{'key': ''}])[0]['key']
            page = _views_page(key)
            if page is None:
                self._send(404, '<p>no such view page</p>')
            else:
                self._send(200, page)
        elif self.path.split('?')[0].startswith('/p/'):
            from .board import page as board_page
            key = urllib.parse.unquote(self.path.split('?')[0][3:].strip('/'))
            page = board_page(key)
            if page is None:
                self._send(404, '<p>no such page -- see scoops.dashboard.pages</p>')
            else:
                self._send(200, page)
        elif self.path in ('/tasks', '/canvas'):
            self._send(200, _list_page('task' if self.path == '/tasks' else 'canvas'))
        elif self.path == '/bookmarklet':
            base = 'http://%s' % self.headers.get('Host', 'localhost')
            code = BOOKMARKLET % ((core.TODAY - datetime.timedelta(days=14)).isoformat(),
                                  (core.TODAY + datetime.timedelta(days=120)).isoformat(), base)
            self._send(200, '<!doctype html><meta charset=utf-8><title>Bookmarklet</title>'
                            '<p>Drag to your bookmarks bar, then click it on your Canvas host:</p>'
                            '<p><a href="%s">Send Canvas &rarr; Zipper</a></p>' % html.escape(code))
        else:
            self._send(404, 'not found', 'text/plain; charset=utf-8')

    def _events(self):
        q = []
        with SUBS_LOCK:
            SUBS.append(q)
        SRV['clients'] += 1
        if SRV['quit_timer']:
            SRV['quit_timer'].cancel()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'keep-alive')
        self.end_headers()
        try:
            while True:
                if q:
                    ev = q.pop(0)
                    self.wfile.write(('event: %s\ndata: %s\n\n'
                                      % (ev['kind'], json.dumps(ev))).encode())
                else:
                    self.wfile.write(b': ping\n\n')     # detects a closed tab
                    time.sleep(0.5)
                self.wfile.flush()
        except Exception:
            pass
        finally:
            with SUBS_LOCK:
                if q in SUBS:
                    SUBS.remove(q)
            client_gone()

    def _extapi_post(self):
        # The extension's two pushes (zipper/web/extapi.py). A file arrives as
        # raw bytes with its description in headers; site time as JSON.
        n = int(self.headers.get('Content-Length', 0) or 0)
        if n > extapi.MAX_BYTES + 1024:
            self._send(413, json.dumps({'ok': False, 'error': 'over the size cap'}),
                       'application/json')
            return
        raw = self.rfile.read(n) if n else b''
        try:
            if self.path.split('?')[0] == '/api/sitetime':
                res = extapi.receive_sitetime(json.loads(raw.decode('utf-8') or '{}'))
            else:
                res = extapi.receive_file(self.headers, raw)
            self._send(200, json.dumps(res), 'application/json')
        except ValueError as e:
            self._send(400, json.dumps({'ok': False, 'error': str(e)}), 'application/json')

    def do_POST(self):
        core.TODAY = datetime.date.today()
        if _relay_only_refuses('POST', self.path):
            self._send(404, 'the dashboard scoop is off', 'text/plain; charset=utf-8')
            return
        if self.path == '/login':
            self._login_post()
            return
        if desk.post(self):
            return
        if self.path.split('?')[0] in ('/api/sitetime', '/api/canvasfiles'):
            self._extapi_post()
            return
        if self.path.startswith('/api/card/'):
            # A card's button: /api/card/<card id>/<action>, JSON args in the body,
            # handled by that card's backend (zipper/web/cards.py).
            from .cards import act
            parts = self.path.split('?')[0].split('/')
            n = int(self.headers.get('Content-Length', 0))
            try:
                body = json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
            except ValueError:
                body = {}
            res = act(parts[3] if len(parts) > 3 else '', parts[4] if len(parts) > 4 else '',
                      body.get('args'), body.get('day'))
            self._send(200 if res['ok'] else 400, json.dumps(res), 'application/json')
            return
        if self.path == '/api/refresh' or self.path.startswith('/api/pull/'):
            # /api/pull/<scoop>: a card's own refresh button. /api/refresh: all.
            name = self.path[len('/api/pull/'):] if self.path.startswith('/api/pull/') else ''
            threading.Thread(target=do_refresh, args=([name] if name else None,),
                             daemon=True).start()
            self._send(202, json.dumps({'ok': True}), 'application/json')
        elif self.path == '/api/session':
            n = int(self.headers.get('Content-Length', 0))
            mode = 'blank'
            if n:
                try:
                    mode = json.loads(self.rfile.read(n).decode('utf-8')).get('mode', 'blank')
                except Exception:
                    pass
            self._send(200, json.dumps(start_session(mode) or {'ok': False}), 'application/json')
        elif self.path == '/api/clipdebug':
            # The clipboard is the one thing here that cannot be tested from
            # this box: whether it works depends on the browser, and on whether
            # the page is a secure context. So the page says what happened and
            # it lands in the journal, where it can be read instead of guessed.
            n = int(self.headers.get('Content-Length', 0))
            try:
                d = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
            except Exception:
                d = {}
            print('[clip] %s' % json.dumps(d, sort_keys=True)[:400], flush=True)
            self._send(200, json.dumps({'ok': True}), 'application/json')
        elif self.path == '/api/copybuffer':
            # A selection should land in the tmux paste buffer as well as the
            # browser's clipboard. They are different clipboards: the browser's
            # is the operator's own machine, tmux's is inside the box, and
            # pasting from one pane into another wants the second.
            n = int(self.headers.get('Content-Length', 0))
            try:
                d = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
            except Exception:
                d = {}
            text = d.get('text') or ''
            if not text:
                self._send(400, json.dumps({'error': 'text required'}), 'application/json')
                return
            tid = str(d.get('thread_id') or '') or current_conversation()
            if not tid:
                self._send(400, json.dumps({'error': 'no conversation'}), 'application/json')
                return
            # Always `conversations.target()`, never a hand-built session name:
            # it is the one place that knows how to name a pane exactly, and
            # tmux would otherwise resolve `-t` by prefix onto a neighbour.
            try:
                tmux = shutil.which('tmux')
                subprocess.run([tmux, 'load-buffer', '-b', 'zipper-copy', '-'],
                               input=text.encode('utf-8'), check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run([tmux, 'display-message', '-t', conversations.target(tid),
                                'copied %d chars to tmux buffer' % len(text)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._send(200, json.dumps({'ok': True, 'chars': len(text)}),
                           'application/json')
            except Exception as e:
                self._send(500, json.dumps({'error': str(e)}), 'application/json')
        elif self.path == '/api/pasteimage':
            # An image on the clipboard is not text and cannot be typed into a
            # terminal. The browser can read it, so it posts the bytes here and
            # gets back a path -- which *is* text, and which Claude Code opens.
            n = int(self.headers.get('Content-Length', 0))
            ctype = (self.headers.get('Content-Type') or '').split(';')[0].strip()
            if n <= 0 or n > 16 * 1024 * 1024:
                self._send(400, json.dumps({'error': 'empty or too large (16MB max)'}),
                           'application/json')
                return
            ext = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif',
                   'image/webp': '.webp'}.get(ctype)
            if not ext:
                self._send(400, json.dumps({'error': 'unsupported type %s' % ctype}),
                           'application/json')
                return
            try:
                os.makedirs(PASTE_DIR, exist_ok=True)
                name = datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + ext
                path = os.path.join(PASTE_DIR, name)
                with open(path, 'wb') as fh:
                    fh.write(self.rfile.read(n))
                _prune_pastes()
                self._send(200, json.dumps({'ok': True, 'path': path}), 'application/json')
            except Exception as e:
                self._send(500, json.dumps({'error': str(e)}), 'application/json')
        elif self.path == '/api/newconversation':
            self._send(200, json.dumps(new_conversation()), 'application/json')
        elif self.path == '/api/conversation':
            n = int(self.headers.get('Content-Length', 0))
            try:
                d = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
            except Exception:
                d = {}
            self._send(200, json.dumps(open_conversation(str(d.get('thread_id') or ''))),
                       'application/json')
        elif self.path == '/api/closeconversation':
            n = int(self.headers.get('Content-Length', 0))
            try:
                d = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
            except Exception:
                d = {}
            self._send(200, json.dumps(close_conversation(str(d.get('thread_id') or ''))),
                       'application/json')
        elif self.path == '/api/eventnote':
            n = int(self.headers.get('Content-Length', 0))
            try:
                d = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
                summary = (d.get('summary') or '').strip()
                day = (d.get('date') or '').strip()
                if not summary or not re.match(r'^\d{4}-\d{2}-\d{2}$', day):
                    raise ValueError('need summary and date')

                class _A:                      # events.cmd_event's argparse shape
                    match = summary
                    date = day
                    about = None
                    why = None
                buf = io.StringIO()
                old, sys.stdout = sys.stdout, buf
                try:
                    rc = events.cmd_event(_A())
                finally:
                    sys.stdout = old
                out = buf.getvalue().strip()
                if rc != 0:
                    raise ValueError(out.split('\n')[0] or 'no matching event')
                # the client re-fetches the panel itself; no SSE kind fits this
                self._send(200, json.dumps({'ok': True, 'msg': out}), 'application/json')
            except Exception as e:
                self._send(400, json.dumps({'error': str(e)[:80]}), 'application/json')
        elif self.path == '/api/newsession':
            # Was: kill the single fixed tmux session so the next attach started
            # a fresh conversation. There is no single session now, and starting
            # one closes none, so this is /api/newconversation by another name.
            self._send(200, json.dumps(new_conversation()), 'application/json')
        elif self.path == '/api/done':
            n = int(self.headers.get('Content-Length', 0))
            try:
                key = json.loads(self.rfile.read(n).decode('utf-8'))['key']
                self._send(200, json.dumps(toggle_done(key)), 'application/json')
            except Exception as e:
                self._send(400, json.dumps({'error': str(e)}), 'application/json')
        elif self.path == '/api/closetask':
            n = int(self.headers.get('Content-Length', 0))
            try:
                body = json.loads(self.rfile.read(n).decode('utf-8'))
                self._send(200, json.dumps(close_task(body['key'], body.get('reason', ''))),
                           'application/json')
            except Exception as e:
                self._send(400, json.dumps({'error': str(e)}), 'application/json')
        elif self.path == '/api/deltask':
            n = int(self.headers.get('Content-Length', 0))
            try:
                key = json.loads(self.rfile.read(n).decode('utf-8'))['key']
                self._send(200, json.dumps(delete_task(key)), 'application/json')
            except Exception as e:
                self._send(400, json.dumps({'error': str(e)}), 'application/json')
        # No /api/queuedone. Crossing a queue row off from the browser is gone;
        # the endpoint went with the button rather than being left as a live
        # route with no caller, which is how a "removed" feature comes back.
        # `feed_mark` itself stays -- --mark and `zipper commit` both need it.
        elif self.path == '/discord':
            # The bot posts every message it sees here. It is loopback-only and
            # unauthenticated, exactly like the rest of this server.
            try:
                n = int(self.headers.get('Content-Length', 0))
                body = json.loads(self.rfile.read(n) or b'{}')
            except Exception:
                self._send(400, json.dumps({'error': 'bad json'}), 'application/json')
                return
            text = (body.get('content') or body.get('prompt') or '').strip()
            if not text:
                self._send(400, json.dumps({'error': 'content required'}),
                           'application/json')
                return
            tid = body.get('discord_thread_id')
            if not tid:
                # Every conversation is keyed on a thread -- that is what the
                # reply forwarding posts to -- so a message with no thread has
                # nowhere to be answered. The bot opens one before posting here.
                self._send(400, json.dumps({'error': 'no thread'}),
                           'application/json')
                return

            # `/login` and the code it waits for never reach Claude: they are
            # for when Claude is signed out and can answer nothing. Any thread
            # will do, including one whose conversation is gone.
            if claudelogin.is_login(text) or claudelogin.takes(tid, text):
                if claudelogin.is_login(text):
                    fn, args = claudelogin.start, (tid,)
                else:
                    fn, args = claudelogin.submit, (tid, text)
                threading.Thread(target=fn, args=args, daemon=True).start()
                publish('status', 'login       thread %s' % tid)
                self._send(200, json.dumps({'ok': True, 'login': True}),
                           'application/json')
                return

            # A thread is a conversation. Its own instance gets the message,
            # started or resumed as needed, and Discord shows the typing
            # indicator until that instance answers -- chat.discord_send
            # clears it, so every reply path ends the indicator exactly once.
            known = bool(conversations.load().get(str(tid)))
            if not known and not body.get('opening'):
                # A thread Zipper has never seen, and this message did not
                # create it: the conversation it belonged to is gone. Refuse,
                # and let the bot say so in the thread. Starting a fresh session
                # here would answer underneath a visible history it has not read
                # -- continuous to look at, amnesiac in fact.
                self._send(404, json.dumps({'ok': False,
                                            'error': 'no conversation'}),
                           'application/json')
                return

            if stopturn.is_stop(text):
                self._stop(tid)
                return
            title = ' '.join(text.split())[:60]
            if body.get('topic') and not known:
                # Opened in a topic's own channel: the conversation starts from
                # the topic's purpose and context, not from nothing.
                from .. import scoops
                if scoops.is_enabled('topics'):
                    text = scoops.load('topics').conversation(body['topic'], text)
                    # Remembered on the row, so a peer's message for this topic can
                    # find the conversation while it is warm (topics: routed).
                    conversations.touch(str(tid), topic=body['topic'])
            # The first message after a stop tells Claude its last turn was cut off.
            text = stopturn.take_note(tid) + text
            chat.discord_typing(True, tid)
            chat.discord_status(True, tid)
            if not (conversations.load().get(str(tid)) or {}).get('title'):
                # The thread's name in Discord is the first line of the
                # message that opened it; the chat list should read the same
                # rather than showing an id nobody recognises.
                conversations.touch(str(tid), title=title)
            res = conversations.deliver(str(tid), text,
                                        body.get('source', 'discord'))
            if res.get('ok'):
                publish('status', 'terminal    %s -> thread %s (%s)'
                        % (body.get('source', 'discord'), tid, res.get('state')))
            elif not turnstatus.activity(str(tid))[0]:
                # Failed -- but a follow-up can fail while the turn before it
                # is still working, and that turn keeps its indicator and status.
                chat.discord_typing(False, tid)
                chat.discord_status(False, tid, label='undelivered')
            self._send(200 if res.get('ok') else 503, json.dumps(res),
                       'application/json')
        elif (self.path.startswith('/api/inputs/')
              or self.path in ('/api/canvas', '/api/hours', '/api/msg')):
            # A pushed input: the browser read something this machine cannot, and
            # hands it over. `/api/canvas` and `/api/hours` are the paths the
            # extension and bookmarklet already use, kept as aliases.
            name = input_name(self.path)
            inp = inputs.get(name) if name else None
            if not inp or not hasattr(inp, 'receive'):
                self._send(404, json.dumps({'error': 'no input %r takes posts' % name}),
                           'application/json')
                return
            n = int(self.headers.get('Content-Length', 0))
            try:
                before = snapshot_data()
                body = json.loads(self.rfile.read(n).decode('utf-8'))
                if name == 'peers':     # who sent it: nginx's X-Real-IP, see docker/nginx.py
                    res = inp.receive(body, source=self.headers.get('X-Real-IP'))
                else:
                    res = inp.receive(body)
                emit_diff(before, snapshot_data())
                publish('source', name)
                self._send(200, json.dumps(res), 'application/json')
            except Exception as e:
                self._send(400, json.dumps({'error': str(e)}), 'application/json')
        else:
            self._send(404, 'not found', 'text/plain; charset=utf-8')


def input_name(path):
    """The input a POST path feeds, or None. Peers come in on `/api/msg` and nowhere
    else: that is the one path nginx's peer port serves and sets X-Real-IP for, and
    the sender check rests on that header (scoops/peers). `/api/inputs/peers` would
    reach the same input from the dashboard's port, with a header the client chose."""
    if path == '/api/msg':
        return 'peers'
    name = path.rsplit('/', 1)[-1]
    return None if name == 'peers' else name


BOOKMARKLET = (
    "javascript:(async()=>{let u='/api/v1/planner/items?start_date=%s&end_date=%s&per_page=100',a=[];"
    "while(u){const r=await fetch(u,{credentials:'same-origin'});let t=await r.text();"
    "if(t.startsWith('while(1);'))t=t.slice(9);a.push(...JSON.parse(t));"
    "const m=(r.headers.get('Link')||'').match(/<([^>]+)>;\\s*rel=\"next\"/);u=m?m[1]:null;}"
    "await fetch('%s/api/canvas',{method:'POST',headers:{'Content-Type':'application/json'},"
    "body:JSON.stringify(a)});alert('sent '+a.length+' items to Zipper');})()")


def conversation_reaper():
    """Warn conversations before their prompt cache goes cold, then close them.

    The message is the point, not the kill: an idle instance costs nothing, but
    the next message to a cold one is re-read from scratch at full price. The
    operator asked to know that before they type, not after -- which is why the
    notice goes out at `IDLE_NOTICE`, while answering is still cheap, and the
    close follows at `IDLE_EXPIRY`. `reap` returns only what it closed; the
    warnings announce themselves in the thread, appended to its last message so
    they don't notify, and a closed conversation's thread is archived.
    """
    def notify(tid, text):
        chat.discord_append(text, thread_id=tid)
    while True:
        time.sleep(120)
        try:
            for tid in conversations.reap(notify=notify):
                # Status, not an event. A conversation going idle is the
                # machinery talking about itself -- it happened to Zipper, not
                # to the operator's work, and it has no system, no action and nothing
                # to bookkeep against. It reached the queue as a transient row
                # for a while, which meant the one channel that is supposed to
                # be "things needing a decision" carried housekeeping too.
                publish('status', 'conversation %s closed (idle)' % tid)
                try:
                    chat.discord_archive(tid)
                except Exception as e:
                    # Once closed, reap never returns it again, so a failed
                    # archive is not retried; Discord's own 24h archive catches it.
                    print('[reaper] archive %s: %s' % (tid, e))
        except Exception as e:
            print('[reaper] %s' % e)
        try:
            desk.prune_daily()
        except Exception as e:
            print('[reaper] prune: %s' % e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=int(os.environ.get('ZIPPER_PORT') or 8800))
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--open', action='store_true', help='open a browser and exit when it closes')
    ap.add_argument('--no-terminal', action='store_true', help='skip the embedded Claude session')
    # Defaults come from the environment so a systemd EnvironmentFile can set
    # them; the flags still win when both are given.
    ap.add_argument('--term-host', default=os.environ.get('ZIPPER_TERM_HOST', '127.0.0.1'),
                    help='ttyd -W is a live shell; leave on loopback unless you mean it')
    ap.add_argument('--term-cred', default=os.environ.get('ZIPPER_TERM_CRED', ''),
                    help='user:password for the terminal; REQUIRED to bind it off loopback')
    ap.add_argument('--mark', metavar='KEY',
                    help='cross a queue item off by key (or unique prefix) and exit')
    ap.add_argument('--mark-all', action='store_true', dest='mark_all',
                    help='cross off every run-queue item still open and exit')
    ap.add_argument('--queue', action='store_true', help='print the run queue and exit')
    ap.add_argument('--daemon', action='store_true',
                    help='stay up when the last tab closes (for systemd)')
    a = ap.parse_args()
    if a.mark or a.queue or a.mark_all:
        feed_load()
        if a.queue:
            for r in feed_rows():
                print('%s %s %s' % (r['key'], '[x]' if r['done'] else '[ ]', r['text']))
            return 0
        if a.mark_all:
            n = feed_mark_all()['marked']
            print('crossed off  %d item(s)' % n if n else 'nothing open')
            return 0
        res = feed_mark(a.mark)
        print(res.get('error') or ('crossed off  %s' % res['text'] if res['done']
                                   else 'restored     %s' % res['text']))
        return 0 if res['ok'] else 1
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    from .. import scoops
    SRV['dashboard'] = scoops.is_enabled('dashboard')
    TTYD['enabled'] = not a.no_terminal and SRV['dashboard']
    TTYD['host'] = a.term_host
    TTYD['cred'] = a.term_cred
    SRV['server'] = srv
    SRV['daemon'] = a.daemon
    feed_load()
    threading.Thread(target=feed_watch, daemon=True).start()
    threading.Thread(target=conversation_reaper, daemon=True).start()
    if SRV['dashboard']:
        box.start_sampler()
        threading.Thread(target=notes_watch, daemon=True).start()
    url = 'http://%s:%d/' % (a.host, a.port)
    print('zipper %s on %s%s' % ('dashboard' if SRV['dashboard'] else 'relay (dashboard off)',
                                 url, '  (daemon)' if a.daemon else ''))
    if a.daemon:
        print('inbound: POST %sdiscord   {"content": "..."}' % url)
    # No fetch at launch. Inputs are pulled on the hour by zipper-fetch.timer
    # and at the start of every bookkeeping pass -- the two moments that mean
    # something. Fetching here tied freshness to when a browser happened to
    # open, which made the morning page current and a tab left open all day
    # silently stale. The `refresh` button still forces one on demand.
    if a.open:
        import webbrowser
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    print('stopped')
    return 0


if __name__ == '__main__':
    sys.exit(main() or 0)
