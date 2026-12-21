"""Where each conversation sits in the desk's sidebar, and what its dot says.

One small record per thread, in `Inbox/desk-marks/<thread>.json`:

    pinned_at       when he pinned it; pinned rows sort by this
    settled_at      his mark-done, or the titler's for a quiet scheduled turn (a day
                    with nothing new also settles, derived in `web/desk_list.py`)
    kept_at         his unsettle: counts as activity, so an aged-out thread comes back
    snoozed_until   a manual snooze's wake time (epoch); past means it has woken
    last_viewed     when he last had it in front of him (desk, or wrote from Discord)
    unread          his "mark unread", until he next views it
    needs           a finished turn asks him something (see `set_needs`)
    needs_at        when it began to; a needing thread sorts as having just come back
    urgent          the titler read that reply as time-critical
    msg_at          his last message, from either door
    sent_at         the last message of any kind (his, a wakeup, a peer)
    turn_end        the last turn's end; `failed` says whether it errored

**Not in the conversation registry.** The registry holds delivery provenance,
which the reply hook reads to decide whether to forward, and every write to it
rewrites the whole file under one lock. These marks are written on every desk
heartbeat; sharing that lock and that file would put a sidebar's chatter in the
path of every delivery. The question the marks answer -- which shelf, which dot
-- is asked by the desk alone, so they have one home here, and every writer
(the web server, `convcore.deliver`, `convhead`'s turn, the Stop hook, `later`,
the titler)
goes through `update`.

**Per-thread files, each read-modify-written under its own flock.** Several
conversations' hooks, the bot's inbound path and the page all write, so a
shared file would belong to whoever wrote last. A writer killed mid-write
leaves the previous record whole (`os.replace`), and a killed lock holder's
flock goes with its process.

Kept outside `zipper/web/` because the hooks write it and must not import the
dashboard.
"""
import contextlib, fcntl, json, os, re, time

from .core import INBOX

DIR = os.path.join(INBOX, 'desk-marks')
FIELDS = ('pinned_at', 'settled_at', 'kept_at', 'snoozed_until', 'last_viewed', 'unread',
          'needs', 'needs_at', 'urgent', 'msg_at', 'sent_at', 'turn_end', 'failed')
# What a row's menu changes, and so what undo puts back. Never the facts
# (messages, turns, views): undoing a pin must not un-happen a reply.
CHOICES = ('pinned_at', 'settled_at', 'kept_at', 'snoozed_until', 'unread')
HIS = ('discord', 'desk')       # the doors his own messages come through


def _ok(tid):
    tid = str(tid or '')
    return tid if re.fullmatch(r'[A-Za-z0-9_-]{1,64}', tid) else ''


def _path(tid):
    return os.path.join(DIR, tid + '.json')


def _read(path):
    try:
        with open(path, encoding='utf-8') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def get(tid):
    tid = _ok(tid)
    return _read(_path(tid)) if tid else {}


def every():
    """{thread: record} for every thread with marks. One listdir, no locks:
    each file is replaced whole, so a reader sees the old record or the new."""
    out = {}
    try:
        names = os.listdir(DIR)
    except OSError:
        return out
    for f in names:
        if f.endswith('.json'):
            rec = _read(os.path.join(DIR, f))
            if rec:
                out[f[:-5]] = rec
    return out


@contextlib.contextmanager
def update(tid):
    """Yield the thread's record to change in place; it is saved on exit.

    The lock is a sidecar per thread, so two threads never wait on each other
    and one thread's writers never overwrite each other.
    """
    tid = _ok(tid)
    if not tid:
        yield {}
        return
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, tid + '.lock'), 'a+') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            rec = _read(_path(tid))
            yield rec
            tmp = _path(tid) + '.%d.tmp' % os.getpid()
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump({k: v for k, v in rec.items() if k in FIELDS}, fh)
            os.replace(tmp, _path(tid))
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _wake(rec):
    """New activity: a settled thread comes back, a snoozed one wakes."""
    rec['settled_at'] = None
    rec['snoozed_until'] = None


# ---------------------------------------------------------------- facts

def on_message(tid, source, now=None):
    """A message reached the thread. Called before it is handed over, from
    `convcore.deliver` (both doors, and peers) and `later.run` (wakeups).

    His own message also counts as having seen the thread -- he is in it -- and
    answers whatever it was asking him, so `needs` clears.
    """
    now = now or time.time()
    with update(tid) as rec:
        rec['sent_at'] = now
        _wake(rec)
        if source in HIS:
            rec.update(msg_at=now, last_viewed=now, unread=False, needs=False, urgent=False)


def turn_ended(tid, failed='', now=None):
    """A turn finished: `convhead._run_turn` when it reads the end, and the Stop
    hook (which still fires when a restart of the web server lost that reader)."""
    with update(tid) as rec:
        rec['turn_end'] = now or time.time()
        rec['failed'] = str(failed or '')[:300]


def seen(tid, now=None):
    """He has the thread in front of him at the desk."""
    with update(tid) as rec:
        rec['last_viewed'] = now or time.time()
        rec['unread'] = False


def set_needs(tid, on=True, now=None):
    """True when a finished turn's reply asks him something. It shows the amber
    dot, wakes a snoozed thread and brings a settled one back; his next message
    from either door clears it (`on_message`)."""
    with update(tid) as rec:
        rec['needs'] = bool(on)
        if on:
            rec['needs_at'] = now or time.time()
            _wake(rec)
        else:
            rec['urgent'] = False


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def classified(tid, since, needs, urgent=False, settle=False, now=None):
    """The titler's verdict on a finished turn (`zipper/titler.py`). Returns what
    it did: 'stale', 'needs', 'urgent', 'settled' or 'quiet'.

    `since` is when the classified turn's last prompt reached the transcript. A
    message recorded after it -- his, a wakeup's, a peer's -- means a newer turn
    exists or is coming, so the verdict is about a reply that is no longer the
    latest and changes nothing. Checked under the thread's lock, so a message
    landing at the same moment is either seen here or wakes the thread after.

    Only ever sets `needs`, never clears it: his own message clears it, and a
    reply that asks nothing does not answer an earlier question still standing.
    `settle` (a scheduled turn that needs nothing) is refused while `needs` stands,
    and on a pinned thread, which he keeps in view on purpose.
    """
    now = now or time.time()
    with update(tid) as rec:
        if not rec and not _ok(tid):
            return 'stale'
        if _num(rec.get('sent_at')) > since or _num(rec.get('msg_at')) > since:
            return 'stale'
        if needs:
            rec.update(needs=True, needs_at=now, urgent=bool(urgent))
            _wake(rec)
            return 'needs'
        # Time-critical but asking nothing (a reminder, an FYI with a deadline):
        # it comes back like any finished turn, with the unseen dot that reading
        # clears, and is never settled -- but it is not his to answer, so no amber.
        if urgent:
            _wake(rec)
            return 'urgent'
        if (settle and not rec.get('needs') and not rec.get('pinned_at')
                and not rec.get('settled_at')):
            rec.update(settled_at=now, snoozed_until=None)
            return 'settled'
        return 'quiet'


# ---------------------------------------------------------------- his choices

def act(tid, action, until=None, state=None, now=None):
    """A sidebar action. Returns (before, after): `before` is what undo restores.

    pin/unpin, settle/unsettle, snooze (until: epoch seconds)/unsnooze, unread,
    restore (state: a `before`). Settling unpins and unsnoozes; pinning and
    snoozing unsettle -- one thread sits on one shelf.
    """
    now = now or time.time()
    with update(tid) as rec:
        before = {k: rec.get(k) for k in CHOICES}
        if action == 'pin':
            rec.update(pinned_at=now, settled_at=None, snoozed_until=None)
        elif action == 'unpin':
            rec['pinned_at'] = None
        elif action == 'settle':
            # Settling is his answer to whatever it was asking: it is handled.
            rec.update(settled_at=now, pinned_at=None, snoozed_until=None, needs=False, urgent=False)
        elif action == 'unsettle':
            rec.update(settled_at=None, kept_at=now)
        elif action == 'snooze':
            until = float(until)
            if until <= now:
                raise ValueError('the wake time is in the past')
            rec.update(snoozed_until=until, settled_at=None, pinned_at=None)
        elif action == 'unsnooze':
            rec['snoozed_until'] = None
        elif action == 'unread':
            rec['unread'] = True
        elif action == 'restore':
            rec.update({k: (state or {}).get(k) for k in CHOICES})
        else:
            raise ValueError('no such action: %r' % action)
        after = {k: rec.get(k) for k in CHOICES}
    return before, after
