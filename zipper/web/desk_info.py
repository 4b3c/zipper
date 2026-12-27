"""The desk's info pane: what is true about one conversation, for the column on the right.

    GET /api/desk/info?t=<thread>

Everything is read from where it already lives, never kept here:

- **Model and context** from the transcript: the last main-thread assistant row's
  `model` and `usage` (the same sum as `convstate.context_tokens`), against the window
  Claude Code's own settings name (`[1m]` on the model means a million tokens).
- **Activity** from the transcript: his messages, zipper's tool calls, agents, and how
  many times the context was compacted. Cached on (mtime, size), since the pane polls.
- **Work** from the files that own it: code reviews this thread submitted
  (`zipper/review.py`'s job files), vault files it holds (`zipper/locks.py`), its next
  `zipper later` wakeup.
- **Plan usage** from `zipper/usage.py`, which is account-wide, but is what decides
  whether this conversation can keep going.

The cache countdown and the sidebar's state come from the list row the page already
has (`desk_list.py`), so this does not compute them twice.
"""
import json, os, time, urllib.parse

from .. import convcore, conversations, core

WINDOWS = {'1m': 1_000_000}
DEFAULT_WINDOW = 200_000
_STATS = {}             # thread -> ((mtime, size), stats)


def _settings_model():
    try:
        with open(os.path.join(os.path.expanduser('~'), '.claude', 'settings.json'),
                  encoding='utf-8') as fh:
            return str(json.load(fh).get('model') or '')
    except (OSError, ValueError, AttributeError):
        return ''


def window(model_setting):
    """The context window Claude Code runs with: `claude-opus-5-5[1m]` is a million."""
    tag = model_setting.rpartition('[')[2].rstrip(']').lower() if '[' in model_setting else ''
    return WINDOWS.get(tag, DEFAULT_WINDOW)


def _scan(path):
    """One pass over a transcript. Main-thread rows only: a subagent's turns are its own."""
    out = {'model': '', 'context': 0, 'output': 0, 'messages': 0, 'tools': 0, 'agents': 0,
           'compactions': 0, 'started': '', 'last': ''}
    written = {}        # message id -> output tokens: one reply spans several rows, each with its usage
    with open(path, 'rb') as fh:
        for raw in fh:
            try:
                d = json.loads(raw.decode('utf-8', 'replace'))
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get('isSidechain'):
                continue
            ts = d.get('timestamp') or ''
            if ts:
                out['started'] = out['started'] or ts
                out['last'] = ts
            t = d.get('type')
            if t == 'system' and d.get('subtype') == 'compact_boundary':
                out['compactions'] += 1
                continue
            msg = d.get('message') if isinstance(d.get('message'), dict) else {}
            content = msg.get('content')
            if t == 'assistant':
                u = msg.get('usage') or {}
                tot = sum(u.get(k) or 0 for k in ('input_tokens', 'cache_creation_input_tokens',
                                                  'cache_read_input_tokens'))
                if tot:
                    out['context'] = tot
                written[msg.get('id') or id(d)] = u.get('output_tokens') or 0
                if msg.get('model') and not str(msg['model']).startswith('<'):
                    out['model'] = msg['model']
                for b in content if isinstance(content, list) else []:
                    if isinstance(b, dict) and b.get('type') == 'tool_use':
                        out['tools'] += 1
                        if b.get('name') in ('Agent', 'Task'):
                            out['agents'] += 1
            elif t == 'user' and not (d.get('isMeta') or d.get('sourceToolUseID')
                                      or d.get('isCompactSummary')):
                if isinstance(content, str) and content.strip():
                    out['messages'] += 1
                elif isinstance(content, list) and any(
                        isinstance(b, dict) and b.get('type') == 'text' for b in content) \
                        and not any(isinstance(b, dict) and b.get('type') == 'tool_result'
                                    for b in content):
                    out['messages'] += 1
    out['output'] = sum(written.values())
    return out


def stats(tid):
    p = convcore.transcript(tid)
    try:
        st = os.stat(p)
    except (OSError, TypeError):
        return None
    key = (st.st_mtime, st.st_size)
    hit = _STATS.get(tid)
    if hit and hit[0] == key:
        return hit[1]
    try:
        got = dict(_scan(p), bytes=st.st_size, session=os.path.basename(p)[:-len('.jsonl')])
    except OSError:
        return None
    _STATS[tid] = (key, got)
    return got


def reviews(tid):
    """Code reviews this thread submitted, newest first: PR, title, where it stands."""
    from .. import review
    out = []
    try:
        names = os.listdir(review.DIR)
    except OSError:
        return out
    for f in names:
        if not f.endswith('.json'):
            continue
        try:
            with open(os.path.join(review.DIR, f), encoding='utf-8') as fh:
                j = json.load(fh)
        except (OSError, ValueError):
            continue
        if str(j.get('thread') or '') != tid:
            continue
        out.append({'pr': j.get('pr'), 'url': j.get('url') or '', 'title': j.get('title') or j.get('slug') or '',
                    'state': j.get('state') or '', 'stage': j.get('stage') or '',
                    'round': j.get('round') or 1, 'at': j.get('finished') or j.get('submitted') or 0})
    return sorted(out, key=lambda r: r['at'], reverse=True)[:8]


def held(tid):
    from .. import locks
    try:
        return sorted(locks.owned(tid))
    except Exception:
        return []


def plan():
    from .. import usage
    try:
        got = usage.read() or {}
    except Exception:
        return []
    return [{'name': m.get('name') or m.get('label') or '', 'pct': m.get('pct'),
             'resets': m.get('resets') or ''} for m in got.get('meters') or []][:3]


def info(tid):
    tid = str(tid or '')
    row = conversations.load().get(tid) or {}
    if not row:
        return {'ok': False, 'error': 'no such conversation'}
    setting = _settings_model()
    s = stats(tid) or {}
    return {'ok': True, 'thread_id': tid,
            'title': row.get('title') or row.get('discord_name') or 'conversation',
            'topic': row.get('topic') or '', 'from': 'desk' if row.get('desk') else 'discord',
            'started': row.get('started') or '',
            'model': s.get('model') or setting.partition('[')[0], 'model_setting': setting,
            'window': window(setting), 'context': s.get('context') or 0,
            'output': s.get('output') or 0, 'messages': s.get('messages') or 0,
            'tools': s.get('tools') or 0, 'agents': s.get('agents') or 0,
            'compactions': s.get('compactions') or 0, 'bytes': s.get('bytes') or 0,
            'session': s.get('session') or row.get('session_id') or '',
            'cache_life': convcore.IDLE_EXPIRY,
            'reviews': reviews(tid), 'held': held(tid), 'plan': plan(), 'now': time.time()}


def get(handler):
    """GET /api/desk/info?t=<thread>. True if handled."""
    path, _, query = handler.path.partition('?')
    if path != '/api/desk/info':
        return False
    tid = (urllib.parse.parse_qs(query).get('t') or [''])[0]
    handler._send(200, json.dumps(info(tid)), 'application/json')
    return True
