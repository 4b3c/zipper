"""No module defines the same top-level function or class twice.

    python3 -m unittest tests.test_redefined -v

The later definition silently wins. #160 added a second `_deliver` to
zipper/web/desk.py; the handover's two-argument call then hit the new one, raised
in its thread, and every desk message was dropped without an error on the page.
"""
import ast, collections, glob, os, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Redefined(unittest.TestCase):
    def test_no_shadowed_top_level_defs(self):
        bad = []
        for d in ('zipper', 'scoops'):
            for f in sorted(glob.glob(os.path.join(ROOT, d, '**', '*.py'), recursive=True)):
                with open(f, encoding='utf-8') as fh:
                    tree = ast.parse(fh.read(), f)
                names = collections.Counter(
                    n.name for n in tree.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
                bad += ['%s: %s' % (os.path.relpath(f, ROOT), k) for k, v in names.items() if v > 1]
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
