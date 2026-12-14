"""desk_origin: each machine-written prompt, built from its sender's own template,
is recognised as zipper's, and his own words never are."""
import os, sys, tempfile, unittest

TMP = tempfile.mkdtemp(prefix='zipper-desk-origin-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
VAULT = os.path.join(TMP, 'vault')
os.makedirs(os.path.join(VAULT, 'Inbox'))
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'), ZIPPER_VAULT=VAULT)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zipper import later, scheduled                                  # noqa: E402
from zipper.web import desk_origin                                   # noqa: E402
from scoops import topics                                            # noqa: E402


class Fill(dict):
    """Any template's placeholders: the topic name where asked, 1 elsewhere."""
    def __missing__(self, key):
        return 1


def fill(template, **kw):
    return template % Fill(name='rocks2wifi', sender='studio', at='2026-12-13T10:00', **kw)


class Origin(unittest.TestCase):
    def test_scheduled_pass(self):
        o = desk_origin.origin(fill(scheduled.PROMPT))
        self.assertEqual((o['origin'], o['title'], o['said']), ('pass', 'Scheduled pass', ''))

    def test_topic_run_check_and_peer(self):
        self.assertEqual(desk_origin.origin(fill(topics.PROMPT))['title'], 'Scheduled run of rocks2wifi')
        self.assertEqual(desk_origin.origin(fill(topics.CHECK))['title'], 'Scheduled check of rocks2wifi')
        o = desk_origin.origin(fill(topics.ROUTED, text='render 3 done'))
        self.assertEqual((o['origin'], o['title']), ('peer', 'Message from studio for rocks2wifi'))

    def test_topic_conversation_keeps_his_words(self):
        text = fill(topics.CONVERSATION, text='how is rendering going')
        o = desk_origin.origin(text)
        self.assertEqual(o['origin'], 'topic-chat')
        self.assertEqual(o['title'], 'Context for rocks2wifi')
        self.assertEqual(o['said'], 'how is rendering going')

    def test_later_wakeup(self):
        job = {'set_at': '2026-12-13T20:15:11', 'note': 'Title backfill finished: check the log'}
        o = desk_origin.origin(later.message(job))
        self.assertEqual(o['origin'], 'later')
        self.assertEqual(o['title'], 'Wakeup: Title backfill finished: check the log')

    def test_stop_note_keeps_his_words(self):
        from zipper import stopturn
        o = desk_origin.origin(stopturn.NOTE + 'do the other thing')
        self.assertEqual((o['origin'], o['said']), ('stopped', 'do the other thing'))

    def test_review_verdict(self):
        o = desk_origin.origin('[review] APPROVED, merged and live: X (PR #1, round 1 of 3)\n\nTester:\nok')
        self.assertEqual((o['origin'], o['title']), ('review', 'Review: APPROVED, merged and live: X (PR #1, round 1 of 3)'))

    def test_long_title_is_clipped(self):
        o = desk_origin.origin(later.message({'set_at': 'x', 'note': 'n' * 400}))
        self.assertLessEqual(len(o['title']), 140)

    def test_his_words_are_his(self):
        for text in ('what else isnt a block yet?', 'This is a test', '## Notes\nmine',
                     'attached file saved here: /tmp/zipper-discord-files/1/a.png'):
            self.assertIsNone(desk_origin.origin(text), text)


if __name__ == '__main__':
    unittest.main()
