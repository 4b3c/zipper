"""The desk: transcript rendering, presence, and how loudly a reply is mirrored.

    python3 -m unittest tests.test_desk -v

Same rule as tests/test_units.py: the environment is emptied before the package
is imported, and Discord is mocked, so nothing here can post or touch a live vault.
"""
import io, json, os, shutil, sys, tempfile, time, unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix='zipper-desk-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
VAULT = os.path.join(TMP, 'vault')
os.makedirs(os.path.join(VAULT, 'Inbox'))
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'), ZIPPER_VAULT=VAULT)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from zipper import conversations, deskstate, chat                 # noqa: E402
from zipper.web import desk                                        # noqa: E402


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Provenance(unittest.TestCase):
    def test_source_is_recorded_per_delivery(self):
        conversations.note_delivery('t1', 'from the phone')
        conversations.note_delivery('t1', 'from the desk', 'desk')
        self.assertEqual(conversations.delivered_from('t1', 'from the phone'), 'discord')
        self.assertEqual(conversations.delivered_from('t1', 'from the desk'), 'desk')
        self.assertEqual(conversations.delivered_from('t1', 'typed in a pane'), '')
        self.assertTrue(conversations.delivered('t1', 'from the desk'))


class Presence(unittest.TestCase):
    def test_here_then_gone(self):
        deskstate.mark('t2', True)
        self.assertTrue(deskstate.present('t2'))
        self.assertFalse(deskstate.present('t3'))
        deskstate.mark('t2', False)
        self.assertFalse(deskstate.present('t2'))

    def test_silence_is_absence(self):
        deskstate.mark('t4', True)
        with mock.patch.object(deskstate.time, 'time', return_value=time.time() + deskstate.AWAY_AFTER + 1):
            self.assertFalse(deskstate.present('t4'))


class Transcript(unittest.TestCase):
    def test_items_and_offsets(self):
        path = os.path.join(TMP, 'tr.jsonl')
        rows = [
            {'type': 'user', 'message': {'content': 'hello'}},
            {'type': 'user', 'isMeta': True, 'message': {'content': 'skill body'}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'thinking', 'thinking': 'hmm'},
                {'type': 'text', 'text': 'Looking.'},
                {'type': 'tool_use', 'id': 'x1', 'name': 'Bash',
                 'input': {'command': 'ls', 'description': 'List files'}}]}},
            {'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': 'x1', 'content': 'a\nb'}]}},
            {'type': 'queue-operation', 'operation': 'enqueue', 'content': 'and another'},
        ]
        with open(path, 'w') as fh:
            fh.writelines(json.dumps(r) + '\n' for r in rows)
            fh.write('{"type": "assistant", "message": {"content": [{"type": "text", "text": "Do')
        with mock.patch.object(desk, '_path', return_value=path):
            r = desk.log('t5', -1)
            kinds = [i['kind'] for i in r['items']]
            self.assertEqual(kinds, ['user', 'assistant', 'tool', 'result', 'user'])
            self.assertEqual(r['items'][2]['summary'], 'List files')
            self.assertTrue(r['items'][4]['queued'])
            # The half line is not consumed: the next poll starts at it.
            self.assertEqual(desk.log('t5', r['offset'])['items'], [])
            with open(path, 'a') as fh:
                fh.write('ne."}]}}\n')
            more = desk.log('t5', r['offset'])
            self.assertEqual([i['text'] for i in more['items']], ['Done.'])


    def test_scrolling_up_walks_back_to_the_top(self):
        path = os.path.join(TMP, 'long.jsonl')
        with open(path, 'w') as fh:
            for n in range(300):
                fh.write(json.dumps({'type': 'user', 'message': {'content': 'msg %03d ' % n + 'x' * 200}}) + '\n')
        with mock.patch.object(desk, '_path', return_value=path), \
                mock.patch.object(desk, 'TAIL_BYTES', 10_000):
            r = desk.log('t6', -1)
            got = [i['text'][:7] for i in r['items']]
            start = r['start']
            while start > 0:
                e = desk.log('t6', before=start)
                self.assertLess(e['start'], start)
                got = [i['text'][:7] for i in e['items']] + got
                start = e['start']
        self.assertEqual(got, ['msg %03d' % n for n in range(300)])     # every line, once, in order

    def test_a_line_longer_than_a_chunk_still_moves_back(self):
        path = os.path.join(TMP, 'huge.jsonl')
        rows = ['before', 'big ' + 'y' * 50_000, 'after 1', 'after 2']
        with open(path, 'w') as fh:
            for t in rows:
                fh.write(json.dumps({'type': 'user', 'message': {'content': t}}) + '\n')
        with mock.patch.object(desk, '_path', return_value=path), \
                mock.patch.object(desk, 'TAIL_BYTES', 1_000):
            r = desk.log('t7', -1)
            got, start, steps = [i['text'][:6] for i in r['items']], r['start'], 0
            while start > 0:
                e = desk.log('t7', before=start)
                self.assertLess(e['start'], start)
                got = [i['text'][:6] for i in e['items']] + got
                start, steps = e['start'], steps + 1
                self.assertLess(steps, 10)
        self.assertEqual(got, ['before', 'big yy', 'after ', 'after '])

class Hook(unittest.TestCase):
    """hooks/forward_reply.py: silent at the desk, a ping once he has left."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'forward_reply', os.path.join(ROOT, 'hooks', 'forward_reply.py'))
        self.hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.hook)

    def _run(self, tid, prompt, source):
        conversations.touch(tid)
        conversations.note_delivery(tid, prompt, source)
        path = os.path.join(TMP, tid + '.jsonl')
        with open(path, 'w') as fh:
            fh.write(json.dumps({'type': 'user', 'message': {'content': prompt}}) + '\n')
            fh.write(json.dumps({'type': 'assistant', 'uuid': 'u-' + tid, 'message': {
                'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'reply'}]}}) + '\n')
        env = {k: v for k, v in os.environ.items() if k != 'ZIPPER_CONVERSATION'}
        env['ZIPPER_DISCORD_THREAD'] = tid
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(chat, 'discord_send') as send, \
                mock.patch.object(chat, 'discord_status'), \
                mock.patch.object(sys, 'stdin', io.StringIO(json.dumps({'transcript_path': path}))):
            self.hook.main()
        self.assertEqual(send.call_count, 1)
        return send.call_args.kwargs

    def test_phone_turn_notifies_as_before(self):
        kw = self._run('900', 'from the phone', 'discord')
        self.assertEqual((kw['silent'], kw['ping']), (False, False))

    def test_desk_turn_while_present_is_silent(self):
        deskstate.mark('901', True)
        kw = self._run('901', 'from the desk', 'desk')
        self.assertEqual((kw['silent'], kw['ping']), (True, False))

    def test_desk_turn_after_leaving_pings(self):
        deskstate.mark('902', False)
        kw = self._run('902', 'from the desk, then left', 'desk')
        self.assertEqual((kw['silent'], kw['ping']), (False, True))


class Files(unittest.TestCase):
    """zipper/web/files.py: three roots, nothing outside them, keys never served."""

    def setUp(self):
        from zipper.web import files
        self.f = files
        os.makedirs(os.path.join(VAULT, 'Projects', 'Demo'), exist_ok=True)
        with open(os.path.join(VAULT, 'Projects', 'Demo', 'Demo.md'), 'w') as fh:
            fh.write('# Demo\n')
        with open(os.path.join(VAULT, 'deploy.pem'), 'w') as fh:
            fh.write('KEY')
        link = os.path.join(VAULT, 'escape')
        if not os.path.lexists(link):
            os.symlink('/etc', link)

    def test_paths_cannot_leave_their_root(self):
        for rel in ('../..', '../../etc/passwd', 'escape/passwd', '.git/config'):
            with self.assertRaises(ValueError, msg=rel):
                self.f.resolve('vault', rel)
        with self.assertRaises(ValueError):
            self.f.resolve('nowhere', '')

    def test_read_and_list(self):
        r = self.f.read('vault', 'Projects/Demo/Demo.md')
        self.assertEqual((r['kind'], r['text']), ('markdown', '# Demo\n'))
        names = [e['name'] for e in self.f.listing('vault', 'Projects/Demo')['entries']]
        self.assertEqual(names, ['Demo.md'])

    def test_keys_are_listed_but_never_read(self):
        ent = [e for e in self.f.listing('vault')['entries'] if e['name'] == 'deploy.pem'][0]
        self.assertTrue(ent['secret'])
        r = self.f.read('vault', 'deploy.pem')
        self.assertEqual(r['kind'], 'secret')
        self.assertNotIn('text', r)

    def test_wikilinks_and_absolute_paths(self):
        self.assertEqual(self.f.find('Demo'), os.path.join('Projects', 'Demo', 'Demo.md'))
        self.assertEqual(self.f.find('Projects/Demo/Demo'), os.path.join('Projects', 'Demo', 'Demo.md'))
        self.assertIsNone(self.f.find('Nope'))
        self.assertEqual(self.f.where(os.path.join(VAULT, 'Projects')), ('vault', 'Projects'))
        self.assertIsNone(self.f.where('/etc/passwd'))


class Graph(unittest.TestCase):
    """zipper/web/graph.py: links resolve as Obsidian resolves them."""

    def test_links_tags_and_what_is_left_out(self):
        from zipper.web import graph
        base = tempfile.mkdtemp(dir=TMP)
        notes = {
            'Projects/Pantry/Pantry.md': '---\ntags: [project]\n---\nSee [[Revenue|money]] and [[Home#Top]].\n',
            'Projects/Revenue.md': 'Back to [Pantry](Pantry/Pantry.md). #money\n',
            'Home.md': '- [[Pantry]]\n- [[Not Written Yet]]\n![[chart.png]]\n[[Meta/Status]]\n',
            'Lonely.md': '```\n[[Pantry]] in a fence\n```\nand `[[Home]]` inline, #C0BUQ44LAUT-1795476227\n',
            'Meta/Status.md': '---\nview_kind: generated\n---\n[[Pantry]]\n',
            'Inbox/raw.md': '[[Pantry]]\n',
            'chart.png': 'png',
        }
        for rel, text in notes.items():
            os.makedirs(os.path.dirname(os.path.join(base, rel)), exist_ok=True)
            with open(os.path.join(base, rel), 'w') as fh:
                fh.write(text)
        os.symlink('/etc/hostname', os.path.join(base, 'outside.md'))
        g = graph.build(base)
        links = {(l['s'], l['t']) for l in g['links']}
        P, R = 'Projects/Pantry/Pantry.md', 'Projects/Revenue.md'
        self.assertEqual(links, {
            (P, R), (P, 'Home.md'), (P, 'tag:project'),
            (R, P), (R, 'tag:money'),
            ('Home.md', P), ('Home.md', 'ghost:Not Written Yet'), ('Home.md', 'chart.png')})
        kinds = {n['id']: n['kind'] for n in g['nodes']}
        self.assertEqual(kinds['Lonely.md'], 'note')            # an orphan is still a node
        self.assertEqual(kinds['chart.png'], 'file')
        for gone in ('Meta/Status.md', 'Inbox/raw.md', 'outside.md'):
            self.assertNotIn(gone, kinds)


class Topic(unittest.TestCase):
    """A new desk conversation opened in a topic: its channel, its context."""

    def _send(self, tid, text, topic, enabled=True):
        conf = {'pantry': {'channel': '555', 'every': 60}}
        topics = mock.Mock()
        topics.conversation = lambda name, said: 'CONTEXT OF %s\n%s' % (name, said)
        from zipper import scoops
        with mock.patch.object(chat, 'discord_on', return_value=True), \
             mock.patch.object(chat, '_bot', return_value={'ok': True, 'thread_id': 'tt1'}) as bot, \
             mock.patch.object(scoops, 'is_enabled', return_value=enabled), \
             mock.patch.object(scoops, 'load', return_value=topics), \
             mock.patch.object(desk.settings, 'get',
                               side_effect=lambda k, d=None: conf if k == 'scoops.topics.topics' else d), \
             mock.patch.object(desk.threading, 'Thread') as th:
            res = desk.send(tid, text, topic)
        return res, bot, th

    def test_new_conversation_opens_in_the_topics_channel_with_context(self):
        res, bot, th = self._send('', 'what sold today', 'pantry')
        self.assertTrue(res['ok'], res)
        self.assertEqual(bot.call_args.args[1].get('channel_id'), '555')
        _tid, said, body, _mirror = th.call_args.kwargs['args']
        self.assertEqual(said, 'what sold today')            # the mirror is his words
        self.assertIn('CONTEXT OF pantry', body)              # the prompt carries the topic
        self.assertEqual(conversations.load()['tt1'].get('topic'), 'pantry')

    def test_a_repeated_send_joins_the_thread_the_first_opened(self):
        desk._OPENING.clear()
        self.addCleanup(desk._OPENING.clear)
        first, bot, _ = self._send('', 'why so many chats', '')
        again, bot2, th = self._send('', 'why so many  chats\\', '')
        self.assertEqual(first['thread_id'], 'tt1')
        self.assertEqual(again, {'ok': True, 'thread_id': 'tt1', 'dup': True})
        bot2.assert_not_called()                             # no second thread
        th.assert_not_called()                               # and no second turn
        other, bot3, _ = self._send('', 'something else', '')
        bot3.assert_called_once()

    def test_unknown_or_disabled_topic_is_refused(self):
        self.assertFalse(self._send('', 'hi', 'nope')[0]['ok'])
        res, bot, _ = self._send('', 'hi', 'pantry', enabled=False)
        self.assertFalse(res['ok'])
        bot.assert_not_called()


class Attachments(unittest.TestCase):
    def test_upload_and_mirror(self):
        p = desk.upload('../shot one.png', b'PNG')
        self.addCleanup(shutil.rmtree, os.path.dirname(p), True)
        self.assertTrue(p.endswith('/shot_one.png'))
        self.assertNotIn('..', p)
        text = 'look at this\n\n' + desk.ATTACH + p + '\n' + desk.ATTACH + '/etc/passwd'
        words, paths = desk._split_attachments(text)
        self.assertEqual(paths, [p])                       # only files the desk saved
        self.assertIn('/etc/passwd', words)
        with mock.patch.object(chat, 'discord_send') as send:
            desk._mirror('t9', text)
        calls = send.call_args_list
        self.assertTrue(all(c.kwargs.get('silent') for c in calls))
        self.assertEqual([c.kwargs.get('file_path') for c in calls], [None, p])

    def test_empty_and_huge_uploads_refused(self):
        with self.assertRaises(ValueError):
            desk.upload('x.png', b'')
        with self.assertRaises(ValueError):
            desk.upload('x.png', b'0' * (desk.UPLOAD_MAX + 1))


class SentFiles(unittest.TestCase):
    """`discord send --file` names the file so the desk can draw it."""

    def test_a_tmp_file_is_copied_where_files_serves_it(self):
        src = os.path.join(TMP, 'build', 'form.pdf')
        os.makedirs(os.path.dirname(src), exist_ok=True)
        open(src, 'wb').write(b'%PDF')
        shown = chat.desk_copy(src)
        self.addCleanup(shutil.rmtree, os.path.dirname(shown), True)
        self.assertNotEqual(shown, src)
        self.assertEqual(open(shown, 'rb').read(), b'%PDF')
        self.assertEqual(desk.files.where(shown)[0], 'attachments')
        os.remove(src)                                  # the original going away doesn't matter
        self.assertTrue(os.path.isfile(shown))

    def test_a_vault_file_is_named_where_it_lives(self):
        src = os.path.join(VAULT, 'receipt.png')
        open(src, 'wb').write(b'PNG')
        self.assertEqual(chat.desk_copy(src), os.path.realpath(src))
        self.assertEqual(chat.desk_copy(os.path.join(TMP, 'missing.png')), '')

    def test_the_cli_prints_the_mark_even_when_discord_refuses(self):
        src = os.path.join(VAULT, 'big.zip')
        open(src, 'wb').write(b'PK')
        a = mock.Mock(action='send', text='here', file=src, thread='t1')
        out = io.StringIO()
        with mock.patch.object(chat, 'discord_send', return_value={'error': 'Content Too Large'}), \
                mock.patch('sys.stdout', out):
            chat.cmd_discord(a)
        self.assertIn(chat.DESK_MARK + os.path.realpath(src), out.getvalue())

    def test_the_result_becomes_a_file_item(self):
        good = os.path.join(VAULT, 'receipt.png')
        open(good, 'wb').write(b'PNG')
        text = chat.DESK_MARK + good + '\ndiscord: sent with receipt.png (id 1)\n' + chat.DESK_MARK + '/etc/passwd'
        row = {'type': 'user', 'message': {'content': [
            {'type': 'tool_result', 'tool_use_id': 'x1', 'content': text}]}}
        items = desk._items(row)
        self.assertEqual([i['kind'] for i in items], ['result', 'file'])
        self.assertEqual(items[1]['path'], good)            # never a path Files would refuse
        plain = {'type': 'user', 'message': {'content': [
            {'type': 'tool_result', 'tool_use_id': 'x2', 'content': 'ok'}]}}
        self.assertEqual([i['kind'] for i in desk._items(plain)], ['result'])


class Markdown(unittest.TestCase):
    """tabs/common.py md(): no input can produce an attribute it did not intend.

    Runs the page's own renderer under node and parses what it returns. Skipped
    where node is missing (CI has it)."""

    PAYLOADS = [
        "![see https://x/onerror=document.title='PWNED1'//](https://127.0.0.1:1/a.png)",
        "[x](https://a/(https://b/onmouseover=document.title='PWNED2'//)",
        "![[x\" onerror=alert(1) y]] [[a|https://x/\" onclick=alert(1)//]]",
        "![https://a/ [[b]] `c`](rel.png) [`/zipper/x.md`](https://ok/) https://x/\"onload=1",
        "**bold https://x/\"onfocus=1** *it* <img src=x onerror=alert(1)> \u0000 1 \u0000",
        "| a | b |\n|---|---|\n| ![https://q/ onerror=1](https://z/) | [[c]] |",
        "[js](javascript:alert(1)) ![d](data:text/html,x)",
    ]

    def render(self, text, opt=None):
        import shutil as sh, subprocess
        node = sh.which('node')
        if not node:
            self.skipTest('node not installed')
        from zipper.web.tabs import common
        js = common.MD + '\nprocess.stdout.write(md(%s, %s));' % (json.dumps(text), json.dumps(opt or {}))
        return subprocess.run([node, '-e', js], capture_output=True, text=True, check=True).stdout

    def test_no_handler_or_script_url_survives(self):
        from html.parser import HTMLParser
        bad = []

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                for k, v in attrs:
                    if k.startswith('on') or k not in ('src', 'alt', 'href', 'target', 'rel', 'class',
                                                       'data-p', 'data-wiki', 'style'):
                        bad.append((tag, k, v))
                    if k in ('href', 'src') and not (v or '').startswith(('http://', 'https://', '/api/files/raw')):
                        bad.append((tag, k, v))
                if tag in ('script', 'iframe', 'object', 'embed'):
                    bad.append((tag, '', ''))
        for text in self.PAYLOADS:
            for opt in (None, {'root': 'vault', 'base': 'Projects'}):
                out = self.render(text, opt)
                P().feed(out)
                self.assertEqual(bad, [], '%r -> %s' % (text, out))

    def test_ordinary_markdown_still_renders(self):
        out = self.render('See [docs](https://a.b/c) and `zipper/web/desk.py` and [[Pantry|the app]] **now**')
        self.assertIn('<a href="https://a.b/c" target="_blank" rel="noopener">docs</a>', out)
        self.assertIn('<code class="path" data-p="zipper/web/desk.py">', out)
        self.assertIn('<a class="wiki" data-wiki="Pantry">the app</a>', out)
        self.assertIn('<b>now</b>', out)
        wrapped = self.render('one\nparagraph\n\n- a bullet\n  that wraps\n- [ ] task\n  its description')
        self.assertIn('<p>one paragraph</p>', wrapped)
        self.assertIn('<li>a bullet that wraps</li>', wrapped)
        self.assertIn('<div class="sub">its description</div>', wrapped)
        img = self.render('![c](chart.png)', {'root': 'vault', 'base': 'Projects/Demo'})
        self.assertIn('/api/files/raw?root=vault&amp;path=Projects%2FDemo%2Fchart.png', img)


class Blocks(unittest.TestCase):
    """What the desk's blocks are built from: commands, review jobs, tester sessions."""

    def test_bash_items_carry_the_command(self):
        items = desk._items({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 'a', 'name': 'Bash',
             'input': {'command': 'python3 -m unittest tests.test_desk', 'description': 'Run tests'}}]}})
        self.assertEqual(items[0]['cmd'], 'python3 -m unittest tests.test_desk')
        self.assertEqual(items[0]['summary'], 'Run tests')

    def test_tester_session_is_named_and_saved_first(self):
        from zipper import review as rv
        d = tempfile.mkdtemp(dir=TMP)
        job = {'slug': 'x', 'round': 2, 'path': d, 'title': 't', 'purpose': 'p', 'test': '', 'url': 'u', 'pr': 1}
        seen = {}

        def run(argv, **kw):
            with open(os.path.join(d, 'x.json')) as fh:
                seen['job'] = json.load(fh)        # saved before the tester ran
            seen['argv'] = argv
            return mock.Mock(stdout=json.dumps({'result': 'fine\nVERDICT: APPROVE'}), stderr='')
        with mock.patch.object(rv, 'DIR', d), mock.patch.object(rv.subprocess, 'run', run), \
                mock.patch('zipper.convhead._claude', return_value='claude'), \
                mock.patch.object(rv, 'tester_prompt', return_value='brief'):
            v, _ = rv.tester(job)
        sid = seen['job']['testers']['2']
        self.assertEqual(v, 'APPROVE')
        self.assertEqual(seen['job']['stage'], 'tester')
        self.assertEqual(seen['argv'][seen['argv'].index('--session-id') + 1], sid)

    def test_resubmit_keeps_earlier_testers(self):
        from zipper import review as rv
        d = tempfile.mkdtemp(dir=TMP)
        with open(os.path.join(d, 'z.json'), 'w') as fh:
            json.dump({'slug': 'z', 'round': 1, 'state': 'rejected', 'submitted': 0,
                       'testers': {'1': 'sid-r1'}}, fh)
        git = mock.Mock(return_value=mock.Mock(stdout='zipper-0/z\n'))
        with mock.patch.object(rv, 'DIR', d), mock.patch.object(rv.code, '_git', git), \
                mock.patch.object(rv.code, 'propose', return_value=('https://x/pull/7', True)), \
                mock.patch.object(rv.code.ghapp, 'repo_slug', return_value='o/r'), \
                mock.patch.object(rv.subprocess, 'Popen'), \
                mock.patch('zipper.chat.current_conversation', return_value=''):
            job = rv.submit(d, 't', 'p')
        self.assertEqual((job['round'], job['testers']), (2, {'1': 'sid-r1'}))

    def test_review_reads_the_tester_transcript(self):
        from zipper import review as rv, convhead
        d = tempfile.mkdtemp(dir=TMP)
        with open(os.path.join(d, 'y.json'), 'w') as fh:
            json.dump({'slug': 'y', 'round': 2, 'state': 'reviewing', 'stage': 'tester',
                       'title': 'T', 'testers': {'1': 's1', '2': 's2'}}, fh)
        tr = os.path.join(d, 's2.jsonl')
        with open(tr, 'w') as fh:
            fh.write(json.dumps({'type': 'assistant', 'message': {'content': [
                {'type': 'text', 'text': 'VERDICT: APPROVE'}]}}) + '\n')
        with mock.patch.object(rv, 'DIR', d), \
                mock.patch.object(convhead, 'transcript', lambda sid: tr if sid == 's2' else ''):
            cur = desk.review('y')
            old = desk.review('y', '1')
            self.assertEqual(desk.review('../../y')['slug'], 'y')     # a path is cut to its name
        self.assertEqual((cur['state'], cur['stage'], cur['round']), ('reviewing', 'tester', '2'))
        self.assertEqual([i['text'] for i in cur['items']], ['VERDICT: APPROVE'])
        self.assertEqual((old['state'], old['items']), ('superseded', []))
        self.assertFalse(desk.review('nope')['ok'])

    def test_token_files_are_secret_but_notes_are_not(self):
        from zipper.web import files
        for name in ('gh-app-token.json', 'client_secret.json', '.env.local', 'a.pem', 'credentials.txt'):
            self.assertTrue(files._secret(name), name)
        for name in ('Tokens and costs.md', 'Password reset flow.md', 'desk.py'):
            self.assertFalse(files._secret(name), name)


class StatsTest(unittest.TestCase):
    """The empty desk page's status panel (zipper/web/desk_stats.py)."""

    def test_container_states_and_order(self):
        from zipper.web import desk_stats
        rows = desk_stats._parse_ps('web\tUp 2 days\timg\n'
                                    'gifs\tUp 3 hours (unhealthy)\tg\n'
                                    'old\tExited (137) 3 weeks ago\to\n'
                                    'crash\tExited (1) 2 hours ago\tc\n'
                                    'loop\tRestarting (1) 5 seconds ago\tl\n'
                                    'garbage line\n')
        self.assertEqual([(n, s) for n, s, _ in rows],
                         [('crash', 'down'), ('gifs', 'warn'), ('loop', 'warn'),
                          ('web', 'ok'), ('old', 'off')])
        self.assertEqual(rows[-1][2], 'Stopped 3 weeks ago')

    def test_no_host_socket_hides_containers(self):
        from zipper.web import desk_stats
        desk_stats._HOST.update(at=0.0, data=None)
        with mock.patch('zipper.usage.read', return_value={'meters': [
                {'label': 'session', 'pct': 91.0, 'resets': '2099-01-01T00:00:00+00:00'}]}):
            h = desk_stats.html()
        self.assertIn('session', h)
        self.assertIn('class="hot"', h)
        self.assertIn('resets ', h)
        self.assertNotIn('Containers', h)
        self.assertIn('schedule', h)

    def test_host_that_hangs_is_cut_off(self):
        """A daemon that never answers costs the page a timeout, not a hang."""
        import socket, threading
        from scoops.host import call
        path = os.path.join(TMP, 'hang.sock')
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path); srv.listen(1)
        threading.Thread(target=srv.accept, daemon=True).start()
        with mock.patch('zipper.core.cfg', return_value=path):
            t = time.time()
            with self.assertRaises(OSError):
                call('containers', timeout=0.3)
        self.assertLess(time.time() - t, 3)
        srv.close()


class PruneAttachments(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(dir=TMP)
        self.root = os.path.join(self.base, 'attach')
        os.makedirs(self.root)

    def _folder(self, name, age):
        d = os.path.join(self.root, name)
        os.makedirs(d)
        f = os.path.join(d, 'photo.png')
        open(f, 'w').write('x')
        t = time.time() - age
        os.utime(f, (t, t))
        os.utime(d, (t, t))
        return d

    def test_old_removed_fresh_kept_links_not_followed(self):
        old = self._folder('111', desk.ATTACH_MAX_AGE + 3600)
        fresh = self._folder('desk-1-abc', 3600)
        # Something outside the dir, old, reached through a link: never touched.
        outside = os.path.join(self.base, 'outside')
        os.makedirs(outside)
        keep = os.path.join(outside, 'keep.txt')
        open(keep, 'w').write('x')
        t = time.time() - 30 * 86400
        os.utime(keep, (t, t)); os.utime(outside, (t, t))
        os.symlink(outside, os.path.join(self.root, 'link'))
        removed = desk.prune_attachments(self.root)
        self.assertEqual(removed, ['111'])
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(fresh))
        self.assertTrue(os.path.islink(os.path.join(self.root, 'link')))
        self.assertTrue(os.path.exists(keep))
        self.assertTrue(os.path.isdir(self.root))

    def test_one_fresh_file_keeps_the_folder(self):
        d = self._folder('222', desk.ATTACH_MAX_AGE + 3600)
        open(os.path.join(d, 'new.txt'), 'w').write('x')
        self.assertEqual(desk.prune_attachments(self.root), [])

    def test_missing_dir_is_nothing(self):
        self.assertEqual(desk.prune_attachments(os.path.join(self.base, 'gone')), [])


if __name__ == '__main__':
    unittest.main()
