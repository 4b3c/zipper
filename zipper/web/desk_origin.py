"""Who wrote a prompt, when it was not him.

Every turn starts with a user message, but many are written by zipper itself: a
scheduled pass, a topic run or check, a peer zipper's report routed to a topic, a
`zipper later` wakeup, a review verdict, the note put before his message after he
stops a turn. On the desk those are blocks with a
one-line title, collapsed, so the chat shows his words as his and nothing else.

They are recognised by the fixed first line each sender writes, not by the
delivery record (`convcore.note_delivery`), because that record is pruned after
hours and a transcript is read for as long as it exists. A sender that changes
its first line must change its pattern here; `tests/test_desk_origin.py` builds
each prompt from the sender's own template so a drift fails there.
"""
import re

# (origin, pattern on the start of the prompt, title). The title may use the
# pattern's named groups.
KINDS = (
    ('later', re.compile(r'\[zipper later\][^\n]*\n(?:Note: (?P<note>[^\n]*))?'), 'Wakeup: {note}'),
    ('review', re.compile(r'\[review\] (?P<line>[^\n]*)'), 'Review: {line}'),
    ('pass', re.compile(r'This is a scheduled bookkeeping pass'), 'Scheduled pass'),
    ('topic-run', re.compile(r'This is a scheduled run of the topic "(?P<name>[^"]*)"'), 'Scheduled run of {name}'),
    ('topic-check', re.compile(r'## The scheduled check of the topic "(?P<name>[^"]*)"'), 'Scheduled check of {name}'),
    ('peer', re.compile(r'## A message for the topic "(?P<name>[^"]*)"[\s\S]*?\n- (?P<sender>[^,\n]+),'),
     'Message from {sender} for {name}'),
    ('stopped', re.compile(r'\[The operator stopped your previous turn'), 'You stopped the previous turn'),
    ('topic-chat', re.compile(r'The owner opened this conversation in the channel of the topic "(?P<name>[^"]*)"'),
     'Context for {name}'),
)

# A topic conversation's first prompt is the topic's context, then what he typed.
THEIR_MESSAGE = '\n## Their message\n'
# The note `stopturn` puts before his next message after he stops a turn.
STOPPED_END = 'Their message:]'


def origin(text):
    """{origin, title, said} for a machine-written prompt, else None.

    `said` is his own words inside it (a topic conversation's opening message),
    to be drawn as his message after the block; '' when there are none.
    """
    s = (text or '').lstrip()
    for kind, pat, title in KINDS:
        m = pat.match(s)
        if not m:
            continue
        groups = {k: (v or '').strip() for k, v in m.groupdict().items()}
        t = title.format(**groups).strip()
        if t.endswith(':'):
            t = t[:-1]
        said = ''
        if kind == 'topic-chat' and THEIR_MESSAGE in s:
            said = s.split(THEIR_MESSAGE, 1)[1].strip()
        elif kind == 'stopped' and STOPPED_END in s:
            said = s.split(STOPPED_END, 1)[1].strip()
        if len(t) > 140:
            t = t[:139].rstrip() + '…'
        return {'origin': kind, 'title': t, 'said': said}
    return None
