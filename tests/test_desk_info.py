"""The desk's info pane data (zipper/web/desk_info.py): read off a transcript, never kept."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix='zipper-deskinfo-')
os.environ.update(ZIPPER_VAULT=os.path.join(TMP, 'vault'), ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'))
from zipper.web import desk_info          # noqa: E402


def row(**kw):
    return json.dumps(kw) + '\n'


class Info(unittest.TestCase):
    def test_the_window_comes_from_the_model_setting(self):
        self.assertEqual(desk_info.window('claude-opus-5-5[1m]'), 1_000_000)
        self.assertEqual(desk_info.window('claude-opus-5-5'), desk_info.DEFAULT_WINDOW)
        self.assertEqual(desk_info.window(''), desk_info.DEFAULT_WINDOW)

    def test_a_transcript_is_counted_from_the_main_thread_only(self):
        use = {'input_tokens': 5, 'cache_creation_input_tokens': 100, 'cache_read_input_tokens': 1000,
               'output_tokens': 40}
        lines = [
            row(type='user', timestamp='2026-12-26T01:00:00Z', message={'content': 'hello'}),
            # One reply written as two rows, each carrying the reply's usage: counted once.
            row(type='assistant', timestamp='2026-12-26T01:00:05Z',
                message={'id': 'm1', 'model': 'claude-opus-5-5', 'usage': use, 'content': [
                    {'type': 'tool_use', 'name': 'Bash', 'input': {}}]}),
            row(type='assistant', timestamp='2026-12-26T01:00:06Z',
                message={'id': 'm1', 'model': 'claude-opus-5-5', 'usage': use, 'content': [
                    {'type': 'tool_use', 'name': 'Agent', 'input': {}}]}),
            row(type='user', message={'content': [{'type': 'tool_result', 'content': 'ok'}]}),
            row(type='user', isMeta=True, message={'content': 'skill body'}),
            # A subagent's turn: its own context, not this conversation's.
            row(type='assistant', isSidechain=True, message={'model': 'claude-haiku-5-5', 'usage':
                {'input_tokens': 9_000_000, 'output_tokens': 7}, 'content': []}),
            row(type='system', subtype='compact_boundary'),
            row(type='user', timestamp='2026-12-26T02:00:00Z',
                message={'content': [{'type': 'text', 'text': 'again'}]}),
            'not json\n',
        ]
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False) as fh:
            fh.writelines(lines)
        self.addCleanup(os.unlink, fh.name)
        got = desk_info._scan(fh.name)
        self.assertEqual((got['model'], got['context'], got['output']), ('claude-opus-5-5', 1105, 40))
        self.assertEqual((got['messages'], got['tools'], got['agents'], got['compactions']), (2, 2, 1, 1))
        self.assertEqual((got['started'], got['last']), ('2026-12-26T01:00:00Z', '2026-12-26T02:00:00Z'))

    def test_an_unknown_thread_says_so(self):
        self.assertFalse(desk_info.info('no-such-thread-0')['ok'])


if __name__ == '__main__':
    unittest.main()
