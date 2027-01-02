"""Messages waiting behind a running turn: one file per thread, taken as one turn.

A message that finds its conversation busy is written here, in arrival order, and
its `deliver` waits. Whoever takes the turn lock next takes *every* waiting
message at once and runs them as one turn, concatenated; the other waiters see
their message was taken and end without a turn of their own. So three follow-ups
sent during a long turn get one answer, not three turns in a row, each answering
a message the one before already read.

`stop` ends the running turn and nothing else: whatever is waiting here runs next
(`stopturn`). His words, 2027-01-01: stopping should send the message that was
queued. Dropping the queue on a stop lost a message he sent and then stopped for,
thinking the stop would make room for it.

A file, not a list in memory, because deliveries come from more than one process
(the web server, `zipper later`, topic runs). Each entry names its process, and
an entry whose process has died is dropped when the queue is taken: its waiter is
gone, and nobody would answer for it.
"""
import contextlib, fcntl, json, os, time, uuid

from .core import INBOX


def _path(thread_id):
    return os.path.join(INBOX, 'head-%s.queue' % thread_id)


@contextlib.contextmanager
def _locked(thread_id):
    """The queue file, read and written under its own lock (not the turn lock)."""
    os.makedirs(INBOX, exist_ok=True)
    with open(_path(thread_id) + '.lock', 'a+') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            try:
                rows = json.load(open(_path(thread_id), encoding='utf-8'))
                rows = [r for r in rows if isinstance(r, dict) and r.get('id')]
            except (OSError, ValueError):
                rows = []
            box = {'rows': rows}
            yield box
            tmp = _path(thread_id) + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(box['rows'], fh)
            os.replace(tmp, _path(thread_id))
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def add(thread_id, text):
    """Queue `text` behind the running turn. Returns its id."""
    qid = uuid.uuid4().hex
    with _locked(thread_id) as q:
        q['rows'].append({'id': qid, 'text': text, 'at': time.time(), 'pid': os.getpid()})
    return qid


def waiting(thread_id, qid):
    """Is this message still waiting? False once a turn has taken it."""
    with _locked(thread_id) as q:
        return any(r['id'] == qid for r in q['rows'])


def withdraw(thread_id, qid):
    """Take a message back (its waiter gave up). True if it was still waiting,
    False if a turn had already taken it -- then it was delivered after all."""
    with _locked(thread_id) as q:
        n = len(q['rows'])
        q['rows'] = [r for r in q['rows'] if r['id'] != qid]
        return len(q['rows']) < n


def take(thread_id, qid=None):
    """Everything waiting, oldest first, emptying the queue. Called with the turn
    lock held. `qid` is the caller's own entry: None if a turn already took it,
    which means the caller has nothing left to run."""
    with _locked(thread_id) as q:
        rows = [r for r in q['rows'] if _alive(r.get('pid'))]
        if qid is not None and not any(r['id'] == qid for r in rows):
            q['rows'] = [r for r in rows if r['id'] != qid]
            return None
        q['rows'] = []
        return [r['text'] for r in sorted(rows, key=lambda r: r.get('at', 0))]


def count(thread_id):
    """How many messages are waiting (a `stop` says it is running them)."""
    with _locked(thread_id) as q:
        return sum(1 for r in q['rows'] if _alive(r.get('pid')))


def join(texts):
    """Several messages as one prompt: concatenated, in the order he sent them."""
    return '\n\n'.join(t for t in texts if t)
