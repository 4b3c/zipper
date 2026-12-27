"""The desk's private form for `zipper secret NAME --discord "label"`.

One command asks for a secret, and he answers wherever he is. The bot posts its
button in the Discord thread (bot/secretask.py) and records the ask in
`Inbox/secret-asks.json`; the Chats tab draws a form under the same command
(tabs/chats_secret.py) and finds its ask here. What he types goes to the bot's
`/secretanswer`, which spends the ask the same way the Discord form does, so the
value is written once, by one process, and the conversation hears only
`[secret] ... was saved`.

The value is in a POST body, which the server's request log never prints, and it
goes no further than the bot on this machine. Nothing here reads or returns it.

Asks are read from the file rather than through `bot.secretask`, because importing
the bot package loads `.env` into this process's environment.
"""
import json, os, time, urllib.parse

from .. import core

PATH = os.path.join(core.INBOX, 'secret-asks.json')
TTL = 3600                      # bot/secretask.py:TTL


def asks(tid):
    """This thread's asks, oldest first: what the form needs to draw itself and
    say whether it is still open. Never the conversation's business, only the page's."""
    try:
        with open(PATH, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    now, out = time.time(), []
    for nonce, a in data.items():
        if not isinstance(a, dict) or str(a.get('thread')) != str(tid):
            continue
        state = 'replaced' if a.get('superseded') else 'saved' if a.get('used') else 'expired' if now - (a.get('at') or 0) > TTL else 'open'
        out.append({'nonce': nonce, 'name': a.get('name') or '', 'label': a.get('label') or '',
                    'kind': a.get('kind') or 'env', 'at': a.get('at') or 0, 'state': state})
    return sorted(out, key=lambda a: a['at'])


def answer(tid, nonce, value):
    """Hand a typed value to the bot. Returns {'ok': bool, 'error': str}."""
    from .. import chat
    if not (tid and nonce and isinstance(value, str) and value.strip()):
        return {'ok': False, 'error': 'Nothing to save.'}
    try:
        res = chat._bot('/secretanswer', {'thread_id': str(tid), 'nonce': nonce, 'value': value})
    except Exception as e:
        # Never the exception's text: an HTTP error can carry the request.
        return {'ok': False, 'error': 'The Discord bot did not answer (%s). Try again, or '
                                      'use the button in Discord.' % type(e).__name__}
    return {'ok': bool(res.get('ok')), 'error': '' if res.get('ok') else str(res.get('error') or 'Not saved.')}


def get(handler):
    """GET /api/desk/secrets?t=<thread>. True if handled."""
    path, _, query = handler.path.partition('?')
    if path != '/api/desk/secrets':
        return False
    tid = (urllib.parse.parse_qs(query).get('t') or [''])[0]
    handler._send(200, json.dumps({'asks': asks(tid) if tid else []}), 'application/json')
    return True


def post(handler):
    """POST /api/desk/secret {thread_id, nonce, value}. True if handled."""
    if handler.path.split('?')[0] != '/api/desk/secret':
        return False
    n = int(handler.headers.get('Content-Length', 0) or 0)
    try:
        body = json.loads(handler.rfile.read(n).decode('utf-8') or '{}') if 0 < n < 20000 else {}
    except ValueError:
        body = {}
    res = answer(body.get('thread_id'), body.get('nonce') or '', body.get('value'))
    handler._send(200 if res['ok'] else 400, json.dumps(res), 'application/json')
    return True
