"""The titler: Haiku's answer parsed, stale verdicts dropped, scheduled turns settled,
its title preferred, and one call at a time.

    python3 -m unittest tests.test_titler -v

Same rule as tests/test_units.py: the environment is emptied before the package is
imported. No real Haiku call is made: every `handle` gets a fake runner, `_spawn` is
replaced, and Discord is mocked.
"""
import datetime, fcntl, json, os, shutil, sys, tempfile, time, unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix='zipper-titler-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
VAULT = os.path.join(TMP, 'vault')
os.makedirs(os.path.join(VAULT, 'Inbox'))
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'), ZIPPER_VAULT=VAULT)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zipper import convcore, conversations, deskmarks, titler        # noqa: E402
from zipper.web import desk_list                                     # noqa: E402

T0 = time.time() - 600          # when the classified turn's prompt was written


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace('+00:00', 'Z')


def user(text, t=T0, **kw):
    return dict({'type': 'user', 'timestamp': iso(t), 'message': {'role': 'user', 'content': text}}, **kw)


def asst(text, stop='end_turn', t=T0 + 5):
    return {'type': 'assistant', 'timestamp': iso(t), 'uuid': 'u%f' % t,
            'message': {'stop_reason': stop, 'content': [{'type': 'text', 'text': text}]}}


def tool(t=T0 + 2):
    return [{'type': 'assistant', 'timestamp': iso(t), 'message': {'stop_reason': 'tool_use',
             'content': [{'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ls'}}]}},
            {'type': 'user', 'timestamp': iso(t), 'message': {'content': [
                {'type': 'tool_result', 'content': 'SECRET-TOOL-OUTPUT'}]}}]


def write(path, rows):
    with open(path, 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r) + '\n')
    return path


def answer(title='Desk sidebar shelves and snooze', needs=False, urgent=False, raw=None):
    """A fake runner: what `claude -p --output-format json` prints."""
    body = raw if raw is not None else json.dumps({'title': title, 'needs': needs, 'urgent': urgent})
    calls = []

    def run(prompt):
        calls.append(prompt)
        return json.dumps({'type': 'result', 'is_error': False, 'result': body})
    run.calls = calls
    return run


class Base(unittest.TestCase):
    def setUp(self):
        for d in (deskmarks.DIR, titler.DIR):
            shutil.rmtree(d, ignore_errors=True)
        try:
            os.remove(convcore.CONV_JSON)
        except OSError:
            pass
        self.paths = {}
        self.p = [mock.patch.object(titler, '_transcript', lambda tid, row=None: self.paths.get(tid, '')),
                  mock.patch.object(titler, '_spawn'),
                  mock.patch.object(titler, '_running', lambda tid: tid in self.running),
                  mock.patch('zipper.chat.discord_on', return_value=True),
                  mock.patch('zipper.chat._bot', return_value={'ok': True}),
                  mock.patch('zipper.chat.discord_archive', return_value={'ok': True})]
        self.running = set()
        _, self.spawn, _, _, self.bot, self.archive = [p.start() for p in self.p]

    def tearDown(self):
        for p in self.p:
            p.stop()

    def thread(self, tid, rows, title='first words of the first message'):
        convcore.touch(tid, title=title)
        self.paths[tid] = write(os.path.join(TMP, tid + '.jsonl'), rows)


class Parse(Base):
    def env(self, result, **kw):
        return json.dumps(dict({'type': 'result', 'is_error': False, 'result': result}, **kw))

    def test_plain_and_fenced_answers(self):
        got = titler.parse(self.env('{"title": "Pantry price test", "needs": true, "urgent": false}'))
        self.assertEqual(got, {'title': 'Pantry price test', 'needs': True, 'urgent': False})
        got = titler.parse(self.env('Here:\n```json\n{"title": "x y z.", "needs": "false", '
                                    '"urgent": "TRUE"}\n```'))
        self.assertEqual(got, {'title': 'X y z', 'needs': False, 'urgent': True})

    def test_failures_raise(self):
        for out in ('not json', self.env('no object here'), self.env('{"title": "a"}'),
                    self.env('{"title": "a", "needs": "maybe", "urgent": false}'),
                    self.env('Claude AI usage limit reached', is_error=True),
                    json.dumps({'type': 'result', 'subtype': 'error_during_execution'})):
            with self.assertRaises(titler.Failed, msg=out):
                titler.parse(out)

    def test_title_cleaning(self):
        self.assertEqual(titler.clean_title(' "desk  sidebar shelves!" '), 'Desk sidebar shelves')
        self.assertEqual(titler.clean_title('word ' * 20), '')
        self.assertEqual(titler.clean_title(None), '')
        # A bad title still leaves the needs verdict usable.
        got = titler.parse(self.env('{"title": "", "needs": true, "urgent": false}'))
        self.assertEqual(got['title'], '')
        self.assertTrue(got['needs'])


class Transcript(Base):
    def test_turns_skip_tools_and_harness_rows(self):
        rows = ([user('first question', T0 - 100), asst('first answer', t=T0 - 90)]
                + [user('Base directory for this skill', T0 - 80, isMeta=True)]
                + [user('second question')] + tool()
                + [asst('interim', 'tool_use'), asst('the final reply')]
                + [{'type': 'queue-operation', 'operation': 'enqueue', 'content': 'and this too',
                    'timestamp': iso(T0 + 3)}])
        ts = titler.turns(write(os.path.join(TMP, 't.jsonl'), rows))
        self.assertEqual(len(ts), 2)
        self.assertEqual(ts[-1]['users'], ['second question', 'and this too'])
        self.assertEqual(ts[-1]['reply'], 'the final reply')
        self.assertAlmostEqual(ts[-1]['at'], T0 + 3, places=2)
        text = titler.condense(ts)
        self.assertNotIn('SECRET-TOOL-OUTPUT', text)
        self.assertNotIn('Base directory', text)
        self.assertLess(text.index('first question'), text.index('second question'))

    def test_condense_keeps_the_last_reply_whole_and_drops_old_turns_first(self):
        ts = [{'users': ['old %d ' % i + 'x' * 500], 'reply': 'y' * 700, 'at': 1} for i in range(40)]
        ts.append({'users': ['latest'], 'reply': 'R' * 9000, 'at': 2})
        text = titler.condense(ts, budget=12000)
        self.assertIn('R' * 9000, text)
        self.assertIn('old 39', text)              # the newest earlier turn made it
        self.assertNotIn('old 0 ', text)           # the oldest did not
        self.assertTrue(text.startswith('[earlier messages left out]'))
        self.assertLess(len(text), 12000 + 2000)


class Marks(Base):
    def test_his_turn_sets_needs_and_moves_to_top(self):
        self.thread('100', [user('should I ship it?'), asst('Ship now or wait for Monday?')])
        conversations.note_delivery('100', 'should I ship it?', 'discord')
        self.assertEqual(titler.handle({'tid': '100'}, answer(needs=True)), 'needs')
        rec = deskmarks.get('100')
        self.assertTrue(rec['needs'])
        # Older turn end, but the needs-you mark is the newest return: top of its
        # shelf (Unread: both replies are within the hour and unopened).
        rows = [{'thread_id': '100', 'title': 'a', 'last': 0}, {'thread_id': '101', 'title': 'b', 'last': 0}]
        marks = {'100': dict(rec, turn_end=T0), '101': {'turn_end': T0 + 60}}
        out = desk_list.arrange(rows, marks, {}, lambda t: False, time.time())
        active = [r['thread_id'] for s in out if s['key'] == 'unread' for r in s['rows']]
        self.assertEqual(active, ['100', '101'])

    def test_stale_verdicts_change_nothing_but_the_title(self):
        rows = [user('do the thing'), asst('Which one, A or B?')]
        # A message after the classified turn's prompt.
        self.thread('110', rows)
        with deskmarks.update('110') as rec:
            rec['sent_at'] = T0 + 30
        self.assertEqual(titler.handle({'tid': '110'}, answer('Choosing A or B', needs=True)), 'stale')
        self.assertFalse(deskmarks.get('110').get('needs'))
        self.assertEqual(conversations.title('110'), 'Choosing A or B')
        # A turn running now.
        self.thread('111', rows)
        self.running = {'111'}
        self.assertEqual(titler.handle({'tid': '111'}, answer(needs=True)), 'stale')
        self.running = set()
        # A newer request queued for the thread.
        self.thread('112', rows)
        os.makedirs(titler.PENDING, exist_ok=True)
        titler._write(titler._pending('112'), {'tid': '112', 'at': time.time()})
        self.assertEqual(titler.handle({'tid': '112'}, answer(needs=True)), 'stale')
        self.assertFalse(deskmarks.get('112').get('needs'))

    def test_failure_changes_nothing(self):
        self.thread('120', [user('hi'), asst('Want me to?')])
        for bad in (answer(raw='nope'), lambda p: (_ for _ in ()).throw(titler.Failed('timed out'))):
            self.assertEqual(titler.handle({'tid': '120'}, bad), 'failed')
        self.assertEqual(deskmarks.get('120'), {})
        self.assertNotEqual((convcore.load()['120']).get('title_src'), 'haiku')
        with open(titler.LOG) as fh:
            self.assertIn('FAIL', fh.read())


class Settle(Base):
    def pass_thread(self, tid):
        self.thread(tid, [user('This is a scheduled bookkeeping pass...'),
                          asst('NOTIFY: yes\nFiled 3 emails.')], title='Bookkeeping · Sun 10am')

    def test_quiet_pass_settles_and_archives(self):
        self.pass_thread('200')
        self.assertEqual(titler.handle({'tid': '200', 'origin': 'pass'}, answer('Sunday bookkeeping pass')),
                         'settled')
        self.assertTrue(deskmarks.get('200')['settled_at'])
        self.archive.assert_called_once_with('200')

    def test_pass_that_needs_him_or_is_urgent_stays(self):
        self.pass_thread('201')
        self.assertEqual(titler.handle({'tid': '201', 'origin': 'pass'}, answer(needs=True)), 'needs')
        self.pass_thread('202')
        # Urgent but asking nothing: kept out of Settled, but no amber dot.
        self.assertEqual(titler.handle({'tid': '202', 'origin': 'topic'}, answer(urgent=True)), 'urgent')
        for tid in ('201', '202'):
            self.assertFalse(deskmarks.get(tid).get('settled_at'))
        self.assertTrue(deskmarks.get('201')['needs'])
        self.assertFalse(deskmarks.get('202').get('needs'))
        self.archive.assert_not_called()

    def test_settling_clears_needs(self):
        self.pass_thread('203')
        titler.handle({'tid': '203', 'origin': 'pass'}, answer(needs=True))
        deskmarks.act('203', 'settle')
        self.assertFalse(deskmarks.get('203')['needs'])

    def test_wakeup_turn_settles_but_his_or_unknown_never(self):
        self.thread('210', [user('[zipper later] check the build'), asst('Build is green.')])
        conversations.note_delivery('210', '[zipper later] check the build', 'later')
        self.assertEqual(titler.handle({'tid': '210'}, answer()), 'settled')
        for tid, src in (('211', 'discord'), ('212', 'desk'), ('213', None), ('214', 'review')):
            self.thread(tid, [user('ping'), asst('Done.')])
            if src:
                conversations.note_delivery(tid, 'ping', src)
            self.assertEqual(titler.handle({'tid': tid}, answer()), 'quiet', src)
            self.assertFalse(deskmarks.get(tid).get('settled_at'), src)

    def test_his_message_in_the_turn_blocks_settling(self):
        # A wakeup opened the turn, and he added a message to it.
        self.thread('220', [user('[zipper later] check', T0 - 5), asst('…', 'tool_use'),
                            {'type': 'queue-operation', 'operation': 'enqueue',
                             'content': 'also check X', 'timestamp': iso(T0)},
                            asst('Both fine.')])
        conversations.note_delivery('220', '[zipper later] check', 'later')
        conversations.note_delivery('220', 'also check X', 'discord')
        self.assertEqual(titler.handle({'tid': '220'}, answer()), 'quiet')

    def test_standing_question_or_pin_blocks_settling(self):
        self.pass_thread('230')
        deskmarks.set_needs('230', True)
        with deskmarks.update('230') as rec:
            rec['needs_at'] = rec['sent_at'] = T0 - 100
        self.assertEqual(titler.handle({'tid': '230', 'origin': 'pass'}, answer()), 'quiet')
        self.assertTrue(deskmarks.get('230')['needs'])          # not cleared either
        self.pass_thread('231')
        deskmarks.act('231', 'pin', now=T0 - 100)
        self.assertEqual(titler.handle({'tid': '231', 'origin': 'pass'}, answer()), 'quiet')

    def test_backfill_only_titles(self):
        self.pass_thread('240')
        self.assertEqual(titler.handle({'tid': '240', 'kind': 'backfill', 'origin': 'pass'}, answer()),
                         'titled')
        self.assertEqual(deskmarks.get('240'), {})


class Titles(Base):
    def test_haiku_title_wins_and_the_thread_is_renamed_once(self):
        rows = [user('when im on a blank page in the desk, can you'),
                {'type': 'ai-title', 'aiTitle': "Claude's own title"}, asst('Done.')]
        self.thread('300', rows, title='when im on a blank page in the desk, can you')
        # The transcript lookup convstate does, pointed at this file.
        with mock.patch('zipper.convstate._project_dir', lambda path=None: TMP):
            convcore.touch('300', session_id='300')
            self.assertEqual(conversations.title('300'), "Claude's own title")
            run = answer('Desk empty page status')
            titler.handle({'tid': '300'}, run)
            self.assertIn("Current title: Claude's own title", run.calls[0])
            self.assertEqual(conversations.title('300'), 'Desk empty page status')
        self.bot.assert_called_once_with('/threadrename', {'thread_id': '300',
                                                           'name': 'Desk empty page status'}, timeout=8)
        self.assertEqual(convcore.load()['300']['discord_name'], 'Desk empty page status')
        # Kept the same next turn: no second rename.
        titler.handle({'tid': '300'}, answer('Desk empty page status'))
        self.assertEqual(self.bot.call_count, 1)

    def test_title_is_set_once(self):
        self.thread('320', [user('can you file my email'), asst('Filed.')], title='can you file my email')
        titler.handle({'tid': '320'}, answer('Gmail filing rules'))
        self.assertEqual(conversations.title('320'), 'Gmail filing rules')
        titler.handle({'tid': '320'}, answer('Chat title renaming'))
        self.assertEqual(conversations.title('320'), 'Gmail filing rules')
        self.assertEqual(self.bot.call_count, 1)

    def test_no_rename_when_the_thread_already_has_the_name_or_too_soon(self):
        self.thread('310', [user('x'), asst('y')], title='Pantry price test')
        titler.handle({'tid': '310'}, answer('Pantry price test'))
        self.bot.assert_not_called()
        self.assertEqual(convcore.load()['310']['title_src'], 'haiku')
        convcore.touch('310', renamed_at=int(time.time()))
        titler.handle({'tid': '310'}, answer('Pantry price experiment'))
        self.bot.assert_not_called()                       # Discord's limit; next turn retries


class Queue(Base):
    def test_requests_collapse_and_backfill_never_replaces_a_turn(self):
        self.thread('400', [user('x'), asst('y')])
        with mock.patch.object(titler, 'busy', return_value=False):
            self.assertTrue(titler.request('400'))
            self.assertTrue(titler.request('400', origin='pass'))
            self.assertFalse(titler.request('400', kind='backfill'))
        self.assertEqual(len(titler.jobs()), 1)
        self.assertEqual(titler.jobs()[0]['origin'], 'pass')
        self.assertEqual(self.spawn.call_count, 2)
        self.assertFalse(titler.request('401'))               # no transcript, nothing asked
        self.assertFalse(titler.request('local-1'))
        with mock.patch.dict(os.environ, ZIPPER_TITLER='off'):
            self.assertFalse(titler.request('400'))

    def test_no_drainer_started_while_one_holds_the_lock(self):
        self.thread('410', [user('x'), asst('y')])
        os.makedirs(titler.DIR, exist_ok=True)
        with open(titler.LOCK, 'a+') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            self.assertTrue(titler.request('410'))
            self.spawn.assert_not_called()
            self.assertEqual(titler.drain(answer()), 0)      # another holds it: leaves at once
            self.assertEqual(len(titler.jobs()), 1)          # and leaves the request
            fcntl.flock(fh, fcntl.LOCK_UN)

    def test_drain_runs_one_at_a_time_turns_first(self):
        order, live = [], []

        def run(prompt):
            live.append(1)
            self.assertEqual(len(live), 1)
            order.append(prompt.split('USER: ')[1].split('\n')[0])
            live.pop()
            return json.dumps({'result': '{"title": "T t t", "needs": false, "urgent": false}'})
        for tid in ('420', '421', '422'):
            self.thread(tid, [user('msg %s' % tid), asst('ok')])
        titler.request('420', kind='backfill')
        titler.request('421')
        titler.request('422', kind='backfill')
        for j in titler.jobs():                              # all past the settle delay
            titler._write(titler._pending(j['tid']), dict(j, at=time.time() - 10))
        titler.drain(run)
        self.assertEqual(order[0], 'msg 421')
        self.assertEqual(sorted(order), ['msg 420', 'msg 421', 'msg 422'])
        self.assertEqual(titler.jobs(), [])
        self.assertEqual(os.listdir(titler.WORKING), [])

    def test_waits_for_the_turn_and_the_settle_delay(self):
        self.thread('430', [user('x'), asst('y')])
        titler.request('430')
        run = answer()
        slept = []
        self.assertTrue(titler.step(run, sleep=slept.append))  # too fresh: waits
        self.assertEqual(run.calls, [])
        self.running = {'430'}
        self.assertTrue(titler.step(run, now=time.time() + 10, sleep=slept.append))
        self.assertEqual(run.calls, [])                        # turn still running
        self.running = set()
        self.assertTrue(titler.step(run, now=time.time() + 10, sleep=slept.append))
        self.assertEqual(len(run.calls), 1)
        self.assertFalse(titler.step(run))

    def test_a_killed_drainers_claim_is_put_back(self):
        os.makedirs(titler.WORKING, exist_ok=True)
        titler._write(os.path.join(titler.WORKING, '440.json'), {'tid': '440', 'at': 1})
        titler._recover()
        self.assertEqual([j['tid'] for j in titler.jobs()], ['440'])

    def test_backfill_skips_titled_and_local(self):
        for tid in ('450', '451', 'local-x'):
            self.thread(tid, [user('x'), asst('y')])
        convcore.touch('451', title_src='haiku')
        with mock.patch.object(titler, 'busy', return_value=False):
            self.assertEqual(titler.backfill(), 1)
        self.assertEqual([j['kind'] for j in titler.jobs()], ['backfill'])
        self.spawn.assert_called_once()


class Call(unittest.TestCase):
    def test_flags_keep_it_out_of_everything(self):
        a = titler.argv()
        for flag in ('--no-session-persistence', '--strict-mcp-config', '--disable-slash-commands'):
            self.assertIn(flag, a)
        self.assertEqual(a[a.index('--model') + 1], 'haiku')
        self.assertEqual(a[a.index('--tools') + 1], '')
        self.assertTrue(json.loads(a[a.index('--settings') + 1])['disableAllHooks'])
        with mock.patch.dict(os.environ, ZIPPER_DISCORD_THREAD='1', ZIPPER_CONVERSATION='x'):
            env = titler._env()
        self.assertNotIn('ZIPPER_DISCORD_THREAD', env)
        self.assertNotIn('ZIPPER_CONVERSATION', env)


if __name__ == '__main__':
    unittest.main()
