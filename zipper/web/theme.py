"""The look every page shares: the palette, the base type and buttons, and the top bar.

One palette, stated once. The app (`shell.py`) and every page outside it -- the
list pages, views, boards, sign-in, the secret page -- start from `CSS`, so a
colour changed here changes everywhere. A page may add its own variables (the
dashboard's `--tl`, the sidebar's `--amber`) but never restates these.

`--accent` is for links and the odd highlight; `--ok` is what bars, live dots
and "fine" use. Dark mode is the desk's soft gray, not black.
"""
import html

PALETTE = r"""
:root{--bg:#fbfaf8;--fg:#1c1a17;--dim:#6d675e;--line:#e2ded6;--card:#fff;--accent:#8c1d40;
  --warn:#b3541e;--ok:#3f6f4a;--me:#f1ece4;--paper:#f1ece4;--sel:#e4dccf;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace}
@media(prefers-color-scheme:dark){:root{--bg:#36383d;--fg:#e3e5e8;--dim:#b0b3b8;--line:#4a4d53;
  --card:#3f4147;--accent:#e98aa4;--warn:#e9a46e;--ok:#8cc598;--me:#45474d;--paper:#45474d;--sel:#55585f}}
"""

BASE = r"""
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 var(--sans);-webkit-font-smoothing:antialiased}
button{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button:hover{border-color:var(--dim)}
[hidden]{display:none!important}
"""

# The bar across the top. The tabs are one segmented control; picking one
# shows it and hides the rest. Links on the right go to pages outside the app.
BAR = r"""
#bar{display:flex;align-items:center;gap:10px;padding:6px 12px;border-bottom:1px solid var(--line);flex:none;
  font:13px/1.3 var(--sans);background:var(--bg)}
#bar .brand{font:600 15px/1 var(--sans);margin-right:4px;color:var(--fg);text-decoration:none}
#bar .seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
#bar .seg a{color:var(--dim);text-decoration:none;padding:3px 14px;display:flex;align-items:center;gap:6px}
#bar .seg a + a{border-left:1px solid var(--line)}
#bar .seg a:hover{color:var(--fg)}
#bar .seg a.on{background:var(--sel);color:var(--fg);font-weight:600}
#bar .badge{min-width:17px;height:17px;border-radius:9px;padding:0 5px;background:var(--warn);color:#fff;
  font:600 11px/17px var(--sans);text-align:center}
#bar .badge:empty{display:none}
#bar .links{margin-left:auto;display:flex;gap:6px}
#bar .links a{color:var(--dim);text-decoration:none;border:1px solid var(--line);border-radius:6px;padding:2px 10px}
#bar .links a:hover{color:var(--fg);border-color:var(--dim)}
@media(max-width:640px){#bar .links,#bar .brand{display:none}#bar .seg a{padding:3px 10px}}
"""

CSS = PALETTE + BASE + BAR

# (name, path, label). The order is the bar's.
TABS = (('dashboard', '/', 'Dashboard'), ('chats', '/chats', 'Chats'),
        ('files', '/files', 'Files'), ('graph', '/graph', 'Graph'))
LINKS = (('/tasks', 'Tasks'), ('/canvas', 'Canvas'), ('/views/now', 'Views'))


def bar(active=''):
    """The top bar. Real links, so a page outside the app reaches any tab, and
    middle-click opens one in a new browser tab; inside the app the shell takes
    the click and switches without a reload."""
    seg = ''.join('<a href="%s" data-go="%s"%s>%s%s</a>'
                  % (p, n, ' class="on"' if n == active else '', html.escape(label),
                     '<span class="badge" id="chatsbadge"></span>' if n == 'chats' else '')
                  for n, p, label in TABS)
    links = ''.join('<a href="%s">%s</a>' % (p, html.escape(t)) for p, t in LINKS)
    return ('<header id="bar"><a class="brand" href="/" data-go="dashboard">Zipper</a>'
            '<nav class="seg">%s</nav><nav class="links">%s</nav></header>' % (seg, links))
