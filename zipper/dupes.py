"""zipper.dupes

Finds the same sentence written in more than one note. The vault's rule is one
home per fact: a short line in an index plus the full version in its part is
the most a fact should appear. This is a plain text matcher, no model: each
sentence becomes a set of word 5-grams, and two sentences in different notes
match when those sets overlap enough. Paraphrases slip through by design; the
point is to see what exact and near-exact copying there is first.

    zipper dupes                 the groups, most-copied first
    zipper dupes --min-notes 3   only facts copied into three or more notes
    zipper dupes --json          machine-readable

An index and its own part (a part's body opens with "Part of [[Index]].") are
allowed to share a sentence; those groups are marked, not counted.
"""
import json, os, re

from .core import *          # noqa: F401,F403 -- the shared vocabulary
from . import core

# Records of what happened, and machine output: copies there are not drift.
SKIP_TOP = {'Events', 'Metrics', 'Archive'}
SKIP_PREFIX = ('resumes/', 'Tasks/Done')   # resumes/: what was sent, kept as sent
GENERATED = {'Meta/Status.md', 'Meta/Agenda.md', 'Meta/Queue.md', 'Meta/Repos.md'}

SHINGLE = 5          # words per shingle
MIN_WORDS = 8        # shorter sentences are headings and stock phrases
THRESHOLD = 0.6      # Jaccard overlap of shingle sets to call two sentences one

PART_RE = re.compile(r'^Part of \[\[([^\]|#]+)', re.M)
LINK_RE = re.compile(r'\[\[([^\]|]+)\|([^\]]+)\]\]|\[\[([^\]]+)\]\]')
MDLINK_RE = re.compile(r'\[([^\]]+)\]\([^)]+\)')
FIELD_RE = re.compile(r'\[[a-z_]+::[^\]]*\]')
SPLIT_RE = re.compile(r'(?<=[.!?])\s+(?=[A-Z*_"(\[])|\n\s*\n|\n(?=\s*(?:[-*+]|\d+\.)\s)|\n(?=#)')


def _skip(rel):
    rel = rel.replace(os.sep, '/')
    return (rel.split('/', 1)[0] in SKIP_TOP or rel.startswith(SKIP_PREFIX)
            or rel in GENERATED)


def _clean(text):
    """Markdown to plain words: link text kept, targets and inline fields dropped."""
    text = FIELD_RE.sub(' ', text)
    text = LINK_RE.sub(lambda m: m.group(2) or (m.group(3) or '').split('#')[0], text)
    text = MDLINK_RE.sub(r'\1', text)
    return re.sub(r'[*_`>#|]', ' ', text)


def _words(s):
    return re.findall(r"[a-z0-9$%][a-z0-9$%.,'/-]*", s.lower())


def sentences(body):
    """(display text, word list) for every sentence long enough to count."""
    body = re.sub(r'(?ms)^```.*?^```', ' ', body)        # code blocks aren't prose
    out = []
    for raw in SPLIT_RE.split(body):
        raw = raw.strip()
        if not raw or raw.startswith('|'):               # tables
            continue
        if raw.startswith(('Related:', 'Part of [[')):     # navigation, not facts
            continue
        plain = ' '.join(_clean(raw).split())
        plain = re.sub(r'^(?:[-+]\s+(?:\[.\]\s+)?|\d+\.\s+)', '', plain)
        w = [x.strip('.,') for x in _words(plain)]
        w = [x for x in w if x]
        if len(w) >= MIN_WORDS:
            out.append((plain, w))
    return out


def _shingles(words):
    return {' '.join(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def collect(vault=None):
    """Every countable sentence: list of (note title, rel path, text, shingles),
    plus {part title: index title} for the allowed pairs."""
    vault = vault or core.VAULT
    sents, parent = [], {}
    for p in core.iter_notes():
        rel = os.path.relpath(p, vault)
        if _skip(rel):
            continue
        try:
            body = core.read_note(p)[1]
        except (OSError, UnicodeDecodeError):
            continue
        title = core.title_of(p)
        m = PART_RE.search(body[:400])
        if m:
            parent[title] = m.group(1).strip()
        for text, words in sentences(body):
            sh = _shingles(words)
            if sh:
                sents.append((title, rel, text, sh))
    return sents, parent


def find(vault=None, threshold=THRESHOLD):
    """Groups of near-identical sentences spread over two or more notes."""
    sents, parent = collect(vault)
    index = {}
    for i, (_, _, _, sh) in enumerate(sents):
        for s in sh:
            index.setdefault(s, []).append(i)
    # Union-find over sentence pairs that clear the threshold.
    up = list(range(len(sents)))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    seen = set()
    for ids in index.values():
        if len(ids) < 2 or len(ids) > 50:        # >50: a stock phrase, not a fact
            continue
        for a in ids:
            for b in ids:
                if a >= b or (a, b) in seen or sents[a][0] == sents[b][0]:
                    continue
                seen.add((a, b))
                sa, sb = sents[a][3], sents[b][3]
                if len(sa & sb) / len(sa | sb) >= threshold:
                    up[root(a)] = root(b)
    groups = {}
    for i in range(len(sents)):
        groups.setdefault(root(i), []).append(i)
    out = []
    for ids in groups.values():
        notes = sorted({sents[i][0] for i in ids})
        if len(notes) < 2:
            continue
        allowed = len(notes) == 2 and (parent.get(notes[0]) == notes[1]
                                       or parent.get(notes[1]) == notes[0])
        copies = []
        for i in ids:
            t, rel, text, _ = sents[i]
            copies.append({'note': t, 'path': rel, 'text': text})
        out.append({'notes': notes, 'allowed': allowed,
                    'text': max((c['text'] for c in copies), key=len), 'copies': copies})
    out.sort(key=lambda g: (g['allowed'], -len(g['notes']), g['notes']))
    return out


def report(groups, min_notes=2):
    shown = [g for g in groups if len(g['notes']) >= min_notes]
    bad = [g for g in shown if not g['allowed']]
    L = ['%d sentence(s) repeated across notes: %d in three or more notes, %d in two '
         'unrelated notes, %d shared by an index and its own part (allowed).'
         % (len(shown), sum(1 for g in bad if len(g['notes']) > 2),
            sum(1 for g in bad if len(g['notes']) == 2), len(shown) - len(bad)), '']
    for g in bad:
        L.append('## %d notes: %s' % (len(g['notes']), ' · '.join(g['notes'])))
        L.append('   "%s"' % (g['text'][:220] + ('…' if len(g['text']) > 220 else '')))
        for c in g['copies']:
            L.append('   - %s' % c['path'])
        L.append('')
    return '\n'.join(L)


def cmd_dupes(a):
    groups = find(threshold=a.threshold)
    if a.json:
        print(json.dumps([g for g in groups if len(g['notes']) >= a.min_notes], indent=1))
    else:
        print(report(groups, a.min_notes))
