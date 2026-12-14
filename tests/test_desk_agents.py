"""The desk's agent blocks: reading `Agent` calls, and finding each one's own transcript.

    python3 -m unittest tests.test_desk_agents -v

Fixture lines only, in a temporary projects directory. Same rule as
tests/test_units.py: the environment is emptied before the package is imported.
"""
import json, os, shutil, sys, tempfile, unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix='zipper-desk-agents-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
VAULT = os.path.join(TMP, 'vault')
os.makedirs(os.path.join(VAULT, 'Inbox'))
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'), ZIPPER_VAULT=VAULT)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zipper import convcore                                         # noqa: E402
from zipper.web import desk, desk_agents                           # noqa: E402

PROJECTS = os.path.join(TMP, 'projects')
SID = '11111111-2222-3333-4444-555555555555'


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def _write(path, rows, tail=b''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as fh:
        for r in rows:
            fh.write(json.dumps(r).encode() + b'\n')
        fh.write(tail)


def _sub(agent_id, prompt, tool_id=None, extra=()):
    d = os.path.join(PROJECTS, '-p', SID, 'subagents')
    _write(os.path.join(d, 'agent-%s.jsonl' % agent_id),
           [{'type': 'user', 'agentId': agent_id, 'message': {'role': 'user', 'content': prompt}}] + list(extra))
    if tool_id:
        with open(os.path.join(d, 'agent-%s.meta.json' % agent_id), 'w') as fh:
            json.dump({'agentType': 'Explore', 'description': 'Look around', 'toolUseId': tool_id}, fh)


class Items(unittest.TestCase):
    def test_agent_call_carries_what_the_block_needs(self):
        row = {'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 'toolu_A', 'name': 'Agent',
             'input': {'description': 'Find it', 'subagent_type': 'Explore', 'prompt': 'Find the thing',
                       'run_in_background': True}}]}}
        it, = desk._items(row)
        self.assertEqual(it['agent'], {'description': 'Find it', 'type': 'Explore', 'background': True,
                                       'phash': desk_agents.phash('Find the thing')})

    def test_handback_call_is_the_report(self):
        row = {'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 'toolu_H', 'name': 'SubagentHandback', 'input': {'message': 'All done.'}}]}}
        self.assertEqual(desk._items(row)[0]['report'], 'All done.')

    def test_results_name_the_agent(self):
        fg = {'type': 'user', 'toolUseResult': {'status': 'completed', 'agentId': 'a1b2',
                                                'handbackReport': {'text': 'The report'}},
              'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_A', 'content': [
                  {'type': 'text', 'text': 'delivered elsewhere\nagentId: a1b2 (use SendMessage)'}]}]}}
        it, = desk._items(fg)
        self.assertEqual((it['agent'], it['report']), ('a1b2', 'The report'))
        self.assertNotIn('async', it)
        bg = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_B',
              'content': 'Async agent launched successfully.\nagentId: a9 (internal ID)'}]}}
        it, = desk._items(bg)
        self.assertEqual((it['agent'], it['async']), ('a9', True))
        plain = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'x', 'content': 'ok'}]}}
        self.assertNotIn('agent', desk._items(plain)[0])

    def test_handback_message_is_not_a_user_message(self):
        body = ('<agent-message from="a1b2">\n[Subagent hand-back] Frame text. The report follows:\n'
                '  # Found\n  \n  It is here.\n</agent-message>')
        it, = desk._items({'type': 'queue-operation', 'operation': 'enqueue', 'content': body})
        self.assertEqual(it, {'kind': 'handback', 'agent': 'a1b2', 'text': '# Found\n\nIt is here.'})
        # A message from another agent that is not a hand-back stays a message.
        other = '<agent-message from="a1b2">\nhello\n</agent-message>'
        it, = desk._items({'type': 'queue-operation', 'operation': 'enqueue', 'content': other})
        self.assertEqual(it['kind'], 'user')

    def test_task_notification(self):
        text = ('<task-notification>\n<task-id>a9</task-id>\n<tool-use-id>toolu_B</tool-use-id>\n'
                '<status>completed</status>\n<summary>Agent "x" finished</summary>\n</task-notification>')
        for row in ({'type': 'queue-operation', 'operation': 'enqueue', 'content': text},
                    {'type': 'user', 'message': {'content': [{'type': 'text', 'text': text}]}}):
            it, = desk._items(row)
            self.assertEqual((it['kind'], it['task_id'], it['tool_use_id'], it['status']),
                             ('notify', 'a9', 'toolu_B', 'completed'))


@mock.patch.object(convcore, 'CLAUDE_PROJECTS', PROJECTS)
class Mapping(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(PROJECTS, ignore_errors=True)
        desk_agents._found.clear()
        self.parent = os.path.join(PROJECTS, '-p', SID + '.jsonl')
        _write(self.parent, [{'type': 'user', 'message': {'content': 'hi'}}])

    def test_meta_names_the_call(self):
        _sub('aaa1', 'one', 'toolu_1')
        _sub('aaa2', 'two', 'toolu_2')
        self.assertTrue(desk_agents.find(self.parent, 'toolu_2').endswith('agent-aaa2.jsonl'))
        self.assertEqual(desk_agents.find(self.parent, 'toolu_3'), '')

    def test_agent_id_wins(self):
        _sub('aaa1', 'one')
        self.assertTrue(desk_agents.find(self.parent, 'toolu_9', 'aaa1').endswith('agent-aaa1.jsonl'))

    def test_prompt_before_the_meta_exists(self):
        _sub('aaa1', 'claimed prompt', 'toolu_other')
        _sub('aaa2', 'my prompt')
        ph = desk_agents.phash('my prompt')
        self.assertTrue(desk_agents.find(self.parent, 'toolu_1', '', ph).endswith('agent-aaa2.jsonl'))
        # One claimed by another call's meta is never taken, even with the same prompt.
        self.assertEqual(desk_agents.find(self.parent, 'toolu_2', '', desk_agents.phash('claimed prompt')), '')

    def test_two_calls_with_one_prompt_wait(self):
        _sub('aaa1', 'same')
        _sub('aaa2', 'same')
        self.assertEqual(desk_agents.find(self.parent, 'toolu_1', '', desk_agents.phash('same')), '')

    def test_ids_cannot_leave_the_directory(self):
        outside = os.path.join(TMP, 'agent-x.jsonl')
        _write(outside, [{'type': 'user', 'message': {'content': 'p'}}])
        self.assertEqual(desk_agents.find(self.parent, 'toolu_1', '../../../agent-x'), '')
        self.assertFalse(desk_agents.agent('../' + SID, 'toolu_1')['ok'])
        self.assertFalse(desk_agents.agent(SID, '../toolu_1')['ok'])

    def test_agent_reads_whole_lines_by_offset(self):
        step = {'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 't1', 'name': 'Read', 'input': {'file_path': '/x'}}]}}
        _sub('aaa1', 'the brief', 'toolu_1', [step])
        p = desk_agents.find(self.parent, 'toolu_1')
        with open(p, 'ab') as fh:
            fh.write(b'{"type": "assistant", "mess')            # still being written
        r = desk_agents.agent(SID, 'toolu_1')
        self.assertTrue(r['found'])
        self.assertEqual((r['agent_id'], r['type'], r['description']), ('aaa1', 'Explore', 'Look around'))
        self.assertEqual([i['kind'] for i in r['items']], ['user', 'tool'])
        again = desk_agents.agent(SID, 'toolu_1', r['offset'])
        self.assertEqual(again['items'], [])
        self.assertEqual(again['offset'], r['offset'])

    def test_not_started_yet(self):
        r = desk_agents.agent(SID, 'toolu_1', -1, '', desk_agents.phash('nothing'))
        self.assertEqual((r['ok'], r['found']), (True, False))


if __name__ == '__main__':
    unittest.main()
