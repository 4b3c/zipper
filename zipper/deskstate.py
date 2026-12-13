"""Is he at the desk? The one fact the desk view and the reply hook share.

A desk conversation (`zipper/web/desk.py`) is mirrored into its Discord thread
as it goes, silently, so the phone always has the context without buzzing while
he is sitting in front of the dashboard. The reply that should buzz is the one
that finishes after he has walked away -- that is the only moment a phone
notification is worth anything.

The page reports presence every 15 seconds for as long as it is open, whether or
not the tab is in front: switching to another tab or app is not leaving (he asked
for that on 2026-12-13; an instant "away" was logic for a problem nobody had).
Leaving is the heartbeat stopping -- the tab closed, the laptop shut, the network
gone -- and it counts after `AWAY_AFTER` seconds of silence.

Kept outside `zipper/web/` because the Stop hook reads it, and the hook must not
import the dashboard.
"""
import os, json, time

from .core import INBOX

PATH = os.path.join(INBOX, 'desk-presence.json')
AWAY_AFTER = 90          # seconds without a heartbeat before he counts as gone


def _load():
    try:
        with open(PATH, encoding='utf-8') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mark(thread_id, here):
    """Record a heartbeat from the desk view showing `thread_id`.

    Keyed per conversation: looking at one conversation is not being present for
    another's reply. A small race between two tabs writing is harmless -- the
    worst case is one heartbeat lost, and the next arrives in 15 seconds.
    """
    d = {k: v for k, v in _load().items()
         if isinstance(v, (int, float)) and time.time() - v < 3600}
    if here:
        d[str(thread_id)] = time.time()
    else:
        d.pop(str(thread_id), None)
    tmp = PATH + '.%d.tmp' % os.getpid()
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(d, fh)
    os.replace(tmp, PATH)


def present(thread_id):
    seen = _load().get(str(thread_id))
    return isinstance(seen, (int, float)) and time.time() - seen < AWAY_AFTER
