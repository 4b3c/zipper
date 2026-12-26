"""The app's tabs: Dashboard, Chats, Files and Graph.

Each tab is a module with `TITLE` and `render(query)`, which gives its
(css, html, js). The shell
(`zipper/web/shell.py`) draws the one it was asked for into the page and fetches
the others the first time he opens them (`/api/tab/<name>`), so a tab costs
nothing until it is looked at, and stays alive once it has been.

All four live in one document, so a tab's CSS is scoped to its section here
(`#tab-<name>`): the dashboard's `.row` or `.sub` must never restyle a chat.
Scripts share one global scope; a script talks to the shell only through
`TAB.hooks[<name>]` (`show(arg)`, `hide()`, `file(at)`) and `tabShow()`.
"""
import re

from . import chats, dashboard, files, graph

MODULES = {'dashboard': dashboard, 'chats': chats, 'files': files, 'graph': graph}


def render(name, query=''):
    """(css, html, js) for one tab, its CSS already scoped to its section."""
    css, body, js = MODULES[name].render(query)
    return scope(css, '#tab-' + name), body, js


def scope(css, sel):
    """Every rule in `css` made to apply only inside `sel`.

    `:root`, `html` and `body` at the head of a selector become `sel` itself, so
    `body.lists #side` is `#tab-chats.lists #side` and a tab's variables and base
    font land on its section. `@media` and `@supports` are scoped inside;
    `@keyframes` and other at-rules are left alone.
    """
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    out, i, n = [], 0, len(css)
    while i < n:
        j = css.find('{', i)
        if j < 0:
            break
        prelude, depth, k = css[i:j].strip(), 1, j + 1
        while k < n and depth:
            depth += {'{': 1, '}': -1}.get(css[k], 0)
            k += 1
        inner = css[j + 1:k - 1]
        if re.match(r'@(media|supports|container)\b', prelude):
            out.append('%s{%s}' % (prelude, scope(inner, sel)))
        elif prelude.startswith('@'):
            out.append('%s{%s}' % (prelude, inner))
        elif prelude:
            out.append('%s{%s}' % (','.join(_one(s, sel) for s in _split(prelude)), inner))
        i = k
    return '\n'.join(out)


def _split(prelude):
    """Split a selector list on its top-level commas (not those in `:is(a,b)`)."""
    parts, depth, cur = [], 0, ''
    for ch in prelude:
        depth += {'(': 1, ')': -1}.get(ch, 0)
        if ch == ',' and depth == 0:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    return parts + [cur]


def _one(s, sel):
    s = s.strip()
    m = re.match(r'(:root|html|body)(?![\w-])', s)
    return sel + s[m.end():] if m else sel + ' ' + s
