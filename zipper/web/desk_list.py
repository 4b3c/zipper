"""The Chats sidebar: every thread conversation, on one of seven shelves.

    pinned    his pins, in the order he pinned them
    working   a turn is running; newest message first
    unread    its prompt cache is still warm and there is a reply he has not
              opened (or he marked it unread); newest first
    read      its cache is still warm and he has seen everything in it
    active    its cache has expired, read or not, by when it last came back: his
              last message (either door), the last turn's end, or the titler
              marking it needs-you, whichever is latest
    snoozed   a manual snooze, or a pending timed `zipper later` wakeup; by wake time
    settled   his mark-done, a quiet scheduled turn (`zipper/titler.py`), or a day
              with nothing new (QUIET); newest first

**Warm** means the conversation's prompt cache is still alive: less than
`convcore.IDLE_EXPIRY` (an hour) since its last turn. That is the window where a
reply is cheap, so the two shelves inside it say whether he still owes it a
look; once it is cold it is just Active, until a quiet day settles it. Each row
carries `expires` (epoch seconds, 0 when cold) so the page can count it down, as
the Discord thread's own "cache expires in ~5m" notice does.

Work still going after the turn ended keeps a thread off Settled (on Unread or
Read while warm, Active after), over settled and over a `later` wakeup, with its own dot and a line saying what (`background`):
a code review the thread asked for, a `zipper later --after` watching a command,
or a subagent still writing its transcript. Only his own timed snooze and his
pins outrank it. Each is read from the record that owns it, never copied.

Shelves are derived on every read from three records, none copied: the
registry (`conversations.listing`), the turn lock (`convhead.turn_running`), and
the marks (`zipper/deskmarks.py`), plus `later`'s own jobs for wakeups. A snooze
needs no timer to end it: once its time has passed it simply stops counting,
and the row is back on Active with the unseen dot.

A thread with nothing new for QUIET seconds settles by itself, derived here on
read and never written: any new activity moves `came` and it is back on Active,
with no record to clear. A thread asking him something (amber), or whose turn
failed, settles too: an amber question or a failure he has left a day is not
one he is coming back for, and Settled still has it. Only one he marked unread never
settles this way. An unseen reply alone
does not hold a thread: he reads most replies in Discord, which leaves the dot. Unsettling one sets `kept_at`, which counts as
activity, so it returns to the top of Active for another day. Active and Settled
are paged rather than cut, so an old conversation is one "Show more" away.
"""
import datetime, json, os, time

from .base import conversations
from .. import convcore, convhead, deskmarks

GRACE = 2.0          # seconds a finished turn stays on Working, so a row does not flicker
AGENT_QUIET = 120    # a subagent transcript untouched this long is not running
QUIET = 86400        # a day with nothing new settles a thread
ACTIVE_PAGE = 40
SETTLED_PAGE = 10
SHELVES = (('pinned', 'Pinned'), ('working', 'Working'), ('unread', 'Unread'), ('read', 'Read'),
           ('active', 'Active'), ('snoozed', 'Snoozed'), ('settled', 'Settled'))


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def wakeups():
    """{thread: the next pending `zipper later` job}, read from later's own files."""
    from .. import later
    out = {}
    for j in later.jobs():
        if j.get('state') != 'waiting' or not j.get('thread'):
            continue
        try:
            due = datetime.datetime.fromisoformat(j['due']).timestamp() if j.get('due') else None
        except (TypeError, ValueError):
            due = None
        cur = out.get(str(j['thread']))
        # The soonest timed wakeup wins; an --after job (no time) only if there is none.
        if cur is None or (due is not None and (cur['due'] is None or due < cur['due'])):
            out[str(j['thread'])] = {'due': due, 'note': j.get('note') or '',
                                     'after': j.get('after') or ''}
    return out


def reviews(now=None):
    """{thread: 'reviewing PR #n'} for code reviews still in flight, from the
    reviewer's own job files (`zipper/review.py`). A job past STALE_AFTER is a
    reviewer a restart killed, as `review.submit` also believes."""
    from .. import review
    now = now or time.time()
    out = {}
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
        if (j.get('thread') and j.get('state') in ('queued', 'reviewing', 'merging')
                and now - _num(j.get('submitted')) < review.STALE_AFTER):
            out[str(j['thread'])] = 'reviewing PR #%s' % j.get('pr', '?')
    return out


def agent_running(session_path, now):
    """A subagent of this session wrote its transcript in the last AGENT_QUIET
    seconds. Claude Code keeps them in `<session>/subagents/` (`desk_agents.py`)."""
    d = os.path.join(session_path[:-len('.jsonl')], 'subagents')
    try:
        names = os.listdir(d)
    except OSError:
        return False
    for f in names:
        if f.endswith('.jsonl'):
            try:
                if now - os.stat(os.path.join(d, f)).st_mtime < AGENT_QUIET:
                    return True
            except OSError:
                continue
    return False


def place(row, rec, job, running, now):
    """One conversation's shelf, dots and sort key. Pure: everything is passed in.
    `row['background']` is what is still running for it after the turn, or ''."""
    tid = row['thread_id']
    turn_end = _num(rec.get('turn_end'))
    snooze = _num(rec.get('snoozed_until'))
    working = bool(running) or (0 < now - turn_end < GRACE)
    viewed = _num(rec.get('last_viewed'))
    woke = snooze if 0 < snooze <= now else 0
    unseen = bool(rec.get('unread')) or turn_end > viewed or woke > viewed
    # A reply that wants him is a return in its own right: it goes to the top
    # of Active when the titler marks it, not only when the turn ended.
    asked = _num(rec.get('needs_at')) if rec.get('needs') else 0
    came = max(_num(rec.get('msg_at')), turn_end, woke, asked, _num(row.get('last')),
               _num(rec.get('kept_at')))
    # The cache lives from the last turn, whichever door it came through.
    warm_at = max(turn_end, _num(row.get('last')))
    expires = warm_at + convcore.IDLE_EXPIRY if warm_at else 0
    warm = expires > now
    fresh = 'unread' if (unseen or rec.get('unread')) and not running else 'read'
    out = {'thread_id': tid, 'title': row.get('title') or 'conversation',
           'desk': bool(row.get('desk')), 'tokens': row.get('tokens') or 0,
           'pinned': bool(rec.get('pinned_at')), 'settled': bool(rec.get('settled_at')),
           'snoozed': snooze > now, 'working': bool(running),
           'needs': bool(rec.get('needs')),
           'failed': (rec.get('failed') or row.get('error') or '') if not running else '',
           'unseen': unseen and not running, 'wake': None, 'note': '', 'after': '',
           'background': row.get('background') or '', 'expires': expires if warm else 0}
    bg = out['background'] and not running
    if rec.get('pinned_at'):
        shelf, key = 'pinned', _num(rec['pinned_at'])
    elif working:
        shelf, key = 'working', -max(_num(rec.get('sent_at')), _num(row.get('last')))
    elif snooze > now:
        shelf, key = 'snoozed', snooze
        out['wake'] = snooze
    elif bg:
        shelf, key = (fresh if warm else 'active'), -came
    elif rec.get('settled_at'):
        shelf, key = 'settled', -_num(rec['settled_at'])
    elif job:
        shelf, key = 'snoozed', job['due'] if job['due'] is not None else float('inf')
        out.update(wake=job['due'], note=job['note'][:200], after=job['after'][:120])
    elif warm:
        shelf, key = fresh, -came
    elif came and now - came >= QUIET and not rec.get('unread'):
        shelf, key = 'settled', -(came + QUIET)
        out['settled'] = True
    else:
        shelf, key = 'active', -came
    out['shelf'] = shelf
    out['at'] = {'settled': _num(rec.get('settled_at')) or came + QUIET}.get(shelf, came)
    # Read with nothing new: dimmed a little. Never a thread that wants him.
    out['dim'] = not (out['working'] or out['needs'] or out['failed'] or out['unseen'] or bg)
    return out, key


def arrange(rows, marks, jobs, running, now, active=ACTIVE_PAGE, settled=SETTLED_PAGE):
    """The five shelves, in order. `active`/`settled` say how many of each to show."""
    found = {k: [] for k, _ in SHELVES}
    for row in rows:
        tid = row['thread_id']
        r, key = place(row, marks.get(tid) or {}, jobs.get(tid), running(tid), now)
        found[r['shelf']].append((key, tid, r))
    limit = {'active': active, 'settled': settled}
    out = []
    for k, title in SHELVES:
        items = [r for _, _, r in sorted(found[k], key=lambda x: (x[0], x[1]))]
        n = limit.get(k)
        shown = items if n is None else items[:max(0, n)]
        out.append({'key': k, 'title': title, 'rows': shown, 'total': len(items)})
    return out


def rows(active=ACTIVE_PAGE, settled=SETTLED_PAGE, current=''):
    """What `/api/desk/list` returns: the shelves, and the open thread's row
    wherever it sits (it may be on a page not yet shown).

    `local-` rows are dashboard panes, which have no thread to mirror into; they
    stay on the terminal card. The title is the cheap one (the titler's, then
    Claude's own, then the registry's) -- `conv._row_title` can ask Discord, and a list refreshed every
    few seconds must never wait on the network.
    """
    # One registry read for the whole pass: `title()` asks per row, and ~250
    # rows each parsing the registry made this take most of a second.
    with conversations.snapshot():
        return _rows(active, settled, current)


def _rows(active, settled, current):
    now = time.time()
    try:
        jobs = wakeups()
    except Exception:
        jobs = {}
    try:
        under_review = reviews(now)
    except Exception:
        under_review = {}
    reg, proj = conversations.load(), convcore._project_dir()
    base = []
    for r in conversations.listing():
        tid = str(r['thread_id'])
        if tid.startswith('local-'):
            continue
        sess = os.path.join(proj, ((reg.get(tid) or {}).get('session_id')
                                   or convcore.session_id(tid)) + '.jsonl')
        job = jobs.get(tid)
        bg = (under_review.get(tid)
              or ('watching `%s`' % job['after'][:80] if job and job.get('after') and job.get('due') is None else '')
              or ('agent running' if agent_running(sess, now) else ''))
        base.append({'thread_id': tid,
                     'title': conversations.title(tid) or r.get('title') or 'conversation',
                     'desk': bool(r.get('desk')), 'last': r.get('last_active_ts') or 0,
                     'tokens': r.get('context_tokens') or 0, 'error': r.get('desk_error') or '',
                     'background': bg})
    marks = deskmarks.every()
    shelves = arrange(base, marks, jobs, convhead.turn_running, now, active, settled)
    cur = None
    if current:
        cur = next((r for s in shelves for r in s['rows'] if r['thread_id'] == current), None)
        if cur is None:
            row = next((b for b in base if b['thread_id'] == current), None)
            if row:
                cur = place(row, marks.get(current) or {}, jobs.get(current),
                            convhead.turn_running(current), time.time())[0]
    return {'shelves': shelves, 'current': cur, 'now': time.time()}


def act(tid, action, until=None, state=None):
    """A row's menu or shortcut. Settling also archives the Discord thread, in the
    background: the next message posted in it, from either side, unarchives it
    (bot/server.py `handle_threadarchive`), which is what makes new activity
    bring a settled thread back on Discord too."""
    import threading
    from .base import chat
    tid = str(tid or '')
    if not deskmarks._ok(tid) or not conversations.load().get(tid):
        return {'ok': False, 'error': 'no such conversation'}
    try:
        before, after = deskmarks.act(tid, action, until=until, state=state)
    except (TypeError, ValueError) as e:
        return {'ok': False, 'error': str(e)}
    if after.get('settled_at') and not before.get('settled_at'):
        threading.Thread(target=_archive, args=(chat, tid), daemon=True).start()
    return {'ok': True, 'thread_id': tid, 'before': before, 'after': after}


def _archive(chat, tid):
    try:
        chat.discord_archive(tid)
    except Exception:
        pass        # Discord is a mirror; the shelf is already right
