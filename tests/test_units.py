"""Unit tests: the pure parts, fast, with no network, no Claude and no Discord.

    python3 -m unittest tests.test_units -v

Run in CI on every pull request (.github/workflows/check.yml). The environment is
emptied of anything zipper reads before the package is imported, so a run on the
box cannot touch the live vault, settings or .env -- a sandbox that inherited the
live environment once logged a second bot in with the real token.
"""
import base64, datetime, json, os, shutil, subprocess, sys, tempfile, time, unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix='zipper-units-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'),
                  ZIPPER_VAULT=os.path.join(TMP, 'vault'))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from zipper import scoops, settings, supervise, setup, runqueue   # noqa: E402
from zipper import review, discordsetup                            # noqa: E402
from scoops import backup, peers, upstream                        # noqa: E402
from scoops.host import hostd, hostd_taps                         # noqa: E402


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class DiscordConnect(unittest.TestCase):
    """The host side of `zipper discord connect` that needs no Docker."""

    def test_a_home_joins_the_gateway_network_once_and_odd_ones_are_left_alone(self):
        d = tempfile.mkdtemp(dir=TMP)
        tpl = open(os.path.join(ROOT, 'template', 'home', 'compose.yml')).read()
        with open(os.path.join(d, 'compose.yml'), 'w') as fh:
            fh.write(tpl)
        self.assertEqual(discordsetup.join_network(d), '')
        once = open(os.path.join(d, 'compose.yml')).read()
        self.assertIn('    networks: [default, zipper-gateway]', once)
        self.assertTrue(once.rstrip().endswith('zipper-gateway:\n    external: true'))
        self.assertEqual(discordsetup.join_network(d), '')            # idempotent
        self.assertEqual(open(os.path.join(d, 'compose.yml')).read(), once)
        with open(os.path.join(d, 'compose.yml'), 'w') as fh:
            fh.write('services:\n  z:\n    hostname: z\nnetworks:\n  mine: {}\n')
        self.assertIn('external network', discordsetup.join_network(d))
        self.assertNotIn('zipper-gateway]', open(os.path.join(d, 'compose.yml')).read())

    def test_the_invite_link_comes_from_the_token(self):
        head = base64.b64encode(b'900000000000000001').decode().rstrip('=')
        self.assertEqual(discordsetup.client_id(head + '.x.y'), '900000000000000001')
        self.assertEqual(discordsetup.client_id('zt_abc'), '')
        self.assertIn('client_id=900000000000000001', discordsetup.invite_link('900000000000000001'))
        self.assertEqual(discordsetup.invite_link(''), '')


class Review(unittest.TestCase):
    job = {'slug': 'x', 'path': '/w/x', 'branch': 'zipper-0/x', 'pr': 7, 'round': 1,
           'title': 'Fix the digest', 'purpose': 'The digest skipped Fridays.', 'test': ''}

    def test_verdict(self):
        self.assertEqual(review.verdict('tested it\nVERDICT: APPROVE'), 'APPROVE')
        self.assertEqual(review.verdict('VERDICT: APPROVE\nno wait\n**VERDICT: REJECT**'),
                         'REJECT')
        self.assertIsNone(review.verdict('looks fine to me'))
        self.assertIsNone(review.verdict('the VERDICT: APPROVE line goes last'))

    def test_long_tester_reply_keeps_its_verdict(self):
        reply = 'x' * 8000 + '\nVERDICT: REJECT'
        out = json.dumps({'type': 'result', 'result': reply})
        self.assertEqual(review.parse_tester(out, 'warning: something\n'), ('REJECT', reply))
        self.assertEqual(review.parse_tester('not json', 'boom')[0], None)

    def _merge(self, update_lines, rc):
        from unittest import mock
        from zipper import code
        def update(force, log):
            for ln in update_lines:
                log(ln)
            return rc
        ok = mock.Mock(returncode=0, stdout='', stderr='')
        with mock.patch.object(review, 'DIR', TMP), \
                mock.patch.object(review, 'approve_and_merge', return_value=None), \
                mock.patch.object(review, '_wait_quiet'), \
                mock.patch.object(review, 'revert', return_value='Reverted on main: #9.') as rv, \
                mock.patch.object(code, '_fetch'), \
                mock.patch.object(code, '_git', return_value=ok), \
                mock.patch.object(code, 'update', side_effect=update):
            job = dict(self.job, repo='o/r')
            return review.merge_and_restart(job), rv.called, job

    def test_a_merge_that_does_not_come_up_is_reverted(self):
        (ok, stage, detail), reverted, job = self._merge(
            ['update: ROLLED BACK to abc -- the dashboard did not come back'], 1)
        self.assertFalse(ok)
        self.assertEqual(stage, 'restart')
        self.assertTrue(reverted)
        self.assertIn('Reverted on main', detail)

    def test_a_refused_update_is_not_reverted(self):
        (ok, stage, _), reverted, _ = self._merge(['update: REFUSED -- local edits'], 1)
        self.assertEqual((ok, stage, reverted), (False, 'restart', False))
        (ok, stage, _), reverted, _ = self._merge(['update: now at abc'], 0)
        self.assertEqual((ok, stage, reverted), (True, 'merged', False))

    def test_checks_not_registered_yet_are_waited_for(self):
        from unittest import mock
        calls = []
        def run(argv, cwd, timeout, env=None):
            calls.append(argv[2])
            if argv[2] == 'checks' and calls.count('checks') < 3:
                return 1, "no checks reported on the 'x' branch"
            return 0, ''
        with mock.patch.object(review, '_run', side_effect=run), \
                mock.patch.object(review.time, 'sleep'):
            self.assertIsNone(review.approve_and_merge('9', 'o/r', 'ok'))
        self.assertEqual(calls, ['checks', 'checks', 'checks', 'review', 'merge'])

    def test_a_failing_check_is_not_retried(self):
        from unittest import mock
        with mock.patch.object(review, '_run', return_value=(1, 'check  fail  1m')), \
                mock.patch.object(review.time, 'sleep') as sl:
            self.assertEqual(review.approve_and_merge('9', 'o/r', 'ok')[0], 'ci')
        sl.assert_not_called()

    def test_revert_reports_a_network_error_instead_of_raising(self):
        import urllib.error
        from unittest import mock
        from zipper import code
        with mock.patch.object(review, '_run', return_value=(0, 'abc123\n')), \
                mock.patch.object(code, 'start', return_value=('b', TMP)), \
                mock.patch.object(code, '_git', return_value=mock.Mock(returncode=0)), \
                mock.patch.object(code, 'propose', side_effect=urllib.error.URLError('down')):
            out = review.revert(dict(self.job, repo='o/r'))
        self.assertIn('main is still broken', out)

    def test_prompt_carries_the_purpose(self):
        p = review.tester_prompt(self.job)
        self.assertIn('The digest skipped Fridays.', p)
        self.assertIn('#7', p)
        self.assertIn('not given', p)

    def test_messages(self):
        ok = review.message(dict(self.job, state='merged', stage='merged', detail='',
                                 tester='all good'))
        self.assertIn('APPROVED', ok)
        self.assertIn('worktree remove', ok)
        bad = review.message(dict(self.job, state='rejected', stage='checks',
                                  detail='Traceback: boom', tester=''))
        self.assertIn('REJECTED at checks', bad)
        self.assertIn('Traceback: boom', bad)
        self.assertIn('review` again', bad)
        last = review.message(dict(self.job, state='rejected', stage='tester', detail='',
                                   tester='wrong', round=review.MAX_ROUNDS))
        self.assertIn('ask the operator', last)


class TOTP(unittest.TestCase):
    def test_rfc6238_vector(self):
        # RFC 6238 appendix B, SHA-1, T=59: 94287082.
        self.assertEqual(hostd._hotp(b'12345678901234567890', 59 // 30, 8), '94287082')

    def test_code_works_once(self):
        secret = base64.b32encode(b'A' * 20).decode()
        code, counter = hostd.totp(secret)
        used = hostd.check_code(secret, code, last_used=0)
        self.assertEqual(used, counter)
        self.assertIsNone(hostd.check_code(secret, code, last_used=used))

    def test_wrong_code(self):
        secret = base64.b32encode(b'A' * 20).decode()
        self.assertIsNone(hostd.check_code(secret, '000000', last_used=0, t=10 ** 9))


class HostTiers(unittest.TestCase):
    cfg = dict(hostd.DEFAULT_CONFIG, services=['zipper-web', 'pantry'],
               restart_auto=['zipper-web'])

    def tier(self, verb, *args):
        return hostd.classify(self.cfg, 'zipper-1', verb, list(args))[0]

    def test_tiers(self):
        self.assertEqual(self.tier('status'), 'read')
        self.assertEqual(self.tier('service.logs', 'pantry'), 'read')
        self.assertEqual(self.tier('service.restart', 'zipper-web'), 'routine')
        self.assertEqual(self.tier('service.restart', 'pantry'), 'advanced')
        self.assertEqual(self.tier('run', 'ls'), 'advanced')

    def test_own_container_only(self):
        _, argv, _ = hostd.classify(self.cfg, 'zipper-1', 'container.restart', ['zipper-0'])
        self.assertEqual(argv[-1], 'zipper-1')

    def test_refusals(self):
        for verb, args in (('service.status', ['nginx']), ('rm', ['-rf', '/']), ('run', [])):
            with self.assertRaises(ValueError):
                hostd.classify(self.cfg, 'zipper-1', verb, args)

    def test_approval_is_the_requesters(self):
        secret = base64.b32encode(b'C' * 20).decode()
        st = hostd.State(dict(self.cfg, totp_secret=secret, zippers={
            'zipper-0': {'tiers': ['advanced']}, 'zipper-1': {'tiers': ['advanced']}}))
        st.pending[1] = {'zipper': 'zipper-0', 'what': 'true', 'desc': 'true', 'at': time.time()}
        code = hostd.totp(secret)[0]
        self.assertIn('not yours', hostd._approve(st, 'zipper-1', ['1', code])['error'])
        self.assertIn(1, st.pending)

    def test_sites_are_per_zipper_and_need_no_code(self):
        cfg = dict(self.cfg, sites={'shop': '/opt/shop', 'other': '/opt/other'},
                   zippers={'zipper-0': {'tiers': ['read', 'routine'], 'sites': ['shop']}})
        tier, what, _ = hostd.classify(cfg, 'zipper-0', 'site.deploy', ['shop'])
        self.assertEqual(tier, 'routine')
        self.assertIn("cd /opt/shop &&", what)
        self.assertIn('pull --ff-only', what)
        self.assertEqual(hostd.classify(cfg, 'zipper-0', 'site.logs', ['shop', '50'])[0], 'read')
        for args in (['other'], ['shop; rm -rf /'], ['nope'], []):
            with self.assertRaises(ValueError):
                hostd.classify(cfg, 'zipper-0', 'site.restart', args)
        with self.assertRaises(ValueError):       # another zipper's site
            hostd.classify(cfg, 'zipper-1', 'site.deploy', ['shop'])
        with self.assertRaises(ValueError):       # lines must be a number
            hostd.classify(cfg, 'zipper-0', 'site.logs', ['shop', '5; id'])

    def test_previews_are_loopback_on_preview_ports_for_allowed_zippers(self):
        cfg = dict(self.cfg, zippers={'zipper-0': {'tiers': ['read', 'routine'], 'previews': True},
                                      'zipper-1': {'tiers': ['read', 'routine']}})
        tier, argv, _ = hostd.classify(cfg, 'zipper-0', 'preview.on', ['8802', '8002'])
        self.assertEqual(tier, 'routine')
        self.assertEqual(argv, ['tailscale', 'serve', '--bg', '--https=8802', 'http://127.0.0.1:8002'])
        self.assertEqual(hostd.classify(cfg, 'zipper-0', 'preview.off', ['8802'])[2], 'preview.off 8802')
        self.assertEqual(hostd.classify(cfg, 'zipper-0', 'preview.list', [])[0], 'read')
        for verb, args in (('preview.on', ['8443', '8900']), ('preview.on', ['9443', '80']),
                           ('preview.on', ['8802', '22']), ('preview.on', ['8802', '1.2.3.4:80']),
                           ('preview.on', ['8802']), ('preview.off', ['8443']), ('preview.on', [])):
            with self.assertRaises(ValueError):
                hostd.classify(cfg, 'zipper-0', verb, args)
        with self.assertRaises(ValueError):       # not allowed previews
            hostd.classify(cfg, 'zipper-1', 'preview.on', ['8802', '8002'])

    def test_previews_run_through_handle(self):
        from unittest import mock
        cfg = dict(self.cfg, zippers={'zipper-0': {'tiers': ['read', 'routine'], 'previews': True},
                                      'zipper-1': {'tiers': ['read', 'routine']}})
        st = hostd.State(cfg)
        ran = []
        with mock.patch.object(hostd, '_execute', lambda what: ran.append(what) or {'ok': True, 'output': ''}), \
                mock.patch.object(hostd, 'announce', lambda *a, **k: None), \
                mock.patch.object(hostd, 'log', lambda *a, **k: None):
            for verb, args in (('preview.on', ['8802', '8002']), ('preview.off', ['8802']),
                               ('preview.list', [])):
                res = hostd.handle(st, 'zipper-0', {'verb': verb, 'args': args})
                self.assertIsInstance(res, dict)
                self.assertTrue(res['ok'], res)
            self.assertEqual(ran[0], ['tailscale', 'serve', '--bg', '--https=8802', 'http://127.0.0.1:8002'])
            self.assertEqual(len(ran), 3)
            res = hostd.handle(st, 'zipper-1', {'verb': 'preview.on', 'args': ['8802', '8002']})
            self.assertFalse(res['ok'])
            self.assertEqual(len(ran), 3)

    def test_routine_commands_match_exactly(self):
        cfg = dict(self.cfg, routine_commands=['systemctl restart zipper-bridge'])
        self.assertEqual(hostd.classify(cfg, 'zipper-0', 'run',
                                        ['systemctl', 'restart', 'zipper-bridge'])[0], 'routine')
        self.assertEqual(hostd.classify(cfg, 'zipper-0', 'run',
                                        ['systemctl restart zipper-bridge; rm -rf /x'])[0], 'advanced')


class HostWindow(unittest.TestCase):
    secret = base64.b32encode(b'D' * 20).decode()

    def setUp(self):
        hostd.LOG = os.path.join(TMP, 'hostd.log')
        self.st = hostd.State(dict(hostd.DEFAULT_CONFIG, totp_secret=self.secret, window_minutes=15,
                                   zippers={'zipper-0': {'tiers': ['advanced']},
                                            'zipper-1': {'tiers': ['advanced']}}))

    def ask(self, zid='zipper-0', why='check the box', cmd='true'):
        return hostd.handle(self.st, zid, {'verb': 'run', 'args': [cmd], 'why': why})

    def test_run_needs_a_reason(self):
        self.assertIn('--why', self.ask(why='')['error'])
        self.assertEqual(self.st.pending, {})

    def test_an_approval_opens_a_window_for_that_zipper_only(self):
        rid = self.ask()['pending']
        res = hostd._approve(self.st, 'zipper-0', [str(rid), hostd.totp(self.secret)[0]])
        self.assertTrue(res['ok'])
        self.assertGreater(self.st.window_left('zipper-0'), 14 * 60)
        now = self.ask(cmd='echo inside')
        self.assertTrue(now['ok'])
        self.assertNotIn('pending', now)
        self.assertIn('inside', now['output'])
        self.assertIn('pending', self.ask(zid='zipper-1'))

    def test_the_window_closes(self):
        self.st.windows['zipper-0'] = time.time() - 1
        self.assertIn('pending', self.ask())

    def test_no_window_when_turned_off(self):
        self.st.cfg['window_minutes'] = 0
        rid = self.ask()['pending']
        hostd._approve(self.st, 'zipper-0', [str(rid), hostd.totp(self.secret)[0]])
        self.assertEqual(self.st.window_left('zipper-0'), 0)
        self.assertIn('pending', self.ask())


class HostTaps(unittest.TestCase):
    """Approving a held request with a reaction (scoops/host/hostd_taps.py)."""
    secret = base64.b32encode(b'E' * 20).decode()
    ME, BOT = '111111111111111111', '222222222222222222'

    def setUp(self):
        hostd.LOG = os.path.join(TMP, 'hostd.log')
        self.st = hostd.State(dict(hostd.DEFAULT_CONFIG, totp_secret=self.secret, window_minutes=15,
                                   webhook='https://example.invalid/hook',
                                   taps={'token': 't', 'approvers': [self.ME]},
                                   zippers={'zipper-0': {'tiers': ['advanced']},
                                            'zipper-1': {'tiers': ['advanced']}}))
        self.posts = []
        patches = [mock.patch.object(hostd, 'announce', side_effect=self.post),
                   mock.patch.object(hostd_taps, 'add_buttons')]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def post(self, cfg, text):
        self.posts.append(text)
        return {'id': '9%d' % len(self.posts), 'channel_id': '5'}

    def ask(self, cmd='true', zid='zipper-0'):
        return hostd.handle(self.st, zid, {'verb': 'run', 'args': [cmd], 'why': 'test'})

    def tick(self, choice):
        with mock.patch.object(hostd_taps, 'decision', return_value=choice):
            hostd_taps.watch(self.st, hostd, hostd.log, sleep=lambda s: None, once=True)

    def settle(self, rid, zid='zipper-0'):
        for _ in range(200):
            res = hostd.handle(self.st, zid, {'verb': 'result', 'args': [str(rid)]})
            if res.get('state') != 'running':
                return res
            time.sleep(0.01)
        return res

    def test_a_tap_runs_it_and_opens_the_window(self):
        res = self.ask('echo tapped')
        self.assertTrue(res['taps'])
        self.assertIn('Tap', self.posts[0])
        self.assertEqual(self.settle(res['pending'])['state'], 'waiting')
        self.tick('yes')
        done = self.settle(res['pending'])
        self.assertEqual(done['state'], 'done')
        self.assertIn('tapped', done['output'])
        self.assertGreater(self.st.window_left('zipper-0'), 14 * 60)

    def test_a_cross_refuses_and_runs_nothing(self):
        flag = os.path.join(TMP, 'tap-flag')
        rid = self.ask('touch %s' % flag)['pending']
        self.tick('no')
        res = self.settle(rid)
        self.assertEqual(res['state'], 'refused')
        self.assertFalse(res['ok'])
        self.assertFalse(os.path.exists(flag))
        self.assertEqual(self.st.window_left('zipper-0'), 0)

    def test_only_the_asking_zipper_sees_the_result(self):
        rid = self.ask()['pending']
        self.assertEqual(self.settle(rid, 'zipper-1')['state'], 'unknown')
        self.tick('yes')
        self.settle(rid)
        self.assertEqual(self.settle(rid, 'zipper-1')['state'], 'unknown')

    def test_a_code_first_means_a_later_tap_does_nothing(self):
        rid = self.ask('echo once')['pending']
        self.assertTrue(hostd._approve(self.st, 'zipper-0', [str(rid), hostd.totp(self.secret)[0]])['ok'])
        self.tick('no')
        self.assertEqual(self.settle(rid)['state'], 'done')

    def test_an_untapped_request_expires(self):
        rid = self.ask()['pending']
        self.st.pending[rid]['at'] -= hostd.PENDING_TTL + 1
        self.tick(None)
        self.assertNotIn(rid, self.st.pending)
        self.assertEqual(self.settle(rid)['state'], 'expired')

    def test_without_taps_it_asks_for_a_code(self):
        self.st.cfg['taps'] = {}
        res = self.ask()
        self.assertFalse(res['taps'])
        self.assertNotIn('Tap', self.posts[0])
        self.assertIn('<code from your app>', self.posts[0])

    def test_only_an_approver_tap_counts(self):
        def api(cfg, method, path):
            if '%E2%9D%8C' in path:
                return [{'id': self.BOT}]
            return [{'id': self.BOT}] + ([{'id': self.ME}] if self.mine else [])
        with mock.patch.object(hostd_taps, '_api', side_effect=api):
            self.mine = False
            self.assertIsNone(hostd_taps.decision(self.st.cfg, '5', '9'))
            self.mine = True
            self.assertEqual(hostd_taps.decision(self.st.cfg, '5', '9'), 'yes')

    def test_setup_reads_the_token_from_a_file(self):
        conf, env = os.path.join(TMP, 'hostd-taps.json'), os.path.join(TMP, 'taps.env')
        with open(conf, 'w') as fh:
            json.dump({'totp_secret': 'X'}, fh)
        with open(env, 'w') as fh:
            fh.write('OTHER=1\nHOSTD_DISCORD_TOKEN="abc.def"\n')
        with mock.patch('sys.stdout'):
            hostd_taps.setup(conf, env, 'HOSTD_DISCORD_TOKEN', self.ME)
        with open(conf) as fh:
            cfg = json.load(fh)
        self.assertEqual(cfg['taps'], {'token': 'abc.def', 'approvers': [self.ME]})
        self.assertEqual(cfg['totp_secret'], 'X')
        self.assertEqual(os.stat(conf).st_mode & 0o777, 0o600)
        with self.assertRaises(SystemExit):
            hostd_taps.setup(conf, env, 'HOSTD_DISCORD_TOKEN', 'abram')


class Schedule(unittest.TestCase):
    JOBS = [('pass', '09:00'), ('pass', '21:00'), ('digest', '19:00')]

    def due(self, now, st, pulls=False, jobs=None):
        return supervise.due(now, st, self.JOBS if jobs is None else jobs, pulls_due=pulls)

    def test_catches_up_once(self):
        now = datetime.datetime(2026, 9, 29, 9, 1)
        self.assertEqual(self.due(now, {}, pulls=True),
                         [('pull --due', 'pull'), ('pass', 'pass@09:00')])
        ran = {'pass@09:00': '2026-09-29T09:00:30'}
        self.assertEqual(self.due(now, ran), [])

    def test_missed_slot_is_skipped(self):
        now = datetime.datetime(2026, 9, 29, 12, 0)
        self.assertEqual(self.due(now, {}), [])

    def test_every_n_minutes(self):
        now = datetime.datetime(2026, 9, 29, 12, 0)
        jobs = [('update', 'every:30')]
        self.assertEqual(self.due(now, {}, jobs=jobs), [('update', 'update')])
        self.assertEqual(self.due(now, {'update': '2026-09-29T11:45:00'}, jobs=jobs), [])
        self.assertEqual(self.due(now, {'update': '2026-09-29T11:15:00'}, jobs=jobs),
                         [('update', 'update')])

    def test_queue_trigger(self):
        now = datetime.datetime(2026, 9, 29, 12, 0)
        jobs = [('pass', '09:00'), ('pass', 'queue:50')]
        due = lambda st, n: supervise.due(now, st, jobs, queue_open=n)
        self.assertEqual(due({}, 49), [])
        self.assertEqual(due({}, 50), [('pass', 'pass@queue')])
        # Any pass in the last two hours holds it: one that could not commit leaves
        # the queue full, and must not be retried every tick.
        self.assertEqual(due({'pass@09:00': '2026-09-29T11:00:00'}, 80), [])
        self.assertEqual(due({'pass@queue': '2026-09-29T10:30:00'}, 80), [])
        self.assertEqual(due({'pass@queue': '2026-09-29T09:59:00'}, 80), [('pass', 'pass@queue')])

    def test_queue_trigger_yields_to_a_due_slot(self):
        now = datetime.datetime(2026, 9, 29, 9, 1)
        jobs = [('pass', '09:00'), ('pass', 'queue:50')]
        self.assertEqual(supervise.due(now, {}, jobs, queue_open=60), [('pass', 'pass@09:00')])

    def test_nothing_to_do_without_due_pulls_or_jobs(self):
        now = datetime.datetime(2026, 9, 29, 12, 0)
        self.assertEqual(self.due(now, {}, jobs=[]), [])


class Settings(unittest.TestCase):
    def setUp(self):
        if os.path.exists(settings.PATH):
            os.remove(settings.PATH)

    def test_defaults_and_env(self):
        settings.put('ports.web', 9100)
        settings.put('scoops.hours.sheet', 'abc')
        settings.put('scoops.github.orgs', ['one', 'two'])
        env = settings.env()
        self.assertEqual(env['ZIPPER_URL'], 'http://127.0.0.1:9100')
        self.assertEqual(env['ZIPPER_SHEET_ID'], 'abc')
        self.assertEqual(env['ZIPPER_GH_ORGS'], 'one,two')
        self.assertEqual(settings.get('ports.bot'), 4200)

    def test_check_flags_mistakes(self):
        settings.save({'ports': {'web': 'eighty'}, 'colour': 'blue', 'scoops': {'slak': {}}})
        probs = ' '.join(settings.check())
        for word in ('ports.web', 'colour', 'scoops.slak'):
            self.assertIn(word, probs)

    def test_old_layout_is_translated(self):
        settings.save({'inputs': {'github': {'enabled': True, 'user': 'sam'}},
                       'peers': {'zipper-1': 'http://z1:8898'}, 'host': {'socket': '/s'},
                       'code': {'repo': 'a/b', 'auto_update': False},
                       'schedule': {'fetch_minutes': 30, 'pass': ['08:00'], 'digest': '18:00'}})
        self.assertTrue(settings.get('scoops.github.enabled'))
        self.assertEqual(settings.get('scoops.github.user'), 'sam')
        self.assertEqual(settings.get('scoops.peers.zippers'), {'zipper-1': 'http://z1:8898'})
        self.assertEqual(settings.get('scoops.passes.times'), ['08:00'])
        self.assertIs(settings.get('scoops.upstream.auto_update'), False)
        self.assertEqual(settings.get('code.repo'), 'a/b')
        self.assertIn('old layout', ' '.join(settings.check()))
        settings.migrate(os.path.join(TMP, 'no-such-env'))
        self.assertEqual(settings.check(), [])
        self.assertNotIn('inputs', settings.raw())
        self.assertEqual(settings.get('scoops.github.user'), 'sam')

    def test_an_old_files_vault_key_still_locates_the_vault(self):
        settings.save({'vault': '/some/old/vault'})
        saved = os.environ.pop('ZIPPER_VAULT')
        try:
            settings.apply()
            self.assertEqual(os.environ.get('ZIPPER_VAULT'), '/some/old/vault')
        finally:
            os.environ['ZIPPER_VAULT'] = saved
        settings.save({})

    def test_environment_outranks_settings(self):
        settings.put('owner', 'Settings')
        os.environ['ZIPPER_OWNER'] = 'Env'
        try:
            settings.apply()
            self.assertEqual(os.environ['ZIPPER_OWNER'], 'Env')
        finally:
            del os.environ['ZIPPER_OWNER']


class Scoops(unittest.TestCase):
    def setUp(self):
        if os.path.exists(settings.PATH):
            os.remove(settings.PATH)

    def test_every_manifest_is_valid_and_every_scoop_imports(self):
        ms = scoops.manifests()
        self.assertIn('dashboard', ms)
        for name, m in ms.items():
            for key in ('name', 'title', 'about', 'defaults', 'secrets', 'env'):
                self.assertIn(key, m, '%s: %s' % (name, key))
            self.assertEqual(m['name'], name)
            mod = scoops.load(name)
            self.assertEqual(mod.name, name)
            for var, key in m['env'].items():
                self.assertIn(key, m['defaults'], '%s: env %s -> %s' % (name, var, key))

    def test_only_the_dashboard_and_code_updates_are_on_by_default(self):
        # Code updates too: every zipper must hear about merged changes, or a fix
        # one zipper lands never reaches the others.
        self.assertEqual(scoops.names(), ['dashboard', 'upstream'])

    def test_enable_and_disable(self):
        cmd = scoops.cmd_scoop

        class A:
            action, name = 'enable', 'github'
        cmd(A)
        self.assertTrue(scoops.is_enabled('github'))
        self.assertIn('github', scoops.names())
        A.action = 'disable'
        cmd(A)
        self.assertFalse(scoops.is_enabled('github'))
        A.name = 'dashboard'
        cmd(A)
        A.name = 'upstream'
        cmd(A)
        self.assertEqual(scoops.names(), [])

    def test_a_disabled_scoop_is_absent(self):
        self.assertIsNone(scoops.get('github'))
        self.assertIn('scoop enable github', scoops.require('github'))

    def test_the_digest_needs_discord(self):
        class A:
            action, name = 'enable', 'digest'
        self.assertEqual(scoops.cmd_scoop(A), 1)            # refused: discord is off
        self.assertFalse(scoops.is_enabled('digest'))
        A.name = 'discord'
        scoops.cmd_scoop(A)
        A.name = 'digest'
        self.assertEqual(scoops.cmd_scoop(A), 0)
        self.assertTrue(scoops.is_enabled('digest'))
        A.action, A.name = 'disable', 'discord'
        scoops.cmd_scoop(A)
        self.assertFalse(scoops.is_enabled('digest'))         # off with it

    def test_a_zipper_that_had_discord_keeps_it(self):
        self.assertFalse(scoops.is_enabled('discord'))
        settings.put('discord.channel', '123')
        self.assertTrue(scoops.is_enabled('discord'))
        settings.put('scoops.discord.enabled', False)
        self.assertFalse(scoops.is_enabled('discord'))

    def test_nothing_is_sent_with_discord_off(self):
        from zipper import chat
        self.assertIn('scoop is off', chat.discord_send('hello')['error'])
        self.assertEqual(chat.discord_history(), [])


class Relay(unittest.TestCase):
    def test_without_the_dashboard_only_the_relay_answers(self):
        from zipper.web import http
        http.SRV['dashboard'] = False
        try:
            self.assertFalse(http._relay_only_refuses('POST', '/discord'))
            self.assertFalse(http._relay_only_refuses('POST', '/api/inputs/canvas'))
            self.assertFalse(http._relay_only_refuses('POST', '/api/msg'))
            self.assertTrue(http._relay_only_refuses('GET', '/'))
            self.assertTrue(http._relay_only_refuses('POST', '/api/session'))
        finally:
            http.SRV['dashboard'] = True
        self.assertFalse(http._relay_only_refuses('GET', '/'))


class InitVault(unittest.TestCase):
    def test_init_substitutes_and_refuses_twice(self):
        path = os.path.join(TMP, 'v1')
        setup.init_vault(path, owner='Sam', zid='zipper-9')
        with open(os.path.join(path, 'CLAUDE.md'), encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn("Sam's vault", text)
        self.assertIn('zipper-9', text)
        self.assertNotIn('{{', text)
        with self.assertRaises(RuntimeError):
            setup.init_vault(path)

    def test_a_vault_is_git_claude_md_settings_and_its_cards(self):
        path = os.path.join(TMP, 'v3')
        setup.init_vault(path)
        self.assertEqual(sorted(os.listdir(path)),
                         ['.git', '.gitignore', 'CLAUDE.md', 'Dashboard', 'settings.json'])

    def test_starter_is_optional_extra(self):
        path = os.path.join(TMP, 'v4')
        setup.init_vault(path, starter=True)
        for rel in ('CLAUDE.md', 'Tasks/Main.md', 'Meta/Schema.md', 'Projects'):
            self.assertTrue(os.path.exists(os.path.join(path, rel)), rel)

    def test_engine_output_is_not_notes(self):
        path = os.path.join(TMP, 'v2')
        os.makedirs(os.path.join(path, 'Meta'))
        os.makedirs(os.path.join(path, 'Inbox'))
        open(os.path.join(path, 'Meta', 'Status.md'), 'w').close()
        self.assertFalse(setup._has_notes(path))
        open(os.path.join(path, 'Meta', 'Mine.md'), 'w').close()
        self.assertTrue(setup._has_notes(path))


class Fanout(unittest.TestCase):
    """A project's numbers change; every undated note linking it gets listed."""
    def setUp(self):
        from zipper import core, fanout
        self.core, self.fanout = core, fanout
        self.v = tempfile.mkdtemp(dir=TMP)
        self.old, core.VAULT = core.VAULT, self.v
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 't'); self.git('config', 'user.email', 't@t')
        self.write('Projects/Shop.md', 'type: project\nstatus: active\nrevenue_to_date: 100', 'Body.')
        self.write('Areas/Money.md', 'type: area\nstatus: active',
                   'The [[Shop]] has made ~$100.\nUnrelated line.\nSee [[Shop|the shop]].')
        self.write('Log/2026-01-01.md', 'type: log\nstatus: past', 'Worked on [[Shop]].')
        self.write('Tasks/Main.md', 'type: tasks\nstatus: living', '- [ ] Sell [project:: [[Shop]]]')
        self.git('add', '-A'); self.git('commit', '-q', '-m', 'init')

    def tearDown(self):
        self.core.VAULT = self.old
        os.environ.pop(self.fanout.OK_ENV, None)

    def git(self, *a):
        return subprocess.run(['git', '-C', self.v] + list(a), capture_output=True, text=True)

    def write(self, rel, fm, body):
        path = os.path.join(self.v, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('---\n%s\n---\n\n%s\n' % (fm, body))

    def test_lists_undated_mentions_and_blocks(self):
        import io
        self.write('Projects/Shop.md', 'type: project\nstatus: active\nrevenue_to_date: 1720', 'Body.')
        self.git('add', '-A')
        out = io.StringIO()
        self.assertEqual(self.fanout.check(staged=True, out=out), self.fanout.BLOCKED)
        text = out.getvalue()
        self.assertIn('revenue_to_date 100 -> 1720', text)
        self.assertIn('Areas/Money.md:6', text)
        self.assertIn('Areas/Money.md:8', text)
        self.assertNotIn('Unrelated', text)
        self.assertNotIn('Log/', text)
        self.assertNotIn('Tasks/', text)
        os.environ[self.fanout.OK_ENV] = '1'
        self.assertEqual(self.fanout.check(staged=True, out=io.StringIO()), 0)

    def test_body_edits_and_new_notes_pass(self):
        import io
        self.write('Projects/Shop.md', 'type: project\nstatus: active\nrevenue_to_date: 100', 'New body.')
        self.write('Projects/New.md', 'type: project\nstatus: active', '[[Shop]]')
        self.git('add', '-A')
        self.assertEqual(self.fanout.check(staged=True, out=io.StringIO()), 0)

    def test_hook_blocks_git_commit_until_acknowledged(self):
        self.assertTrue(self.fanout.install_hook(self.v))
        self.write('Projects/Shop.md', 'type: project\nstatus: dormant\nrevenue_to_date: 100', 'Body.')
        self.git('add', '-A')
        r = self.git('commit', '-q', '-m', 'x')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('status active -> dormant', r.stderr)
        env = dict(os.environ, **{self.fanout.OK_ENV: '1'})
        r = subprocess.run(['git', '-C', self.v, 'commit', '-q', '-m', 'x'],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_hook_someone_wrote_is_left_alone(self):
        path = os.path.join(self.v, '.git', 'hooks', 'pre-commit')
        with open(path, 'w') as fh:
            fh.write('#!/bin/sh\nexit 0\n')
        self.assertFalse(self.fanout.install_hook(self.v))
        self.assertEqual(open(path).read(), '#!/bin/sh\nexit 0\n')


class Backup(unittest.TestCase):
    def git(self, path, *args, **env):
        return subprocess.run(['git', '-C', path] + list(args), capture_output=True, text=True,
                              env=dict(os.environ, **env)).stdout.strip()

    def use(self, vault):
        old = backup.VAULT
        backup.VAULT = vault
        self.addCleanup(setattr, backup, 'VAULT', old)

    def test_init_with_backup_pushes(self):
        vault, bare = os.path.join(TMP, 'b1'), os.path.join(TMP, 'b1.git')
        setup.init_vault(vault, owner='Sam', backup=bare)
        self.assertEqual(self.git(vault, 'remote', 'get-url', 'origin'), bare)
        self.assertEqual(self.git(bare, 'log', '-1', '--format=%s', 'main'), 'A new vault')
        self.use(vault)
        self.assertEqual(backup.flags(), [])

    def test_no_remote_is_flagged(self):
        vault = os.path.join(TMP, 'b2')
        setup.init_vault(vault)
        self.use(vault)
        self.assertIn('no backup remote', ' '.join(backup.flags()))

    def test_push_catches_up_and_stale_is_flagged(self):
        vault, bare = os.path.join(TMP, 'b3'), os.path.join(TMP, 'b3.git')
        setup.init_vault(vault, backup=bare)
        self.use(vault)
        with open(os.path.join(vault, 'Note.md'), 'w') as fh:
            fh.write('---\ntype: topic\nstatus: active\n---\nsomething\n')
        old = '2026-01-01T00:00:00'
        self.git(vault, 'add', 'Note.md')
        self.git(vault, 'commit', '-qm', 'old work', GIT_COMMITTER_DATE=old, GIT_AUTHOR_DATE=old)
        self.assertIn('1 commit(s) behind', ' '.join(backup.flags()))
        self.assertEqual(backup.push(), '')
        self.assertEqual(backup.flags(), [])
        self.assertEqual(self.git(bare, 'log', '-1', '--format=%s', 'main'), 'old work')


class Setup(unittest.TestCase):
    def test_every_scoop_has_a_setup_section_and_the_guide_has_them_all(self):
        g = setup.guide({'{{HOME}}': '/h', '{{ID}}': 'z', '{{CODE}}': '/c', '{{OWNER}}': 'Sam'})
        left = setup.remaining(g)
        for name in scoops.manifests():
            self.assertIn(name, left)
        self.assertEqual(left[:3], ['about', 'notes', 'discord'])
        self.assertEqual(left[-1:], ['finish'])
        self.assertNotIn('{{', g)

    def test_sections_come_out_one_at_a_time_then_the_guide(self):
        g = setup.guide({}) + '# the rules\n'
        with self.assertRaises(RuntimeError):
            setup.done(g)                        # not while sections remain
        for name in setup.remaining(g):
            g = setup.done(g, name)
        self.assertEqual(setup.remaining(g), [])
        self.assertEqual(setup.done(g), '# the rules\n')
        with self.assertRaises(RuntimeError):
            setup.done(g, 'discord')

    def test_init_home_makes_a_whole_zipper(self):
        home = os.path.join(TMP, 'home1')
        setup.init_home(home, owner='Sam', zid='zipper-9')
        for rel in ('vault/CLAUDE.md', 'vault/settings.json', 'vault/Dashboard/setup.md',
                    'config/.env', 'backup/vault.git/HEAD', 'compose.yml', 'zipper'):
            self.assertTrue(os.path.exists(os.path.join(home, rel)), rel)
        self.assertEqual(oct(os.stat(os.path.join(home, 'config/.env')).st_mode & 0o777), '0o600')
        self.assertTrue(os.access(os.path.join(home, 'zipper'), os.X_OK))
        with open(os.path.join(home, 'vault/CLAUDE.md'), encoding='utf-8') as fh:
            self.assertIn('<!-- setup:discord -->', fh.read())
        with open(os.path.join(home, 'vault/settings.json'), encoding='utf-8') as fh:
            cfg = json.load(fh)
        self.assertEqual(cfg['id'], 'zipper-9')
        self.assertTrue(cfg['scoops']['backup']['enabled'])
        with self.assertRaises(RuntimeError):
            setup.init_home(home)

    def test_the_guide_asks_about_the_notes_and_tells_scoops_from_claude_plugins(self):
        home = os.path.join(TMP, 'home-guide')
        setup.init_home(home, owner='Sam', zid='zipper-7')
        with open(os.path.join(home, 'vault/CLAUDE.md'), encoding='utf-8') as fh:
            text = fh.read()
        self.assertEqual(setup.remaining(text)[:2], ['about', 'notes'])
        self.assertIn("not *Claude Code's* plugins", text)
        with open(os.path.join(home, 'vault/settings.json'), encoding='utf-8') as fh:
            self.assertTrue(json.load(fh).get('timezone'))

    def test_init_publishes_the_dashboard_with_a_password(self):
        home = os.path.join(TMP, 'home-dash')
        setup.init_home(home, zid='zipper-6', addr='100.64.0.9', port=8905, cred='zipper:pw')
        with open(os.path.join(home, 'compose.yml'), encoding='utf-8') as fh:
            self.assertIn('"100.64.0.9:8905:8899"', fh.read())
        with open(os.path.join(home, 'config', '.env'), encoding='utf-8') as fh:
            env = fh.read()
        self.assertIn('ZIPPER_TERM_CRED=zipper:pw', env)
        self.assertIn('ZIPPER_DASHBOARD_URL=http://100.64.0.9:8905', env)

    def test_over_ssh_without_tailscale_init_makes_nothing(self):
        from zipper import install
        home = os.path.join(TMP, 'home-ssh')
        saved = install.remote, install.tailnet_address
        install.remote, install.tailnet_address = (lambda: True), (lambda: '')
        try:
            class A:
                path, owner, id, starter = home, 'Sam', 'zipper-4', False
                vault_only = local = no_start = False
                address = None
            self.assertEqual(setup.cmd_init(A), 1)
        finally:
            install.remote, install.tailnet_address = saved
        self.assertFalse(os.path.exists(home))

    def test_a_zipper_is_named_after_its_folder(self):
        self.assertEqual(setup.default_id('/opt/zippers/zipper-1'), 'zipper-1')
        self.assertEqual(setup.default_id('~/Quinn Z'), 'quinn-z')

    def test_secret_links_go_through_the_dashboard_in_a_container(self):
        from zipper import secret
        self.assertEqual(secret.dashboard_url(), '')
        setup.env_set('ZIPPER_DASHBOARD_URL', 'http://100.64.0.9:8905/')
        os.environ['ZIPPER_NGINX'] = '1'
        try:
            self.assertEqual(secret.dashboard_url(), 'http://100.64.0.9:8905')
        finally:
            del os.environ['ZIPPER_NGINX']

    def test_free_port_skips_a_taken_one(self):
        import socket
        from zipper import install
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        s.listen()
        taken = s.getsockname()[1]
        try:
            self.assertNotEqual(install.free_port('127.0.0.1', taken), taken)
        finally:
            s.close()

    def test_starter_never_overwrites(self):
        vault = os.path.join(TMP, 'starter-vault')
        os.makedirs(os.path.join(vault, 'Tasks'))
        with open(os.path.join(vault, 'Tasks', 'Main.md'), 'w', encoding='utf-8') as fh:
            fh.write('mine\n')
        added = setup.add_starter(vault)
        self.assertIn('Projects/', added)
        self.assertNotIn(os.path.join('Tasks', 'Main.md'), added)
        with open(os.path.join(vault, 'Tasks', 'Main.md'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'mine\n')
        self.assertEqual(setup.add_starter(vault), [])

    def test_compose_carries_the_hosts_timezone(self):
        home = os.path.join(TMP, 'home-tz')
        old = os.environ.get('TZ')
        os.environ['TZ'] = 'America/Phoenix'
        try:
            setup.init_home(home, zid='zipper-8')
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
        with open(os.path.join(home, 'compose.yml'), encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn('TZ: America/Phoenix', text)
        self.assertNotIn('{{', text)


class Secret(unittest.TestCase):
    def test_the_page_saves_once_and_closes(self):
        import threading, urllib.request, urllib.parse
        from zipper import secret
        port, token = secret._free_port('127.0.0.1'), 'tok'
        t = threading.Thread(target=secret.serve,
                             args=('UNIT_SECRET', '127.0.0.1', port, token, 20), daemon=True)
        t.start()
        time.sleep(0.3)
        base = 'http://127.0.0.1:%d/' % port
        with self.assertRaises(Exception):
            urllib.request.urlopen(base + 'wrong', timeout=5)
        body = urllib.parse.urlencode({'value': 's3cret'}).encode()
        with urllib.request.urlopen(base + token, data=body, timeout=5) as r:
            self.assertIn(b'Saved', r.read())
        t.join(5)
        self.assertFalse(t.is_alive())
        from zipper import core
        self.assertEqual(core._env_file().get('UNIT_SECRET'), 's3cret')

    def test_names_are_checked(self):
        from zipper import secret
        self.assertTrue(secret.valid_name('DISCORD_TOKEN'))
        for bad in ('bad name', '1ABC', 'a;rm', ''):
            self.assertFalse(secret.valid_name(bad))


class QueueRows(unittest.TestCase):
    def test_every_system_has_a_label(self):
        for s in runqueue.SYSTEM_ORDER:
            self.assertIn(s, runqueue.SYSTEM_LABEL)

    def test_peer_message_row(self):
        rows = peers.events({}, {'m1': ['2026-09-29T20:29', 'zipper-a', 'hello\nthere']})
        self.assertEqual(rows[0]['system'], 'zipper')
        self.assertEqual(rows[0]['who'], 'zipper-a')
        self.assertNotIn('\n', rows[0]['text'])

    def test_upstream_parse_skips_own_merges(self):
        raw = ('a\x1f2026-10-21T10:00:00Z\x1fAbram\x1fMerge pull request #60 from 4b3c/zipper-0/x'
               '\x1fMine\n\x1e\n'
               'b\x1f2026-10-21T11:00:00Z\x1fAbram\x1fMerge pull request #61 from 4b3c/zipper-1/y'
               '\x1fTheirs\nmore body\n\x1e\n'
               'c\x1f2026-10-21T12:00:00Z\x1fdev\x1fdirect commit\x1f\x1e\n')
        got = upstream.parse(raw, 'zipper-0')
        self.assertNotIn('a', got)
        self.assertEqual(got['b'], ['2026-10-21T11:00', 'zipper-1', 'Theirs', '61'])
        self.assertEqual(got['c'][1:3], ['dev', 'direct commit'])

    def test_upstream_reports_what_update_already_fetched(self):
        # `zipper update` fetched (and took) the change before this pull looked, so
        # before == after; the row must still come, once, and the watermark move.
        real = upstream.SEEN
        upstream.SEEN = os.path.join(TMP, 'upstream.json')
        try:
            snap = {'origin': 'f' * 40,
                    'new': {'b' * 40: ['2026-10-21T11:00', 'zipper-1', 'Theirs', '61']}}
            rows = upstream.events(snap, snap)
            self.assertEqual(len(rows), 1)
            self.assertIn('#61', rows[0]['text'])
            self.assertIn('zipper update', rows[0]['text'])
            self.assertEqual(upstream._seen(), 'f' * 40)
            self.assertEqual(upstream.events({}, {}), [])
        finally:
            upstream.SEEN = real

    def test_commit_ticks_only_its_own_brief(self):
        # The GEO email: a row that arrived after the pass's brief, or a commit
        # from a conversation that never pulled one, must not get ticked.
        from zipper.web import feed
        real = runqueue.PASS_DIR, feed.FEED_JSON
        runqueue.PASS_DIR = os.path.join(TMP, 'passes')
        feed.FEED_JSON = os.path.join(TMP, 'feed.json')
        try:
            rows = [{'key': k, 'text': k} for k in ('seen1', 'seen2', 'late')]
            json.dump({'rows': rows}, open(feed.FEED_JSON, 'w'))
            os.environ['ZIPPER_PASS'] = 'pass-a'
            runqueue.record_pass(rows[:2])
            os.environ['ZIPPER_PASS'] = 'pass-b'
            self.assertIsNone(runqueue.take_pass())          # never pulled: ticks nothing
            os.environ['ZIPPER_PASS'] = 'pass-a'
            keys = runqueue.take_pass()
            self.assertEqual(sorted(keys), ['seen1', 'seen2'])
            feed.feed_load()
            self.assertEqual(feed.feed_mark_keys(keys)['marked'], 2)
            left = [r['key'] for r in json.load(open(feed.FEED_JSON))['rows'] if not r.get('done')]
            self.assertEqual(left, ['late'])
            runqueue.end_pass()
            self.assertIsNone(runqueue.take_pass())          # one brief, one commit
        finally:
            os.environ.pop('ZIPPER_PASS', None)
            runqueue.PASS_DIR, feed.FEED_JSON = real

    def test_upstream_on_by_default(self):
        self.assertTrue(scoops.manifests()['upstream'].get('default_on'))


class CommandLine(unittest.TestCase):
    """The CLI end to end on a fresh vault, in a child with the same empty env."""

    def run_zipper(self, *args):
        return subprocess.run([sys.executable, '-m', 'zipper'] + list(args), cwd=ROOT,
                              capture_output=True, text=True, env=dict(os.environ))

    def test_init_lint_status(self):
        vault = os.environ['ZIPPER_VAULT']
        if not os.path.exists(os.path.join(vault, 'CLAUDE.md')):
            r = self.run_zipper('init', '--vault-only', vault)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for cmd in (['lint'], ['status'], ['agenda'], ['views'], ['settings', 'check']):
            r = self.run_zipper(*cmd)
            self.assertEqual(r.returncode, 0, '%s: %s' % (cmd, r.stdout + r.stderr))


class StatusMessage(unittest.TestCase):
    """bot/status.py and zipper/turnstatus.py: the "still working" message."""

    def setUp(self):
        import asyncio
        # bot/__init__ reads these at import. Placeholders: nothing here logs in.
        os.environ.setdefault('DISCORD_TOKEN', 'placeholder')
        os.environ.setdefault('DISCORD_CHANNEL_ID', '1')
        from bot import status
        from zipper import turnstatus
        self.asyncio, self.status, self.turnstatus = asyncio, status, turnstatus
        self.saved = (status.PATH, status.resolve_thread, turnstatus.activity,
                      turnstatus.api_error, type(status.client).__dict__.get('user'))
        status.PATH = os.path.join(TMP, 'discord-status-%s.json' % self.id().rsplit('.', 1)[-1])
        self.log, self.posted_after = [], []
        test = self

        class Msg:
            def __init__(self, mid):
                self.id = mid
            async def edit(self, content):
                test.log.append(('edit', self.id, content))
            async def delete(self):
                test.log.append(('delete', self.id))

        class Author:
            pass
        self.me = Author()

        class Thread:
            async def send(self, content, silent=False):
                test.log.append(('send', content))
                return Msg(len(test.log))
            def get_partial_message(self, mid):
                return Msg(mid)
            async def history(self, after=None, limit=50):
                for a in test.posted_after:
                    yield type('M', (), {'author': a})()

        async def resolve(tid):
            return Thread()
        status.resolve_thread = resolve
        status._ensure_loop = lambda: None
        status.GRACE = 0
        self.running = (True, 'running zipper lint')
        turnstatus.activity = lambda tid, slot: self.running
        self.refused = ''
        turnstatus.api_error = lambda tid: self.refused
        type(status.client).user = property(lambda c: test.me)
        self.saved_meters = status.meters
        status.meters = lambda tid, slot='turn': 'Session 44% · Context 404k' if slot == 'turn' else 'Session 44%'

    def tearDown(self):
        self.status.meters = self.saved_meters
        (self.status.PATH, self.status.resolve_thread, self.turnstatus.activity,
         self.turnstatus.api_error, user) = self.saved
        type(self.status.client).user = user

    def run_(self, coro):
        return self.asyncio.run(coro)

    def test_lifecycle_running_then_answered(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.assertTrue(self.log[0][1].startswith('[Working] Started '))
        self.run_(s.tick())
        self.assertEqual(self.log[-1][0], 'edit')
        self.assertRegex(self.log[-1][2], r'^\[Working\] Ran for \d+s · Last edited: \d\d:\d\d · '
                                          r'Session 44% · Context 404k · running zipper lint$')
        self.run_(s.stop(5, 'turn'))
        self.assertEqual(self.log[-1][:2], ('edit', 1))         # stays, as a divider
        self.assertRegex(self.log[-1][2], r'^\[Done\] Ran for \d+s \(\d\d:\d\d → \d\d:\d\d\) · Session 44% · Context 404k$')
        self.assertEqual(s._load(), {})

    def test_an_undelivered_message_leaves_no_status(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.run_(s.stop(5, 'turn', s.UNDELIVERED))
        self.assertEqual(self.log[-1][:2], ('delete', 1))       # nothing ran: no "[Done]"
        self.assertFalse(any('[Done]' in str(e) for e in self.log))
        self.assertEqual(s._load(), {})

    def test_follow_up_reuses_the_message(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.run_(s.start(5, 'turn'))
        self.assertEqual([e[0] for e in self.log], ['send', 'edit'])
        self.assertIn('your follow-up is next', self.log[-1][2])

    def test_dead_turn_says_so(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.running = (False, '')
        self.run_(s.tick())
        self.assertEqual(self.log[-1][0], 'edit')
        self.assertIn('[Stopped without answering]', self.log[-1][2])
        self.assertEqual(s._load(), {})

    def test_missed_close_after_an_answer_closes(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.running = (False, '')
        self.posted_after = [self.me]
        self.run_(s.tick())
        self.assertEqual(self.log[-1][0], 'edit')
        self.assertIn('[Done]', self.log[-1][2])

    def test_review_is_its_own_slot(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.run_(s.start(5, 'review', 'Tester on PR #7, round 1 of 3'))
        self.assertEqual([e[0] for e in self.log], ['send', 'send'])
        self.assertIn('[Testing] Tester on PR #7', self.log[-1][1])
        self.run_(s.stop(5, 'turn'))
        self.assertEqual(list(s._load()), ['5:review'])
        self.run_(s.stop(5, 'review', 'approved, merged'))
        self.assertTrue(self.log[-1][2].startswith('[Tested] Tester on PR #7, round 1 of 3 · approved, merged · Ran for '))

    def test_a_failed_close_is_retried(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        real = s._settle
        async def fails(row, text):
            return False
        s._settle = fails
        try:
            self.assertFalse(self.run_(s.stop(5, 'turn'))['settled'])
        finally:
            s._settle = real
        kept = [r for r in s._load().values() if r.get('done')]
        self.assertEqual(len(kept), 1)
        self.assertNotIn('5:turn', s._load())      # the slot is free at once
        self.run_(s.tick())                         # the bot is back: it closes now
        self.assertEqual(self.log[-1][:2], ('edit', 1))
        self.assertIn('[Done]', self.log[-1][2])
        self.assertEqual(s._load(), {})

    def test_a_new_turn_after_a_failed_close_gets_its_own_status(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        real = s._settle
        async def fails(row, text):
            return False
        s._settle = fails
        try:
            self.run_(s.stop(5, 'turn'))
        finally:
            s._settle = real
        self.run_(s.start(5, 'turn'))
        self.assertEqual([e[0] for e in self.log], ['send', 'send'])
        self.assertNotIn('follow-up', self.log[-1][1])
        self.run_(s.tick())                         # old one closed, new one kept
        closes = [e for e in self.log if e[:2] == ('edit', 1)]
        self.assertTrue(closes and '[Done]' in closes[-1][2])
        self.assertEqual([k for k in s._load()], ['5:turn'])

    def test_an_unreachable_thread_is_dropped(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        async def gone(tid):
            return None
        s.resolve_thread = gone
        self.assertTrue(self.run_(s.stop(5, 'turn'))['settled'])
        self.assertEqual(s._load(), {})

    def test_a_new_status_gets_a_grace_round(self):
        s = self.status
        s.GRACE = 30
        self.run_(s.start(5, 'turn'))
        self.running = (False, '')
        self.run_(s.tick())
        self.assertEqual([e[0] for e in self.log], ['send'])     # untouched
        self.assertIn('5:turn', s._load())

    def test_refused_turn_says_why(self):
        s = self.status
        self.run_(s.start(5, 'turn'))
        self.running = (False, '')
        self.refused = "You've hit your session limit · resets 12am (America/Phoenix)"
        self.run_(s.tick())
        self.assertTrue(self.log[-1][2].startswith('[Refused] You\'ve hit your session limit · resets 12am'))
        self.assertNotIn('ask what happened', self.log[-1][2])

    def test_review_progress_separates_label_and_duration(self):
        row = {'slot': 'review', 'started': 0, 'label': 'Tester on PR #54, round 1 of 3'}
        line = self.status.progress(row, 'reading diff', 'Session 55%')
        self.assertRegex(line, r'^\[Testing\] Tester on PR #54, round 1 of 3 · Ran for \S+ \S+ · '
                               r'Last edited: \d\d:\d\d · Session 55% · reading diff$')
        line = self.status.progress({'slot': 'review', 'started': 0}, '', '')
        self.assertTrue(line.startswith('[Testing] Testing the change · Ran for '))

    def test_exact_durations(self):
        d = self.status._dur
        self.assertEqual(d(1000, now=1048), '48s')
        self.assertEqual(d(1000, now=1108), '1m 48s')
        self.assertEqual(d(1000, now=1000 + 3600 + 125), '1h 02m')

    def test_meters_leave_out_what_they_cannot_read(self):
        from unittest import mock
        from zipper import convstate, usage
        m = self.saved_meters
        with mock.patch.object(usage, 'read', return_value={'meters': [{'key': 'session', 'pct': 43.6}]}), \
                mock.patch.object(convstate, 'context_tokens', return_value=404324):
            self.assertEqual(m('5'), 'Session 44% · Context 404k')
            self.assertEqual(m('5', 'review'), 'Session 44%')
        with mock.patch.object(usage, 'read', side_effect=OSError), \
                mock.patch.object(convstate, 'context_tokens', return_value=0):
            self.assertEqual(m('5'), '')

    def test_api_error_reads_the_final_row_only(self):
        from zipper import convhead
        ts = self.turnstatus
        api_error = self.saved[3]
        path = os.path.join(TMP, 'refused.jsonl')
        real = ts.load, convhead.transcript
        ts.load = lambda: {'7': {'session_id': 'sid'}}
        convhead.transcript = lambda sid: path
        err = {'type': 'assistant', 'isApiErrorMessage': True, 'apiErrorStatus': 429,
               'message': {'content': [{'type': 'text', 'text': 'Limit hit'}]}}
        def write(*rows):
            with open(path, 'w') as fh:
                fh.write('\n'.join(json.dumps(r) for r in rows) + '\n')
        try:
            write({'type': 'user', 'message': {'content': 'hi'}}, err, {'type': 'last-prompt'})
            self.assertEqual(api_error('7'), 'Limit hit')
            write(err, {'type': 'user', 'message': {'content': 'again'}})
            self.assertEqual(api_error('7'), '')          # a later prompt: not why it died
            write({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'ok'}]}})
            self.assertEqual(api_error('7'), '')
            self.assertEqual(api_error('8'), '')          # no conversation
        finally:
            ts.load, convhead.transcript = real

    def test_doing_reads_the_last_tool_call(self):
        ts = self.turnstatus
        self.assertEqual(ts.describe({'name': 'Bash', 'input': {'description': 'Run lint',
                                                                'command': 'zipper lint'}}),
                         'running Run lint')
        self.assertEqual(ts.describe({'name': 'Edit', 'input': {'file_path': '/a/b/review.py'}}),
                         'editing review.py')
        self.assertTrue(len(ts.describe({'name': 'Bash', 'input': {'command': 'x' * 300}}))
                        <= len('running ') + ts.DOING_MAX)


class Gmail(unittest.TestCase):
    """scoops/gmail: metadata into rows, a baseline first, bodies only on demand."""

    def setUp(self):
        from scoops import gmail
        self.g = gmail
        self.saved = gmail.STATE
        gmail.STATE = os.path.join(TMP, 'gmail-%s.json' % self.id().rsplit('.', 1)[-1])

    def tearDown(self):
        self.g.STATE = self.saved

    def msg(self, mid, frm='Jane Roe <jane@example.edu>', subj='Lab  meeting\nmoved',
            labels=('INBOX', 'CATEGORY_PERSONAL'), ms=1790000000000):
        return {'id': mid, 'threadId': 't' + mid, 'labelIds': list(labels), 'internalDate': str(ms),
                'payload': {'headers': [{'name': 'From', 'value': frm},
                                        {'name': 'To', 'value': 'Me <me@example.edu>'},
                                        {'name': 'Subject', 'value': subj}]}}

    def test_shape_and_row(self):
        m = self.g.shape(self.msg('a1'))
        self.assertEqual((m['from'], m['from_addr'], m['subject']),
                         ('Jane Roe', 'jane@example.edu', 'Lab meeting moved'))
        r = self.g.row('a1', m)
        self.assertEqual((r['system'], r['action'], r['who']), ('gmail', 'add', 'Jane Roe'))
        self.assertIn('"Lab meeting moved"', r['text'])
        self.assertTrue(r['text'].endswith('#a1'))
        self.assertNotIn('[personal]', r['text'])

    def test_sent_and_category(self):
        sent = self.g.row('b2', self.g.shape(self.msg('b2', labels=('SENT',))))
        self.assertTrue(sent['text'].startswith('mail sent   to Me'))
        promo = self.g.row('c3', self.g.shape(self.msg('c3', labels=('INBOX', 'CATEGORY_PROMOTIONS'))))
        self.assertIn('[promotions]', promo['text'])

    def test_first_pull_is_a_baseline(self):
        self.assertIsNone(self.g.snapshot())
        self.assertEqual(self.g.events(None, frozenset({'x'})), [])
        state = {'messages': {'old': dict(self.g.shape(self.msg('old')), baseline=True),
                              'new': dict(self.g.shape(self.msg('new', ms=1790000060000)),
                                          baseline=False)}}
        self.g._save(state)
        rows = self.g.events(frozenset(), self.g.snapshot())
        self.assertEqual([r['text'][-4:] for r in rows], ['#new'])

    def test_body_text_prefers_plain_and_strips_html(self):
        import base64
        enc = lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip('=')
        both = {'parts': [{'mimeType': 'text/plain', 'body': {'data': enc('plain words')}},
                          {'mimeType': 'text/html', 'body': {'data': enc('<b>rich</b>')}}]}
        self.assertEqual(self.g._text(both), 'plain words')
        rich = {'mimeType': 'text/html',
                'body': {'data': enc('<style>x{}</style><p>Hi &amp; bye</p><br>next')}}
        self.assertEqual(self.g._text(rich), 'Hi & bye\n\nnext')


class ForwardWakeup(unittest.TestCase):
    """A turn opened by a background task is routed like the prompt before it."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'forward_reply', os.path.join(ROOT, 'hooks', 'forward_reply.py'))
        self.hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.hook)

    def _turn(self, rows):
        path = os.path.join(TMP, 'wakeup.jsonl')
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(r) + '\n' for r in rows)
        return self.hook.read_turn(path)

    @staticmethod
    def _asst(text, uuid):
        return {'type': 'assistant', 'uuid': uuid,
                'message': {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': text}]}}

    def test_wakeup_keeps_the_prompt_that_started_the_work(self):
        note = '<task-notification>\n<task-id>b1</task-id>\n</task-notification>'
        last, reply, uuid, closed, users = self._turn([
            {'type': 'user', 'message': {'content': 'remind me in 5 min'}},
            self._asst('Set.', 'a1'),
            {'type': 'user', 'origin': {'kind': 'task-notification'},
             'message': {'content': note}},
            self._asst('Five minutes are up.', 'a2'),
        ])
        self.assertEqual(users, ['remind me in 5 min'])
        self.assertEqual((reply, uuid, closed), ('Five minutes are up.', 'a2', True))

    def test_wakeup_without_origin_is_still_a_wakeup(self):
        note = '<task-notification>\n<task-id>b1</task-id>\n</task-notification>'
        _, reply, _, _, users = self._turn([
            {'type': 'user', 'message': {'content': 'run the build'}},
            self._asst('Started.', 'a1'),
            {'type': 'user', 'message': {'content': [{'type': 'text', 'text': note}]}},
            self._asst('Build passed.', 'a2'),
        ])
        self.assertEqual((users, reply), (['run the build'], 'Build passed.'))

    def test_a_real_prompt_still_starts_a_new_turn(self):
        _, reply, _, _, users = self._turn([
            {'type': 'user', 'message': {'content': 'first'}},
            self._asst('one', 'a1'),
            {'type': 'user', 'message': {'content': 'second'}},
            self._asst('two', 'a2'),
        ])
        self.assertEqual((users, reply), (['second'], 'two'))


class Later(unittest.TestCase):
    """`zipper later`: the wait happens outside Claude, the wake is a delivery."""

    def setUp(self):
        from zipper import later
        self.later = later

    def test_durations(self):
        p = self.later.parse_delay
        self.assertEqual([p('90s'), p('5m'), p('1h30m'), p('2h'), p('10')],
                         [90, 300, 5400, 7200, 600])
        for bad in ('', 'soon', '5x', '5m later'):
            with self.assertRaises(ValueError):
                p(bad)

    def test_message_says_nobody_typed_it(self):
        job = {'set_at': '2026-11-09T21:30:00', 'note': 'check the build', 'after': 'make'}
        m = self.later.message(job, {'code': 2, 'secs': 61, 'out': 'error: boom'})
        self.assertIn('Not a new message from the operator', m)
        self.assertIn('check the build', m)
        self.assertIn('exit code 2', m)
        self.assertIn('error: boom', m)

    def test_runner_delivers_to_the_job_thread(self):
        from unittest import mock
        from zipper import conversations
        job = {'id': 'testjob1', 'thread': '123', 'note': 'n', 'after': 'echo hi',
               'delay': None, 'cwd': TMP, 'set_at': '2026-11-09T21:30:00',
               'state': 'waiting', 'pid': None}
        self.later._save(job)
        from zipper import convhead
        done = {'ok': True, 'echoed': True, 'turn_ok': True}
        with mock.patch.object(conversations, 'note_delivery') as nd, \
             mock.patch.object(convhead, 'deliver', return_value=done) as d:
            self.assertEqual(self.later.run('testjob1'), 0)
        tid, text = d.call_args[0]
        self.assertEqual(tid, '123')
        self.assertIn('hi', text)
        # The runner exits after this call, so it must wait for the turn itself.
        self.assertEqual(d.call_args[1].get('wait'), 'turn')
        self.assertEqual(nd.call_args[0], ('123', text, 'later'))   # its own door: a wakeup's turn may settle
        self.assertEqual(self.later._load('testjob1')['state'], 'delivered')

    def test_unfinished_turn_is_not_delivered(self):
        from unittest import mock
        from zipper import conversations, convhead
        job = {'id': 'testjob2', 'thread': '124', 'note': 'n', 'after': None,
               'delay': 0, 'due': '2026-01-01T00:00:00', 'cwd': TMP,
               'set_at': '2026-11-09T21:30:00', 'state': 'waiting', 'pid': None}
        self.later._save(job)
        from zipper import chat, turnstatus
        half = {'ok': False, 'echoed': True, 'error': 'acknowledged but the turn did not complete'}
        with mock.patch.object(conversations, 'note_delivery'), \
             mock.patch.object(convhead, 'deliver', return_value=dict(half)), \
             mock.patch.object(turnstatus, 'api_error', return_value=None), \
             mock.patch.object(chat, 'discord_send') as send:
            self.assertEqual(self.later.run('testjob2'), 1)
        self.assertEqual(self.later._load('testjob2')['state'], 'failed')
        self.assertIn('did not run', send.call_args[0][0])        # said, not silent

        # An echoed refusal -- the usage limit -- is named in the thread, once.
        self.later._save(dict(job, id='testjob3', state='waiting'))
        with mock.patch.object(conversations, 'note_delivery'), \
             mock.patch.object(convhead, 'deliver', return_value=dict(half)), \
             mock.patch.object(turnstatus, 'api_error', return_value="You've hit your limit"), \
             mock.patch.object(chat, 'discord_status'), \
             mock.patch.object(chat, 'discord_send') as send:
            self.assertEqual(self.later.run('testjob3'), 1)
        self.assertEqual(send.call_count, 1)
        self.assertIn('[Out of usage]', send.call_args[0][0])

    def test_refused_outside_discord(self):
        import argparse
        os.environ.pop('ZIPPER_DISCORD_THREAD', None)
        a = argparse.Namespace(list=False, delay='5m', note='x', after=None)
        self.assertEqual(self.later.cmd_later(a), 1)
        os.environ['ZIPPER_DISCORD_THREAD'] = '125'
        try:
            a = argparse.Namespace(list=False, delay='5m', note=None, after=None)
            self.assertEqual(self.later.cmd_later(a), 1)     # no note
        finally:
            del os.environ['ZIPPER_DISCORD_THREAD']


if __name__ == '__main__':
    unittest.main()


class GoogleLoopbackTest(unittest.TestCase):
    """A zipper with no dashboard signs in to Google through a Desktop client's
    loopback address, finished by pasting where the browser landed (zipper/google.py)."""

    def setUp(self):
        from zipper import google
        self.g = google
        for k in ('ZIPPER_EXT_BASE', 'ZIPPER_SHEET_ID'):
            os.environ.pop(k, None)
        if os.path.exists(os.environ['ZIPPER_ENV_FILE']):
            os.remove(os.environ['ZIPPER_ENV_FILE'])

    def tearDown(self):
        for k in ('ZIPPER_EXT_BASE', 'ZIPPER_SHEET_ID'):
            os.environ.pop(k, None)

    def test_no_dashboard_means_loopback(self):
        self.assertEqual(self.g.redirect_uri(), 'http://localhost')
        os.environ['ZIPPER_EXT_BASE'] = 'https://box.example/'
        self.assertEqual(self.g.redirect_uri(), 'https://box.example/oauth/google/callback')
        self.assertFalse(self.g.loopback())

    def test_the_code_comes_out_of_what_they_paste(self):
        code = '4/0AeanS0b' + 'Q' * 40
        for pasted in ('http://localhost/?iss=https%%3A%%2F%%2Faccounts.google.com&code=%s'
                       '&scope=email' % code.replace('/', '%2F'),
                       '  localhost/?code=%s  ' % code, code):
            self.assertEqual(self.g.code_from(pasted), code, pasted)
        for bad in ('http://localhost/?scope=x', 'hello', 'http://localhost/?code=;rm'):
            with self.assertRaises(ValueError):
                self.g.code_from(bad)
        with self.assertRaisesRegex(ValueError, 'access_denied'):
            self.g.code_from('http://localhost/?error=access_denied')

    def test_spreadsheets_only_with_a_timesheet(self):
        self.assertFalse(any('spreadsheets' in s for s in self.g.scopes()))
        self.assertTrue(any('gmail.readonly' in s for s in self.g.scopes()))
        os.environ['ZIPPER_SHEET_ID'] = 'abc'
        self.assertTrue(any('spreadsheets' in s for s in self.g.scopes()))


class HostdSharedEnvTest(unittest.TestCase):

    def test_shared_env_never_writes_a_second_line(self):
        out = hostd._shared_env({'ZIPPER_GOOGLE_CLIENT_ID': 'id.apps',
                                 'BAD': 'x\nDISCORD_TOKEN=evil', 'lower': 'y', 'EMPTY': ''})
        self.assertEqual(out, 'ZIPPER_GOOGLE_CLIENT_ID=id.apps\n')


class HostdProvisionMergeTest(unittest.TestCase):

    def test_provision_env_alone_keeps_the_defaults(self):
        path = os.path.join(TMP, 'hostd.json')
        with open(path, 'w') as fh:
            json.dump({'provision': {'env': {'ZIPPER_GOOGLE_CLIENT_ID': 'x'}}}, fh)
        cfg = hostd.load_config(path)
        self.assertEqual(cfg['provision']['max'], hostd.DEFAULT_CONFIG['provision']['max'])
        self.assertEqual(cfg['provision']['env'], {'ZIPPER_GOOGLE_CLIENT_ID': 'x'})
        self.assertEqual(cfg['provision']['dir'], '/opt/zippers')
