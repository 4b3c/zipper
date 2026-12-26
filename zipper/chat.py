"""zipper.chat

Talking to the always-on Discord bot over its HTTP API.
"""
import os, json, shutil, time, uuid
import urllib.error, urllib.request

from .core import *          # noqa: F401,F403 -- the shared vocabulary
from . import core


#
# The bot is a separate always-on process holding the Discord gateway
# connection. This is the only way anything else talks to it: a few HTTP calls
# to BOT_URL, so an agent session can reach Discord by running a command rather
# than holding a gateway connection.

BOT_URL = os.environ.get('BOT_URL', 'http://127.0.0.1:4200')

def _bot(path, payload, timeout=30):
    req = urllib.request.Request(
        BOT_URL.rstrip('/') + path,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8') or '{}')

def _bot_multipart(path, message, file_path, thread_id=None, timeout=120, silent=False):
    """One small multipart encoder, so sending a file needs no requests library."""
    boundary = '----zipper%s' % uuid.uuid4().hex
    name = os.path.basename(file_path)
    with open(file_path, 'rb') as fh:
        blob = fh.read()
    parts = []
    def field(k, v):
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                      % (boundary, k, v)).encode('utf-8'))
    if message:
        field('message', message)
    if thread_id:
        field('thread_id', str(thread_id))
    if silent:
        field('silent', '1')
    parts.append(('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
                  'Content-Type: application/octet-stream\r\n\r\n' % (boundary, name)).encode('utf-8'))
    parts.append(blob)
    parts.append(('\r\n--%s--\r\n' % boundary).encode('utf-8'))
    body = b''.join(parts)
    req = urllib.request.Request(
        BOT_URL.rstrip('/') + path, data=body,
        headers={'Content-Type': 'multipart/form-data; boundary=' + boundary})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8') or '{}')

def default_thread():
    """**Where a Discord message from this process goes.** A thread, or nothing.

    Set by `convhead` for a headless turn answering a Discord thread, so
    `discord send` reaches the thread it was spoken to in without the session
    having to know its own id.

    **Unset in every tmux pane** as of 2026-09-17, so an out-of-band send from
    the dashboard's terminal goes to the main channel. A pane is not a thread;
    it used to be handed one, and the Stop hook then forwarded whatever was
    typed at the keyboard into Discord.
    """
    return os.environ.get('ZIPPER_DISCORD_THREAD') or None


def notify_channel():
    """**Where an unasked-for message goes.** A channel id, or nothing.

    Distinct from `default_thread`, and the split is the point: that one answers
    "where does a reply go", this one answers "where does something nobody asked
    for go". The digest arrives on a timer, and in the
    main channel they bury the messages they actually wrote.

    A message here starts nothing -- the bot opens conversations only for the
    main channel and for threads it already knows -- so it is a one-way board by
    construction. Unset falls back to the main channel, which is the old
    behaviour and still correct for a box that has no such channel.
    """
    return core.cfg('ZIPPER_NOTIFY_CHANNEL') or None


def current_conversation():
    """**Which conversation this process is.** An id, thread-shaped or `local-`.

    Deliberately not `default_thread`, and the split is the whole point: that
    one answers "where does a reply go", this one answers "who am I". A pane has
    an identity but no thread, so `zipper commit` can still leave itself out of
    the live-conversation check while a send from it correctly falls back to the
    main channel. Reading one variable for both questions is what made a
    keyboard reply land in a Discord thread.
    """
    return (os.environ.get('ZIPPER_DISCORD_THREAD')
            or os.environ.get('ZIPPER_CONVERSATION') or None)


def discord_typing(active, thread_id=None):
    """Show or clear Discord's typing indicator for a thread."""
    thread_id = thread_id or default_thread()
    if not thread_id:
        return {'ok': False, 'error': 'no thread'}
    try:
        return _bot('/typing', {'thread_id': thread_id, 'active': bool(active)}, timeout=10)
    except Exception as e:
        return {'ok': False, 'error': str(e)}


def discord_status(active, thread_id=None, slot='turn', label='', silent=False):
    """Show or clear a thread's status message -- see `bot/status.py`.

    `turn` is cleared by the reply (the Stop hook) and nothing else: an
    out-of-band `discord send` mid-turn is not the answer, so unlike the typing
    indicator it does not end the status. Never raises; a status is a courtesy
    and must not cost a delivery.
    """
    thread_id = str(thread_id or default_thread() or '')
    if not thread_id or thread_id.startswith('local-') or not discord_on():
        return {'ok': False, 'error': 'no thread'}
    try:
        return _bot('/status', {'thread_id': thread_id, 'active': bool(active),
                                'slot': slot, 'label': label, 'silent': bool(silent)},
                    timeout=30)
    except Exception as e:
        return {'ok': False, 'error': str(e)}


def discord_on():
    from . import scoops
    return scoops.is_enabled('discord')


OFF = {'ok': False, 'error': 'the discord scoop is off -- nothing was sent'}


def discord_send(message, file_path=None, thread_id=None, silent=False, ping=False):
    """Post to Discord. With the scoop off, sends nothing and says so; everything
    that posts (the digest, pass alerts, peers, `discord send`) comes through here.

    `silent` posts without a notification (Discord's @silent); `ping` mentions
    the server's owner so it notifies even in a thread he is not a member of.
    Both exist for desk conversations -- see `zipper/web/desk.py`."""
    if not discord_on():
        return dict(OFF)
    thread_id = thread_id or default_thread()
    try:
        if file_path:
            r = _bot_multipart('/send', message, os.path.expanduser(file_path), thread_id,
                               silent=silent)
        else:
            r = _bot('/send', {'message': message, 'thread_id': thread_id,
                               'silent': bool(silent), 'ping': bool(ping)})
    finally:
        # **In a `finally`, and that is the whole point.** This used to sit after
        # the send, with a comment claiming no code path could reply and leave
        # Discord showing Zipper still typing. It was false in the one case that
        # matters: when the send *raises*, nothing was cleared, so the thread
        # span forever on an answer that was never coming. On 2026-09-08 they
        # waited in Discord watching the indicator while the reply sat in a
        # terminal they weren't reading.
        #
        # The indicator is a claim about *thinking*, not about delivery. The turn
        # is over either way, so it stops either way; whether the message
        # actually arrived is the caller's business, and the caller finds out
        # from the exception coming out of here.
        if thread_id:
            try:
                discord_typing(False, thread_id)
            except Exception:
                pass
    return r

def discord_append(message, thread_id):
    """Add to the thread's last message instead of posting a new one.

    Discord notifies on a new message and never on an edit, so this is how the
    machinery says something in a thread without buzzing a phone about it -- the
    idle warning used to arrive an hour after every conversation, as a
    notification for a chat they had already walked away from. Only Zipper's own
    message is edited; if they spoke last or the thread is empty, it is sent.
    A reply too long to take the addition loses its tail, marked with an
    ellipsis -- the operator's call: a buzz costs more than the reply's last line.
    """
    if not discord_on():
        return dict(OFF)
    last = (discord_history(limit=1, thread_id=thread_id) or [None])[0]
    if last and last.get('mine') and last.get('content'):
        tail = '\n\n' + message
        body = last['content'].rstrip()
        if len(body) + len(tail) > 2000:
            body = body[:2000 - len(tail) - 1].rstrip() + '…'
        return _bot('/edit', {'message_id': last['id'], 'thread_id': thread_id,
                              'content': body + tail})
    return discord_send(message, thread_id=thread_id)

def discord_archive(thread_id):
    """Archive a thread once its conversation closes. No notification; a new
    message in it unarchives it, and the conversation resumes as before."""
    if not discord_on() or str(thread_id).startswith('local-'):
        return dict(OFF)
    return _bot('/threadarchive', {'thread_id': thread_id})

def discord_history(limit=5, thread_id=None):
    if not discord_on():
        return []
    thread_id = thread_id or default_thread()
    return _bot('/history', {'limit': limit, 'thread_id': thread_id}).get('messages', [])

DESK_MARK = 'desk: showing '


def desk_copy(path):
    """Where the desk can draw a file being sent, as an absolute path; '' if nowhere.

    The desk reads the conversation's transcript, not Discord, so a file sent with
    `discord send --file` is invisible there unless the command's own output names
    it (`DESK_MARK`, read by `zipper/web/desk.py`). The path has to be one Files
    will serve: a file already in the vault or the code is named where it lives,
    and anything else (a build in /tmp) is copied into the attachments folder,
    because the original is usually gone by the time he scrolls back. The copy gets
    a fresh mtime, so the week-long attachment prune counts from the send.
    """
    from .web import files
    src = os.path.realpath(os.path.expanduser(path))
    if not os.path.isfile(src):
        return ''
    if files.where(src):
        return src
    d = os.path.join(files.ATTACH_DIR, 'sent-%d-%s' % (int(time.time()), uuid.uuid4().hex[:6]))
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, os.path.basename(src))
    tmp = dst + '.part'
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)        # a killed copy leaves a .part, never a half file under its name
    return dst


def cmd_discord(a):
    """Everything an agent session needs: say something, read what was said,
    hand over a file. Deliberately four verbs and no state. `connect` is the odd one
    out: it runs on the machine, not in a zipper (zipper/discordsetup.py)."""
    if a.action == 'connect':
        from . import discordsetup
        return discordsetup.cmd_connect(a)
    try:
        if a.action == 'send':
            if not a.text and not a.file:
                print('discord: nothing to send'); return 1
            if a.file:
                # Before the send, so a file Discord refuses (too big) still reaches the desk.
                try:
                    shown = desk_copy(a.file)
                except OSError:
                    shown = ''
                if shown:
                    print(DESK_MARK + shown)
            r = discord_send(a.text or '', a.file, a.thread)
            if r.get('error'):
                print('discord: %s' % r['error']); return 1
            print('discord: sent%s (id %s)' % (' with ' + os.path.basename(a.file) if a.file else '',
                                               r.get('message_id', '?')))
        elif a.action == 'read':
            msgs = discord_history(a.limit, a.thread)
            if not msgs:
                print('discord: nothing to read'); return 0
            for m in reversed(msgs):          # oldest first reads like a conversation
                # Discord stamps UTC. Slicing the raw string shows the wrong
                # hour by the offset -- the same trap that once put a UTC-7
                # evening push on the next day's date.
                when = core._utc_local(m['timestamp'])[11:16] or m['timestamp'][11:16]
                print('  %s  %-16s %s' % (when, m['author'][:16],
                                          (m['content'] or '').replace('\n', ' ')[:110]))
        elif a.action == 'status':
            try:
                discord_history(1)
                print('discord: bot reachable at %s' % BOT_URL)
            except Exception as e:
                print('discord: bot NOT reachable at %s -- %s' % (BOT_URL, e)); return 1
    except urllib.error.HTTPError as e:
        # The bot answered, so it is running; say what it refused instead.
        try:
            why = json.loads(e.read().decode('utf-8') or '{}').get('error') or e.reason
        except ValueError:
            why = e.reason
        print('discord: the bot refused it (HTTP %s) -- %s' % (e.code, why))
        return 1
    except urllib.error.URLError as e:
        print('discord: cannot reach the bot at %s -- %s' % (BOT_URL, e))
        print('  is the discord service running?')
        return 1
    return 0
