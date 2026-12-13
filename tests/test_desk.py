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


if __name__ == '__main__':
    unittest.main()
