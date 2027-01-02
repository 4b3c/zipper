"""The desk: a chat view of every conversation, mirrored into Discord as it goes.

**One kind of conversation, two windows onto it.** A desk conversation is an
ordinary Discord-thread conversation -- headless, `claude -p` per turn through
`convhead`, keyed on its thread id -- that happens to have been typed into from
this page. Nothing here starts a tmux pane, so the coupling HISTORY.md removed on
2026-09-17 (a pane and a thread sharing one session, two processes answering it)
cannot come back: there is still exactly one process per turn, and the turn lock
serialises the desk and the phone the same way it serialises two phone messages.

What the page adds over Discord:

- It reads the transcript itself, so tool calls and their results are visible,
  not just the final reply.
- A message typed here is mirrored into the thread first (silent, marked with a
  desk glyph), so picking the conversation up on the phone shows both sides.
- A new conversation opens its thread silently, so the phone has it from the
  first message without having buzzed for it.
- Replies are forwarded by the same Stop hook as always, silently while the page
  says he is here (`zipper/deskstate.py`), with a ping if he has left.

Any Discord thread can be opened here too, which is how a phone conversation
comes to the desk: it is the same conversation, so there is nothing to carry.
"""
import os, re, json, shutil, time, threading

from .base import *
from .base import chat, conversations
from .feed import publish
from .. import convcore, convhead, deskmarks, deskstate, settings, stopturn
from . import files, graph, desk_agents, desk_origin, desk_info, desk_secret

GLYPH = '\U0001F5A5️'      # what marks a desk message in the thread
TAIL_BYTES = 2_000_000           # first load reads this much of a transcript
CLIP = 4000                      # tool inputs and results shown, per call


# ---------------------------------------------------------------- listing

def rows(active=None, settled=None, current=''):
    """The sidebar's shelves (`desk_list.py`)."""
    from . import desk_list
    return desk_list.rows(desk_list.ACTIVE_PAGE if active is None else active,
                          desk_list.SETTLED_PAGE if settled is None else settled, current)


# ---------------------------------------------------------------- transcript

def _path(tid):
    row = conversations.load().get(str(tid)) or {}
    return convhead.transcript(row.get('session_id') or convcore.session_id(tid))


def _clip(s):
    s = s if isinstance(s, str) else json.dumps(s, indent=1, ensure_ascii=False)
    return s if len(s) <= CLIP else s[:CLIP] + '\n... (%d more characters)' % (len(s) - CLIP)


def _summary(name, inp):
    """One line saying what a tool call did, the way the terminal prints it."""
    inp = inp if isinstance(inp, dict) else {}
    for k in ('description', 'command', 'file_path', 'pattern', 'url', 'prompt', 'query'):
        v = inp.get(k)
        if isinstance(v, str) and v.strip():
            return ' '.join(v.split())[:160]
    return ''


def _result_text(block):
    c = block.get('content')
    if isinstance(c, list):
        c = '\n'.join(b.get('text') or ('[image]' if b.get('type') == 'image' else '')
                      for b in c if isinstance(b, dict))
    return _clip(c or '')


REPORT_CLIP = 40000
HANDBACK_RE = re.compile(r'^<agent-message from="([^"]+)">\n(.*?)\n?</agent-message>\s*$', re.S)
NOTE_TAGS = ('task-id', 'tool-use-id', 'status', 'summary')


def _user(it):
    """A user prompt, marked with who wrote it when that was zipper, not him."""
    o = desk_origin.origin(it['text'])
    if o:
        it.update(o)
    return it


def _harness(text):
    """A subagent's hand-back or a background task's notification, as an item; else None.

    Both reach the parent as queued prompts. On the desk they belong to the agent
    block they are about (tabs/chats_stream.py), not in the chat as his messages.
    """
    s = text.lstrip()
    m = HANDBACK_RE.match(s)
    if m and '[Subagent hand-back]' in m.group(2):
        body = m.group(2).split('The report follows:\n', 1)[-1]
        # The harness indents every line of the report by two spaces.
        body = '\n'.join(ln[2:] if ln.startswith('  ') else ln for ln in body.split('\n'))
        return {'kind': 'handback', 'agent': m.group(1), 'text': body.strip()[:REPORT_CLIP]}
    if s.startswith('<task-notification>'):
        it = {'kind': 'notify', 'text': text}
        for tag in NOTE_TAGS:
            m = re.search(r'<%s>(.*?)</%s>' % (tag, tag), s, re.S)
            it[tag.replace('-', '_')] = m.group(1).strip() if m else ''
        return it
    return None


def _agent_result(row, b):
    """What the parent's `Agent` result says: the agent's id, whether it went to the background, its report."""
    tur = row.get('toolUseResult') if isinstance(row.get('toolUseResult'), dict) else {}
    text = _result_text(b)
    m = re.search(r'\bagentId: ([A-Za-z0-9_-]+)', text)
    out = {'agent': tur.get('agentId') or (m.group(1) if m else '')}
    if tur.get('status') == 'async_launched' or text.startswith('Async agent launched'):
        out['async'] = True
    rep = tur.get('handbackReport')
    if isinstance(rep, dict) and isinstance(rep.get('text'), str):
        out['report'] = rep['text'][:REPORT_CLIP]
    return out


SENT_RE = re.compile(r'^' + re.escape(chat.DESK_MARK) + r'(/.+)$', re.M)


def _sent_files(block):
    """A file `discord send --file` posted, as an item each, from the line it prints.

    Only paths Files will serve are drawn; anything else would be a broken image.
    """
    c = block.get('content')
    if isinstance(c, list):
        c = '\n'.join(b.get('text') or '' for b in c if isinstance(b, dict))
    if not isinstance(c, str) or chat.DESK_MARK not in c:
        return []
    return [{'kind': 'file', 'path': p.strip()} for p in SENT_RE.findall(c)
            if files.where(p.strip())]


def _items(row):
    """What one transcript row puts on screen. Shapes: user, assistant, tool, result,
    and for subagents: handback (its report) and notify (a background task ended)."""
    t = row.get('type')
    if t == 'queue-operation' and row.get('operation') == 'enqueue':
        body = (row.get('content') or '').strip()
        if body and _harness(body):
            return [_harness(body)]
        return [_user({'kind': 'user', 'text': body, 'queued': True})] if body else []
    if t not in ('user', 'assistant'):
        return []
    content = (row.get('message') or {}).get('content')
    if isinstance(content, str):
        content = [{'type': 'text', 'text': content}]
    if not isinstance(content, list):
        return []
    out = []
    if t == 'user':
        # The harness talking to itself (skill bodies, hook context) carries one
        # of these markers; see hooks/forward_reply.py:read_turn.
        meta = row.get('isMeta') or row.get('turnCompanion') or row.get('sourceToolUseID')
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'tool_result':
                it = {'kind': 'result', 'id': b.get('tool_use_id'),
                      'text': _result_text(b), 'error': bool(b.get('is_error'))}
                tur = row.get('toolUseResult')
                if 'agentId: ' in it['text'] or (isinstance(tur, dict) and tur.get('agentId')):
                    it.update(_agent_result(row, b))
                out.append(it)
                out.extend(_sent_files(b))
            elif b.get('type') == 'text' and b.get('text', '').strip() and not meta and _harness(b['text']):
                out.append(_harness(b['text']))
            elif b.get('type') == 'text' and b.get('text', '').strip() and not meta:
                out.append(_user({'kind': 'user', 'text': b['text'],
                                  'wake': b['text'].lstrip().startswith('<task-notification>')}))
            elif b.get('type') == 'image' and not meta:
                out.append({'kind': 'user', 'text': '[image]'})
        return out
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get('type') == 'text' and b.get('text', '').strip():
            out.append({'kind': 'assistant', 'text': b['text']})
        elif b.get('type') == 'tool_use':
            inp = b.get('input') if isinstance(b.get('input'), dict) else {}
            it = {'kind': 'tool', 'id': b.get('id'), 'name': b.get('name') or 'tool',
                  'summary': _summary(b.get('name'), inp),
                  # The command itself, so the page can tell a test run or a
                  # code review from any other command (tabs/chats_stream.py).
                  'cmd': (inp.get('command') or '')[:2000] if isinstance(inp.get('command'), str) else '',
                  'input': _clip(b.get('input') or {})}
            if it['name'] in ('Agent', 'Task'):
                # Enough for the agent block to name itself and find its transcript.
                it['agent'] = {'description': str(inp.get('description') or '')[:200],
                               'type': str(inp.get('subagent_type') or 'general-purpose')[:80],
                               'background': bool(inp.get('run_in_background')),
                               'phash': desk_agents.phash(inp.get('prompt') if isinstance(inp.get('prompt'), str) else '')}
            elif it['name'] == 'SubagentHandback' and isinstance(inp.get('message'), str):
                it['report'] = inp['message'][:REPORT_CLIP]
            out.append(it)
    return out


def log(tid, after=-1, before=None):
    """Transcript items for the page.

    `after` (byte offset) is the poll: what was appended since. -1 is the first
    load, the recent tail. `before` is scrolling up: the chunk that ends where
    the page's earliest item starts. Every answer says where its first whole
    line starts (`start`), which is the next `before`; 0 means the top.

    Read by byte offset, and only whole lines, because Claude Code is appending
    to this file while the page polls it: a half-written line is left for the
    next poll rather than parsed and lost.
    """
    p = _path(tid)
    res = {'items': [], 'offset': 0, 'start': 0, 'running': convhead.turn_running(str(tid)),
           # Agent blocks ask for their transcripts by this (`/api/desk/agent`).
           'session': os.path.basename(p)[:-len('.jsonl')] if p else '',
           'error': (conversations.load().get(str(tid)) or {}).get('desk_error') or ''}
    if p:
        res.update(_earlier(p, before) if before is not None else _read(p, after))
    res['background'] = _background(str(tid), p)
    return res


def _background(tid, path):
    """What is still running for this thread after its turn, as the sidebar
    says it (`desk_list`): a code review in flight, or a subagent writing."""
    from . import desk_list
    now = time.time()
    try:
        under = desk_list.reviews(now).get(tid)
    except Exception:
        under = ''
    try:
        agent = bool(path) and desk_list.agent_running(path, now)
    except Exception:
        agent = False
    return under or ('agent running' if agent else '')


def _parse(lines):
    out = []
    for ln in lines:
        try:
            out.extend(_items(json.loads(ln.decode('utf-8', 'replace'))))
        except ValueError:
            continue
    return out


def _read(p, after):
    res = {'items': [], 'offset': 0, 'start': 0}
    size = os.path.getsize(p)
    start = after if 0 <= after <= size else max(0, size - TAIL_BYTES)
    with open(p, 'rb') as fh:
        fh.seek(start)
        raw = fh.read(size - start)
    first = 0
    if after < 0 and start > 0:
        first = raw.find(b'\n') + 1        # the seek landed mid-line
    end = raw.rfind(b'\n')
    res['start'] = start + first
    if end < first:
        res['offset'] = start + first if after < 0 else start
        return res
    res['items'] = _parse(raw[first:end + 1].split(b'\n'))
    res['offset'] = start + end + 1
    return res


def _earlier(p, before):
    """The chunk of whole lines that ends at `before`, which is a line start.

    Always moves back. Normally the chunk is up to `TAIL_BYTES` of whole lines;
    but one line can be longer than that (a big tool result reaches 3 MB), and
    then the window holds no line start at all. In that case the chunk is that
    one line, found by searching back for the newline before it, however far.
    """
    before = max(0, min(int(before), os.path.getsize(p)))
    if before == 0:
        return {'items': [], 'start': 0}
    start = max(0, before - TAIL_BYTES)
    with open(p, 'rb') as fh:
        fh.seek(start)
        raw = fh.read(before - start)
        # The window's last byte ends the line before `before`; a line start
        # inside the window is a newline anywhere earlier than that.
        nl = raw.find(b'\n', 0, len(raw) - 1) if start > 0 else -1
        if start == 0 or nl >= 0:
            first = 0 if start == 0 else nl + 1
            return {'items': _parse(raw[first:].split(b'\n')), 'start': start + first}
        line_start = _line_start(fh, start)
        fh.seek(line_start)
        line = fh.read(before - line_start)
    return {'items': _parse([line]), 'start': line_start}


def _line_start(fh, pos, step=1 << 16):
    """Where the line holding byte `pos` begins: just after the newline before it."""
    while pos > 0:
        lo = max(0, pos - step)
        fh.seek(lo)
        i = fh.read(pos - lo).rfind(b'\n')
        if i >= 0:
            return lo + i + 1
        pos = lo
    return 0


def review(slug, rnd='', after=-1):
    """A code review as the desk's review block shows it: the job, and the tester working.

    The tester is its own `claude -p`, so its transcript is a file like any
    conversation's; `review.tester` names the session up front and saves the id
    on the job, which is what makes it findable here while it runs.
    """
    from .. import review as rv
    slug = os.path.basename(slug or '')
    try:
        with open(rv._job_path(slug), encoding='utf-8') as fh:
            job = json.load(fh)
    except (OSError, ValueError):
        return {'ok': False, 'error': 'no such review'}
    rnd = str(rnd or job.get('round') or 1)
    out = {'ok': True, 'slug': slug, 'title': job.get('title'), 'url': job.get('url'),
           'round': rnd, 'current': str(job.get('round')) == rnd,
           'state': job.get('state'), 'stage': job.get('stage'),
           'detail': (job.get('detail') or '')[-3000:], 'items': [], 'offset': 0}
    if not out['current']:
        out['state'] = 'superseded'
    sid = (job.get('testers') or {}).get(rnd)
    p = convhead.transcript(sid) if sid else ''
    out['session'] = sid or ''
    if p:
        out.update(_read(p, after))
    return out


# ---------------------------------------------------------------- sending

def _fail(tid, err):
    conversations.touch(str(tid), desk_error=err)
    publish('status', 'desk        thread %s failed: %s' % (tid, err))


_HANDOFF = {}                 # thread -> lock: one desk handoff at a time per thread
_HANDOFF_LOCK = threading.Lock()


def _handoff(tid, text, body, mirror):
    """Everything after the request returns: the Discord mirror, its typing and
    status, then delivery. Off the request so the page hears back at once; the
    three Discord calls cost most of a second before the turn could even start.

    Per-thread lock, held to the echo: two messages sent quickly reach Discord
    and the conversation in the order he typed them, which the request thread
    used to guarantee by doing this inline.
    """
    with _HANDOFF_LOCK:
        lock = _HANDOFF.setdefault(tid, threading.Lock())
    with lock:
        if mirror:
            try:
                _mirror(tid, text)
            except Exception as e:
                # The mirror is for the phone; the desk still has the message, so a
                # Discord hiccup must not cost the turn. Said on the page instead.
                publish('status', 'desk        mirror to %s failed: %s' % (tid, e))
        chat.discord_typing(True, tid)
        chat.discord_status(True, tid, silent=True)
        _deliver(tid, body)


def _deliver(tid, text):
    """Hand a desk message to the conversation.

    `conversations.deliver` returns on the echo, but a turn already running makes
    it wait for the lock first, which can be many minutes. The page polls the
    transcript for the result instead of holding a request open that long.
    """
    try:
        res = conversations.deliver(str(tid), text, 'desk')
    except Exception as e:
        res = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
    if not res.get('ok'):
        if not convhead.turn_running(str(tid)):
            chat.discord_typing(False, tid)
            chat.discord_status(False, tid, label='undelivered')
        _fail(tid, res.get('error') or 'not delivered')
    else:
        publish('status', 'desk        -> thread %s (%s)' % (tid, res.get('state')))


UPLOAD_MAX = 20 * 1024 * 1024
ATTACH = 'attached file saved here: '


def upload(name, data):
    """Save a file pasted or dropped into the desk, where Discord's attachments go.

    Same folder, same line in the prompt (`attached file saved here: <path>`), so a
    pasted screenshot reaches the conversation exactly the way a phone photo does
    and every rule about attachments (copy what matters out of /tmp) still holds.
    """
    from .files import ATTACH_DIR
    if not data:
        raise ValueError('empty file')
    if len(data) > UPLOAD_MAX:
        raise ValueError('over the %dMB limit' % (UPLOAD_MAX // 1024 // 1024))
    safe = ''.join(c if c.isalnum() or c in '._-' else '_' for c in os.path.basename(name or ''))
    safe = safe.strip('._') or 'pasted.png'
    d = os.path.join(ATTACH_DIR, 'desk-%d-%s' % (int(time.time()), os.urandom(3).hex()))
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, safe[:80])
    with open(path, 'wb') as fh:
        fh.write(data)
    return path


# Attachments are temporary by rule -- anything that matters is copied into the
# vault -- but /tmp in the container only clears on a rebuild, so they are pruned.
# A week outlasts any turn that could still be reading one.
ATTACH_MAX_AGE = 7 * 86400
PRUNE_EVERY = 86400
_PRUNED = {'at': 0.0}


def _newest(top):
    """The newest mtime anywhere under `top`, links not followed. A file that
    vanishes mid-walk is skipped: something else is already removing it."""
    newest = os.lstat(top).st_mtime
    for d, dirs, files in os.walk(top, followlinks=False):
        for n in dirs + files:
            try:
                newest = max(newest, os.lstat(os.path.join(d, n)).st_mtime)
            except OSError:
                pass
    return newest


def prune_attachments(root=None, max_age=ATTACH_MAX_AGE, now=None):
    """Delete each folder directly under the attachments dir whose newest file is
    older than `max_age`. Returns the names removed.

    Only real directories that are direct children are touched: a symlink is
    skipped rather than followed, so nothing outside the dir can be reached, and
    the dir itself is never removed. Discord's folders and the desk's both live
    here, so this covers every writer, including the bot in its own process.
    """
    from .files import ATTACH_DIR
    root = os.path.realpath(root or ATTACH_DIR)
    cut = (time.time() if now is None else now) - max_age
    try:
        entries = list(os.scandir(root))
    except OSError:
        return []
    removed = []
    for e in entries:
        try:
            if e.is_symlink() or not e.is_dir(follow_symlinks=False):
                continue
            if os.path.dirname(os.path.realpath(e.path)) != root:
                continue
            if _newest(e.path) >= cut:
                continue
            shutil.rmtree(e.path)
            removed.append(e.name)
        except OSError:
            continue
    return removed


def prune_daily():
    """`prune_attachments` at most once a day; the reaper loop calls it."""
    if time.time() - _PRUNED['at'] < PRUNE_EVERY:
        return []
    _PRUNED['at'] = time.time()
    return prune_attachments()


def _split_attachments(text):
    """(what he typed, [attached paths]) -- the paths are only ones we saved."""
    from .files import ATTACH_DIR
    words, paths = [], []
    for line in text.split('\n'):
        p = line[len(ATTACH):].strip() if line.startswith(ATTACH) else ''
        if p and os.path.realpath(p).startswith(os.path.realpath(ATTACH_DIR) + os.sep):
            paths.append(p)
        else:
            words.append(line)
    return '\n'.join(words).strip(), paths


def _mirror(tid, text):
    """His message, into the thread: the words, then each attached file. All silent."""
    words, paths = _split_attachments(text)
    if words or not paths:
        chat.discord_send('%s %s' % (GLYPH, words), thread_id=tid, silent=True)
    for p in paths:
        if os.path.isfile(p):
            chat.discord_send(GLYPH if not words else '', file_path=p, thread_id=tid, silent=True)


def stop(tid):
    """`stop` typed at the desk: the same as in a thread, but every line silent."""
    tid = str(tid)
    if not convhead.turn_running(tid):
        return {'ok': True, 'stopped': [], 'note': 'nothing is running'}
    waiting = stopturn.waiting(tid)
    pids = stopturn.stop(tid)
    if not waiting:     # else the queued turn is starting and owns the indicator
        chat.discord_typing(False, tid)
        chat.discord_status(False, tid, label='stopped')
    chat.discord_send(stopturn.RUNNING if waiting else stopturn.ASK, thread_id=tid, silent=True)
    return {'ok': True, 'stopped': pids}


def topics():
    """The topics a new desk conversation can be opened in, by name.

    Empty when the topics scoop is off: the picker then has nothing to offer.
    """
    from .. import scoops
    if not scoops.is_enabled('topics'):
        return []
    return sorted((settings.get('scoops.topics.topics') or {}).keys())


_OPENING = {}                       # normalized text -> {'at', 'tid', 'done'}
_OPENING_LOCK = threading.Lock()
SAME_SEND = 120                      # seconds a repeated new-conversation text reuses its thread


def _opening_key(text, topic):
    return (topic or '') + '\0' + ' '.join(text.rstrip('\\').split()).lower()


def send(tid, text, topic=''):
    """A message typed at the desk. No `tid` opens a new conversation.

    `topic` (new conversations only) opens it as if typed in that topic's own
    Discord channel: the thread goes there, and the first prompt carries the
    topic's purpose and context, exactly as `/discord` does for that channel.

    Order matters: the mirror goes to Discord *before* delivery, so the thread
    reads in the order things were said even when the reply is fast. Both happen
    after this returns (`_handoff`); only opening a new thread waits, because the
    page needs its id.
    """
    text = (text or '').strip()
    if not text:
        return {'ok': False, 'error': 'empty message'}
    if not chat.discord_on():
        return {'ok': False, 'error': 'the discord scoop is off; the desk mirrors into Discord'}
    # A new thread's opening post is its mirror, so only an existing one mirrors.
    topic = (topic or '').strip() if not tid else ''
    if topic and topic not in topics():
        return {'ok': False, 'error': 'no topic %r' % topic}
    if not tid:
        # One message, one thread: a repeated Enter (or a retry after the page
        # gave up waiting on Discord) joins the thread the first one opened.
        key, now = _opening_key(text, topic), time.time()
        with _OPENING_LOCK:
            for k in [k for k, v in _OPENING.items() if now - v['at'] > SAME_SEND]:
                del _OPENING[k]
            mine = _OPENING.get(key)
            if mine is None:
                mine = _OPENING[key] = {'at': now, 'tid': None, 'done': threading.Event()}
                first = True
            else:
                first = False
        if not first:
            mine['done'].wait(35)
            if mine['tid']:
                return {'ok': True, 'thread_id': mine['tid'], 'dup': True}
            return {'ok': False, 'error': 'the first send of this message is still opening a thread'}
        try:
            return _open_new(text, topic, mine)
        finally:
            if not mine['tid']:
                with _OPENING_LOCK:
                    _OPENING.pop(key, None)
            mine['done'].set()
    return _accept(str(tid), text, topic, mirror=True)


def _open_new(text, topic, mine):
    """Open the Discord thread for a new conversation, then deliver into it."""
    words, paths = _split_attachments(text)
    title = ' '.join(words.split())[:60] or 'desk conversation'
    thread = {'message': '%s %s' % (GLYPH, words or 'image'), 'name': title, 'silent': True}
    channel = str((settings.get('scoops.topics.topics') or {}).get(topic, {}).get('channel') or '') if topic else ''
    if channel:
        thread['channel_id'] = channel
    try:
        r = chat._bot('/thread', thread, timeout=30)
    except Exception as e:
        return {'ok': False, 'error': 'could not open a thread: %s' % e}
    if not r.get('ok'):
        return {'ok': False, 'error': r.get('error') or 'could not open a thread'}
    tid = mine['tid'] = str(r['thread_id'])
    conversations.touch(tid, title=title, desk=True)
    if topic:
        # On the row, so a peer's message for this topic finds the
        # conversation while it is warm (topics: routed), as `/discord` does.
        conversations.touch(tid, topic=topic)
    for p in paths:
        try:
            chat.discord_send('', file_path=p, thread_id=tid, silent=True)
        except Exception as e:
            publish('status', 'desk        mirror to %s failed: %s' % (tid, e))
    return _accept(tid, text, topic, mirror=False)


def _accept(tid, text, topic, mirror):
    """Take a desk message: mark the thread, then hand it over off the request.

    Not named `_deliver`: that is the handover `_handoff` calls, and a second
    definition would shadow it so every desk message died in the thread.
    """
    if mirror:
        if not conversations.load().get(tid):
            return {'ok': False, 'error': 'no such conversation'}
        if stopturn.is_stop(text):
            return dict(stop(tid), thread_id=tid)
    conversations.touch(tid, desk_error='')
    # The sidebar moves now, not after the mirror and the handover: a settled or
    # snoozed thread he writes in comes back while the page is still listening.
    # `convcore.deliver` marks it again before the handover, which is harmless.
    convcore.mark_message(tid, 'desk')
    body = text
    if topic:
        from .. import scoops
        body = scoops.load('topics').conversation(topic, text)
    deskstate.mark(tid, True)       # he just typed: he is here
    threading.Thread(target=_handoff, args=(tid, text, body, mirror), daemon=True).start()
    return {'ok': True, 'thread_id': tid}


# ---------------------------------------------------------------- routes

def get(handler):
    """GET /api/desk/*. True if handled. The page itself is the app's Chats tab (shell.py)."""
    path, _, query = handler.path.partition('?')
    q = urllib.parse.parse_qs(query)
    if any(m.get(handler) for m in (files, graph, desk_info, desk_secret)):
        return True
    if path == '/api/desk/unseen':
        # The app's Chats badge (shell.py): replies not yet seen that came in
        # after `since`, when he last left the Chats tab.
        try:
            since = float((q.get('since') or ['0'])[0])
        except ValueError:
            since = 0.0
        d = rows()
        n = sum(1 for sh in d['shelves'] if sh['key'] != 'settled' for r in sh['rows']
                if r.get('unseen') and (r.get('at') or 0) > since)
        handler._send(200, json.dumps({'n': n}), 'application/json')
    elif path == '/api/desk/stats':
        from .desk_stats import html
        handler._send(200, json.dumps({'html': html()}), 'application/json')
    elif path == '/api/desk/topics':
        handler._send(200, json.dumps({'topics': topics()}), 'application/json')
    elif path == '/api/desk/list':
        def n(k):
            try:
                return max(0, int((q.get(k) or [''])[0]))
            except ValueError:
                return None
        handler._send(200, json.dumps(rows(n('active'), n('settled'), (q.get('t') or [''])[0])),
                      'application/json')
    elif path == '/api/desk/review':
        try:
            after = int((q.get('after') or ['-1'])[0])
        except ValueError:
            after = -1
        handler._send(200, json.dumps(review((q.get('slug') or [''])[0],
                                             (q.get('round') or [''])[0], after)),
                      'application/json')
    elif path == '/api/desk/agent':
        arg = lambda k: (q.get(k) or [''])[0]
        try:
            after = int(arg('after') or -1)
        except ValueError:
            after = -1
        handler._send(200, json.dumps(desk_agents.agent(arg('s'), arg('id'), after,
                                                        arg('agent'), arg('p'))),
                      'application/json')
    elif path == '/api/desk/log':
        tid = (q.get('t') or [''])[0]
        try:
            after = int((q.get('after') or ['-1'])[0])
        except ValueError:
            after = -1
        try:
            before = int(q['before'][0]) if q.get('before') else None
        except ValueError:
            before = None
        handler._send(200, json.dumps(log(tid, after, before) if tid else {'items': []}),
                      'application/json')
    else:
        return False
    return True


def post(handler):
    """POST /api/desk/*. True if handled."""
    path = handler.path.split('?')[0]
    if not path.startswith('/api/desk/'):
        return False
    if desk_secret.post(handler):
        return True
    n = int(handler.headers.get('Content-Length', 0) or 0)
    if path == '/api/desk/upload':
        if n > UPLOAD_MAX:
            handler._send(413, json.dumps({'ok': False, 'error': 'too large'}), 'application/json')
            return True
        try:
            p = upload(urllib.parse.unquote(handler.headers.get('X-Name') or ''),
                       handler.rfile.read(n) if n else b'')
            res = {'ok': True, 'path': p}
        except (ValueError, OSError) as e:
            res = {'ok': False, 'error': str(e)}
        handler._send(200 if res['ok'] else 400, json.dumps(res), 'application/json')
        return True
    try:
        body = json.loads(handler.rfile.read(n).decode('utf-8') or '{}') if n else {}
    except ValueError:
        body = {}
    if path == '/api/desk/send':
        res = send(body.get('thread_id') or '', body.get('text') or '', body.get('topic') or '')
    elif path == '/api/desk/presence':
        if body.get('thread_id'):
            deskstate.mark(body['thread_id'], bool(body.get('here')))
            if body.get('seen'):
                deskmarks.seen(body['thread_id'])
        res = {'ok': True}
    elif path == '/api/desk/mark':
        from . import desk_list
        res = desk_list.act(body.get('thread_id'), body.get('action') or '',
                            until=body.get('until'), state=body.get('state'))
    else:
        handler._send(404, json.dumps({'ok': False, 'error': 'no such route'}),
                      'application/json')
        return True
    handler._send(200 if res.get('ok') else 400, json.dumps(res), 'application/json')
    return True
