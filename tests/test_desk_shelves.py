"""The desk's sidebar: shelves, dots, his choices, and the marks store under load.

    python3 -m unittest tests.test_desk_shelves -v

Same rule as tests/test_units.py: the environment is emptied before the package
is imported, and Discord is mocked, so nothing here can post or touch a live vault.
"""
import json, multiprocessing, os, shutil, sys, tempfile, time, unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix='zipper-shelves-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
VAULT = os.path.join(TMP, 'vault')
os.makedirs(os.path.join(VAULT, 'Inbox'))
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'), ZIPPER_VAULT=VAULT)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zipper import convcore, convhead, deskmarks, later, stopturn       # noqa: E402
from zipper.web import desk_list                                        # noqa: E402

NOW = 1_800_000_000.0


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def row(tid, last=0):
    return {'thread_id': tid, 'title': tid, 'last': last}


def shelves(rows, marks, jobs=None, running=(), **kw):
    out = desk_list.arrange(rows, marks, jobs or {}, lambda t: t in running, NOW, **kw)
    return {s['key']: [r['thread_id'] for r in s['rows']] for s in out}, out


def shelf(out, key):
    return next(s['rows'] for s in out if s['key'] == key)


# Older than the prompt cache: a thread this cold is on Active, not Unread or Read.
COLD = NOW - desk_list.convcore.IDLE_EXPIRY - 600


class Shelves(unittest.TestCase):
    def test_each_thread_lands_on_one_shelf(self):
        marks = {'p': {'pinned_at': NOW - 50},
                 'w': {'sent_at': NOW - 5},
                 's': {'settled_at': NOW - 100},
                 'z': {'snoozed_until': NOW + 3600},
                 'a': {}}
        got, _ = shelves([row(t, COLD) for t in 'pwsza'], marks, running={'w'})
        self.assertEqual(got, {'pinned': ['p'], 'working': ['w'], 'unread': [], 'read': [],
                               'active': ['a'], 'snoozed': ['z'], 'settled': ['s']})

    def test_a_quiet_day_settles(self):
        old = NOW - desk_list.QUIET - 60
        marks = {'q': {}, 'n': {'needs': True, 'needs_at': old}, 'f': {'turn_end': old, 'failed': 'x'},
                 'p': {'pinned_at': 1}, 'k': {'kept_at': NOW - 30}, 'm': {'msg_at': NOW - 30},
                 'z': {'snoozed_until': NOW + 60}, 'u': {'unread': True}}
        got, out = shelves([row(t, old) for t in 'qnfpkmzu'], marks)
        self.assertEqual(sorted(got['settled']), ['f', 'n', 'q'])
        self.assertEqual(sorted(got['active']), ['k', 'm', 'u'])
        q = next(r for r in out[-1]['rows'] if r['thread_id'] == 'q')
        self.assertTrue(q['settled'])
        self.assertEqual(q['at'], old + desk_list.QUIET)
        got, _ = shelves([row('r', NOW - desk_list.QUIET + 60)], {})
        self.assertEqual(got['active'], ['r'])

    def test_unsettling_an_aged_thread_brings_it_back(self):
        deskmarks.act('77', 'unsettle', now=NOW)
        rec = deskmarks.get('77')
        self.assertEqual(rec['kept_at'], NOW)
        got, _ = shelves([row('77', NOW - 5 * desk_list.QUIET)], {'77': rec})
        self.assertEqual(got['active'], ['77'])
        before, _ = deskmarks.act('77', 'settle', now=NOW)
        self.assertEqual(before['kept_at'], NOW)

    def test_pinned_beats_working_and_working_beats_settled(self):
        got, _ = shelves([row('p'), row('s')], {'p': {'pinned_at': 1}, 's': {'settled_at': 1}},
                         running={'p', 's'})
        self.assertEqual(got['pinned'], ['p'])
        self.assertEqual(got['working'], ['s'])

    def test_order_within_shelves(self):
        marks = {'p1': {'pinned_at': 10}, 'p2': {'pinned_at': 5},
                 'w1': {'sent_at': NOW - 30}, 'w2': {'sent_at': NOW - 3},
                 's1': {'settled_at': NOW - 30}, 's2': {'settled_at': NOW - 3},
                 'z1': {'snoozed_until': NOW + 90}, 'z2': {'snoozed_until': NOW + 10},
                 # came back: his message for a1, a turn's end for a2
                 'a1': {'msg_at': NOW - 100, 'turn_end': NOW - 400},
                 'a2': {'msg_at': NOW - 900, 'turn_end': NOW - 50}}
        got, _ = shelves([row(t) for t in marks], marks, running={'w1', 'w2'})
        self.assertEqual(got['pinned'], ['p2', 'p1'])
        self.assertEqual(got['working'], ['w2', 'w1'])
        self.assertEqual(got['settled'], ['s2', 's1'])
        self.assertEqual(got['snoozed'], ['z2', 'z1'])
        # Both warm, neither seen: Unread, newest return first.
        self.assertEqual(got['unread'], ['a2', 'a1'])

    def test_background_work_keeps_a_thread_off_settled(self):
        # A review or a watched command outranks settled and a `later` job; his
        # own timed snooze, a pin and a running turn outrank it.
        def bg(t):
            return dict(row(t, COLD), background='reviewing PR #1')
        marks = {'s': {'settled_at': NOW - 10}, 'z': {'snoozed_until': NOW + 600},
                 'p': {'pinned_at': NOW - 5}, 'w': {}, 'j': {}}
        jobs = {'j': {'due': None, 'note': '', 'after': 'sleep 99'}}
        got, out = shelves([bg(t) for t in 'szpwj'], marks, jobs, running={'w'})
        self.assertEqual(sorted(got['active']), ['j', 's'])
        self.assertEqual((got['snoozed'], got['pinned'], got['working']), (['z'], ['p'], ['w']))
        a = {r['thread_id']: r for r in shelf(out, 'active')}
        self.assertEqual(a['s']['background'], 'reviewing PR #1')
        self.assertFalse(a['s']['dim'])

    def test_warm_threads_are_unread_until_opened_then_read(self):
        # A reply in the last hour: Unread until he opens it, Read after, both
        # carrying when the cache expires; an hour on, Active either way.
        marks = {'u': {'turn_end': NOW - 300, 'last_viewed': NOW - 900},
                 'r': {'turn_end': NOW - 300, 'last_viewed': NOW - 60},
                 'm': {'turn_end': NOW - 300, 'last_viewed': NOW - 60, 'unread': True},
                 'cu': {'turn_end': COLD, 'last_viewed': COLD - 60},
                 'cr': {'turn_end': COLD, 'last_viewed': NOW - 60}}
        got, out = shelves([row(t) for t in marks], marks)
        self.assertEqual((sorted(got['unread']), got['read'], sorted(got['active'])),
                         (['m', 'u'], ['r'], ['cr', 'cu']))
        rows = {r['thread_id']: r for s in out for r in s['rows']}
        self.assertEqual(rows['u']['expires'], NOW - 300 + desk_list.convcore.IDLE_EXPIRY)
        self.assertEqual(rows['cu']['expires'], 0)

    def test_the_cache_counts_from_the_last_turn_either_door(self):
        # A Discord turn moves the registry's `last`, not the desk's turn_end.
        got, _ = shelves([row('d', NOW - 120)], {'d': {'turn_end': COLD, 'last_viewed': NOW - 60}})
        self.assertEqual(got['read'], ['d'])

    def test_threads_without_marks_sort_by_the_registry(self):
        got, _ = shelves([row('old', COLD - 9000), row('new', COLD)], {})
        self.assertEqual(got['active'], ['new', 'old'])

    def test_grace_keeps_a_just_finished_turn_on_working(self):
        got, _ = shelves([row('t')], {'t': {'turn_end': NOW - 1}})
        self.assertEqual(got['working'], ['t'])
        got, _ = shelves([row('t')], {'t': {'turn_end': NOW - 5}})
        self.assertEqual(got['unread'], ['t'])

    def test_paging_counts_everything(self):
        marks = {'s%02d' % i: {'settled_at': NOW - i} for i in range(25)}
        rows = [row(t) for t in marks] + [row('a%02d' % i, COLD - i) for i in range(50)]
        got, out = shelves(rows, marks, active=40, settled=10)
        totals = {s['key']: s['total'] for s in out}
        self.assertEqual((len(got['settled']), totals['settled']), (10, 25))
        self.assertEqual((len(got['active']), totals['active']), (40, 50))
        self.assertEqual(got['settled'][0], 's00')

    def test_later_wakeup_snoozes_with_its_note(self):
        jobs = {'t': {'due': NOW + 600, 'note': 'check the build', 'after': ''},
                'u': {'due': None, 'note': 'after ci', 'after': 'gh run watch'}}
        got, out = shelves([row('t'), row('u')], {}, jobs)
        self.assertEqual(got['snoozed'], ['t', 'u'])
        r = shelf(out, 'snoozed')[0]
        self.assertEqual((r['wake'], r['note']), (NOW + 600, 'check the build'))

    def test_wakeups_are_read_from_later_jobs(self):
        os.makedirs(later.DIR, exist_ok=True)
        for jid, state, due in (('a1', 'waiting', '2030-01-01T09:00:00'),
                                ('a2', 'delivered', '2030-01-01T08:00:00')):
            with open(os.path.join(later.DIR, jid + '.json'), 'w') as fh:
                json.dump({'id': jid, 'thread': '77', 'note': jid, 'state': state, 'due': due}, fh)
        try:
            w = desk_list.wakeups()
            self.assertEqual(w['77']['note'], 'a1')
        finally:
            shutil.rmtree(later.DIR)


class Dots(unittest.TestCase):
    def dot(self, rec, running=()):
        _, out = shelves([row('t')], {'t': rec}, running=running)
        return next(r for s in out for r in s['rows'])

    def test_unseen_after_a_turn_he_has_not_viewed(self):
        r = self.dot({'turn_end': NOW - 60, 'last_viewed': NOW - 120})
        self.assertTrue(r['unseen'])
        self.assertFalse(r['dim'])
        r = self.dot({'turn_end': NOW - 60, 'last_viewed': NOW - 30})
        self.assertFalse(r['unseen'])
        self.assertTrue(r['dim'])

    def test_needs_never_dims_and_failed_shows(self):
        self.assertFalse(self.dot({'needs': True, 'last_viewed': NOW})['dim'])
        self.assertEqual(self.dot({'failed': 'boom', 'turn_end': NOW - 60})['failed'], 'boom')
        self.assertEqual(self.dot({'failed': 'boom'}, running={'t'})['failed'], '')

    def test_an_expired_snooze_returns_with_the_unseen_dot_on_top(self):
        _, out = shelves([row('t', NOW - 9000), row('b', COLD)],
                         {'t': {'snoozed_until': NOW - 60, 'last_viewed': NOW - 7200}})
        active = shelf(out, 'active')
        self.assertEqual([r['thread_id'] for r in active], ['t', 'b'])
        self.assertTrue(active[0]['unseen'])


class Store(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(deskmarks.DIR, ignore_errors=True)

    def test_new_activity_unsettles_and_wakes(self):
        deskmarks.act('9', 'settle')
        deskmarks.on_message('9', 'later')
        self.assertIsNone(deskmarks.get('9')['settled_at'])
        deskmarks.act('9', 'snooze', until=time.time() + 3600)
        deskmarks.on_message('9', 'discord')
        self.assertIsNone(deskmarks.get('9')['snoozed_until'])

    def test_his_message_clears_needs_and_counts_as_seen(self):
        deskmarks.set_needs('9', True)
        deskmarks.on_message('9', 'later')                # a wakeup is not his answer
        self.assertTrue(deskmarks.get('9')['needs'])
        deskmarks.on_message('9', 'desk')
        rec = deskmarks.get('9')
        self.assertFalse(rec['needs'])
        self.assertGreater(rec['last_viewed'], 0)

    def test_needs_wakes_a_snooze(self):
        deskmarks.act('9', 'snooze', until=time.time() + 3600)
        deskmarks.set_needs('9', True)
        self.assertIsNone(deskmarks.get('9')['snoozed_until'])

    def test_act_returns_what_undo_restores(self):
        deskmarks.act('9', 'pin')
        before, after = deskmarks.act('9', 'settle')
        self.assertTrue(before['pinned_at'] and after['settled_at'] and not after['pinned_at'])
        deskmarks.act('9', 'restore', state=before)
        rec = deskmarks.get('9')
        self.assertTrue(rec['pinned_at'])
        self.assertIsNone(rec['settled_at'])

    def test_unread_until_seen(self):
        deskmarks.act('9', 'unread')
        self.assertTrue(deskmarks.get('9')['unread'])
        deskmarks.seen('9')
        self.assertFalse(deskmarks.get('9')['unread'])

    def test_refuses_bad_input(self):
        with self.assertRaises(ValueError):
            deskmarks.act('9', 'snooze', until=time.time() - 10)
        with self.assertRaises(ValueError):
            deskmarks.act('9', 'explode')
        deskmarks.seen('../../etc')                       # never a path outside the folder
        self.assertEqual(deskmarks.every(), {})
        self.assertFalse(os.path.exists(os.path.join(VAULT, 'etc.json')))

    def test_a_killed_writer_leaves_a_readable_store(self):
        deskmarks.act('9', 'pin')
        with open(deskmarks._path('9') + '.123.tmp', 'w') as fh:
            fh.write('{"pinned_')                          # half a write, never replaced
        with open(deskmarks._path('8'), 'w') as fh:
            fh.write('{"pinned_')                          # a corrupt record reads as none
        self.assertTrue(deskmarks.get('9')['pinned_at'])
        self.assertEqual(deskmarks.get('8'), {})
        self.assertEqual(set(deskmarks.every()), {'9'})
        deskmarks.act('8', 'pin')                          # and is written over cleanly
        self.assertTrue(deskmarks.get('8')['pinned_at'])

    def test_concurrent_writers_lose_nothing(self):
        ctx = multiprocessing.get_context('fork')
        procs = [ctx.Process(target=_bump, args=(50,)) for _ in range(4)]
        for p in procs:
            p.start()
        for p in procs:
            p.join(30)
        self.assertEqual(deskmarks.get('5')['sent_at'], 200)


def _bump(n):
    for _ in range(n):
        with deskmarks.update('5') as rec:
            v = rec.get('sent_at') or 0
            time.sleep(0.0005)                             # widen the window a race needs
            rec['sent_at'] = v + 1


class Writers(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(deskmarks.DIR, ignore_errors=True)

    def test_deliver_marks_the_message_first(self):
        deskmarks.act('41', 'settle')
        seen = {}
        def fake(tid, text, wait='turn', timeout=None):
            seen['settled'] = deskmarks.get(tid).get('settled_at')
            return {'ok': True}
        with mock.patch.object(convhead, 'deliver', side_effect=fake):
            convcore.deliver('41', 'hello', 'desk')
        self.assertIsNone(seen['settled'])
        self.assertGreater(deskmarks.get('41')['msg_at'], 0)

    def test_turn_end_failed_but_not_when_stopped(self):
        out = {'echoed': True, 'turn_ok': False, 'error': 'acknowledged but the turn did not complete'}
        convhead._mark_end('42', out, time.time())
        self.assertIn('did not complete', deskmarks.get('42')['failed'])
        t0 = time.time() - 1
        stopturn._write('42', {'at': time.time()})
        convhead._mark_end('42', out, t0)
        self.assertEqual(deskmarks.get('42')['failed'], '')
        convhead._mark_end('43', {'echoed': False, 'turn_ok': False, 'error': ''}, time.time())
        self.assertEqual(deskmarks.get('43'), {})          # nothing ran, nothing to say

    def test_settle_archives_the_discord_thread(self):
        convcore.touch('44', title='x')
        # Run the background archive inline, so the call can be checked.
        with mock.patch('zipper.chat.discord_archive') as arch, \
                mock.patch('threading.Thread') as th:
            th.side_effect = lambda target, args, daemon: mock.Mock(start=lambda: target(*args))
            r = desk_list.act('44', 'settle')
            self.assertTrue(r['ok'])
            arch.assert_called_once_with('44')
            arch.reset_mock()
            desk_list.act('44', 'unsettle')
            arch.assert_not_called()
        self.assertFalse(desk_list.act('nope', 'pin')['ok'])


if __name__ == '__main__':
    unittest.main()
