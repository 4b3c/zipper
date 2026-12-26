"""The Dashboard tab: the date and the rows of cards. Drawn by `home.py`.

The cards update themselves (`live.py`) only while this tab is in front; coming
back to it checks for news at once rather than at the next ten-second poll.
`?day=` picks the day the schedule draws, as it always has.
"""
import re
import urllib.parse

HOOKS = r"""
TAB.hooks.dashboard = {show(){ if (window.zipperPoll) zipperPoll(); }};
"""

TITLE = 'Zipper'


def _day(query):
    day = (urllib.parse.parse_qs(query or '').get('day') or [''])[0]
    return day if re.match(r'^\d{4}-\d{2}-\d{2}$', day) else None


def render(query=''):
    from .. import home
    css, body, js = home.parts(_day(query))
    return css, body, js + HOOKS
