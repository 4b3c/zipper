"""The repeated-sentence finder (zipper/dupes.py).

    python3 -m unittest tests.test_dupes -v
"""
import os, shutil, sys, tempfile, unittest

TMP = tempfile.mkdtemp(prefix='zipper-dupes-')
for k in [k for k in os.environ if k.startswith(('ZIPPER_', 'DISCORD_', 'GITHUB_', 'BOT_'))]:
    del os.environ[k]
os.environ.update(ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'),
                  ZIPPER_VAULT=os.path.join(TMP, 'vault'))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zipper import core, dupes   # noqa: E402

FACT = ('The UArizona order paid one thousand six hundred and twenty dollars on the ninth '
        'of November after the Nexus pilot.')
NEAR = ('The UArizona order paid one thousand six hundred and twenty dollars on the ninth '
        'of November, after the Nexus pilot ran.')
INDEX = ('TapTech sold four hundred keychains to one university department through an '
         'inbound request this fall.')


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def note(rel, body):
    p = os.path.join(core.VAULT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w').write('---\ntype: reference\nstatus: living\n---\n' + body)


class Dupes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        note('Projects/A.md', '# A\n\n%s\n\nShort line here.\n' % FACT)
        note('Projects/B.md', '# B\n\nSome context first. %s\n' % NEAR)
        note('Topics/C.md', '# C\n\n- %s\n' % FACT)
        note('Projects/T/T.md', '# T\n\n%s\n\nRelated: [[A]] · [[B]] · [[C]] · [[T]] · [[Home]]\n' % INDEX)
        note('Projects/T/T — Order.md', '# T — Order\n\nPart of [[T]].\n\n%s\n' % INDEX)
        note('Projects/D.md', '# D\n\nRelated: [[A]] · [[B]] · [[C]] · [[T]] · [[Home]]\n')
        note('Events/E.md', '# E\n\n%s\n' % FACT)
        note('resumes/R.md', '# R\n\n%s\n' % FACT)
        os.makedirs(os.path.join(core.VAULT, 'Log'), exist_ok=True)
        open(os.path.join(core.VAULT, 'Log', '2026-12-13.md'), 'w').write(FACT + '\n')
        cls.groups = dupes.find()

    def by_text(self, words):
        return [g for g in self.groups if words in g['text']]

    def test_copied_fact_found_across_three_notes(self):
        g = self.by_text('UArizona')
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]['notes'], ['A', 'B', 'C'])   # B's wording differs slightly
        self.assertFalse(g[0]['allowed'])

    def test_records_and_logs_are_not_counted(self):
        paths = {c['path'] for c in self.by_text('UArizona')[0]['copies']}
        self.assertFalse(any(p.startswith(('Events', 'resumes', 'Log')) for p in paths))

    def test_index_and_its_part_are_allowed(self):
        g = self.by_text('keychains')
        self.assertEqual(len(g), 1)
        self.assertTrue(g[0]['allowed'])

    def test_navigation_and_short_lines_ignored(self):
        self.assertEqual(self.by_text('Related'), [])
        self.assertEqual(self.by_text('Short line'), [])

    def test_report_lists_only_violations(self):
        out = dupes.report(self.groups)
        self.assertIn('3 notes: A · B · C', out)
        self.assertNotIn('T — Order', out)


if __name__ == '__main__':
    unittest.main()
