"""The app: one page, four tabs -- Dashboard, Chats, Files, Graph.

`/`, `/chats`, `/files` and `/graph` all serve this page, with that tab drawn in
and the rest empty. Picking another tab in the bar shows it and hides the one in
front; a tab not opened yet is fetched then (`/api/tab/<name>`) and stays alive
after, so switching back is instant and a half-typed message survives. The
address follows the tab (pushState), so a reload, a bookmark and Back all land
where they should. `/desk`, the old address, redirects to `/chats`.

The tabs themselves are `zipper/web/tabs/`; the colours and the bar are
`theme.py`. A tab not in front is not polling: each checks `tabOn(name)`.

**The Chats badge** counts conversations with a reply he has not seen that came
in after he last left the Chats tab (`/api/desk/unseen`), and is in the browser
tab's title too. It is cleared by going to Chats.
"""
import html
import json
import urllib.parse

from . import theme, tabs
from .tabs.common import COMMON_CSS, COMMON_JS, MD

NAMES = {n: p for n, p, _ in theme.TABS}
BY_PATH = {p: n for n, p, _ in theme.TABS}

SHELL_CSS = r"""
html,body{height:100%}
body{display:flex;flex-direction:column;overflow:hidden}
.tab{flex:1;min-height:0;min-width:0;overflow:hidden}
#tab-dashboard{overflow-y:auto}
.tabwait{color:var(--dim);text-align:center;margin-top:20vh;font-size:14px}
"""

SHELL_JS = r"""
const TAB = {cur: BOOT_TAB, hooks: {}, loaded: new Set([BOOT_TAB]), loading: {}, last: {},
             started: Date.now() / 1000};
const TAB_PATHS = %(paths)s, TAB_TITLES = %(titles)s;
// Is tab `n` the one he is looking at? Every poll in every tab asks this.
function tabOn(n){ return TAB.cur === n && document.visibilityState === 'visible'; }

async function tabLoad(n){
  if (TAB.loaded.has(n)) return true;
  TAB.loading[n] = TAB.loading[n] || (async () => {
    const sec = document.getElementById('tab-' + n);
    try {
      const r = await fetch('/api/tab/' + n, {cache: 'no-store'});
      if (r.status === 401 || r.redirected) { location.href = '/login?next=' + encodeURIComponent(TAB_PATHS[n]); return false; }
      const d = await r.json();
      const st = document.createElement('style'); st.textContent = d.css; document.head.appendChild(st);
      sec.innerHTML = d.html;
      // Scripts in the markup (the dashboard's signature) run first, then the tab's own.
      sec.querySelectorAll('script').forEach(o => { const s = document.createElement('script'); s.textContent = o.textContent; o.replaceWith(s); });
      const s = document.createElement('script'); s.textContent = d.js; document.body.appendChild(s);
      TAB.loaded.add(n); return true;
    } catch (e) {
      sec.innerHTML = '<p class="tabwait">Could not load ' + TAB_TITLES[n] + ': ' + esc(String(e.message || e)) + '</p>';
      delete TAB.loading[n]; return false;
    }
  })();
  return TAB.loading[n];
}

// Show tab `n`, hiding the one in front. `arg` is handed to its show hook
// (a file to open, a path to type). `how` is 'push', or 'pop' for Back.
async function tabShow(n, arg, how){
  const prev = TAB.cur;
  if (n !== prev) {
    if (how !== 'pop') TAB.last[prev] = location.pathname + location.search + location.hash;
    const h = TAB.hooks[prev]; if (h && h.hide) try { h.hide(); } catch (e) {}
    if (prev === 'chats') localStorage.setItem('chats.left', String(Date.now() / 1000));
    if (how !== 'pop') history.pushState({tab: n}, '', TAB.last[n] || TAB_PATHS[n]);
    TAB.cur = n;
    document.querySelectorAll('.tab').forEach(s => s.hidden = s.id !== 'tab-' + n);
    document.querySelectorAll('#bar .seg [data-go]').forEach(a => a.classList.toggle('on', a.dataset.go === n));
    if (n === 'chats') badge(0); else { badge(TAB.badge || 0); badgePoll(); }
    if (!TAB.loaded.has(n)) document.getElementById('tab-' + n).innerHTML = '<p class="tabwait">Loading…</p>';
  }
  if (!await tabLoad(n) || TAB.cur !== n) return;
  const h = TAB.hooks[n];
  if (h && h.show && (n !== prev || arg)) h.show(arg);
}
window.addEventListener('popstate', () => {
  const n = Object.keys(TAB_PATHS).find(k => TAB_PATHS[k] === location.pathname) || 'dashboard';
  if (n !== TAB.cur) tabShow(n, null, 'pop');
});
document.addEventListener('click', e => {
  const a = e.target.closest('#bar a[data-go]');
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return;
  e.preventDefault(); tabShow(a.dataset.go);
});

// ---- the Chats badge: replies he has not seen, since he last left Chats
function badge(n){
  if (TAB.cur !== 'chats') TAB.badge = n;
  const b = document.getElementById('chatsbadge'); if (b) b.textContent = n ? String(n) : '';
  document.title = (n ? '(' + n + ') ' : '') + TAB_TITLES[TAB.cur];
}
async function badgePoll(){
  if (TAB.cur === 'chats' || document.visibilityState !== 'visible') return;
  const since = +localStorage.getItem('chats.left') || TAB.started;
  try {
    const d = await (await fetch('/api/desk/unseen?since=' + since, {cache: 'no-store'})).json();
    if (TAB.cur !== 'chats') badge(d.n || 0);
  } catch (e) {}
}
setInterval(badgePoll, 15000);
document.addEventListener('visibilitychange', badgePoll);
// Leaving the page from Chats is leaving Chats.
addEventListener('pagehide', () => { if (TAB.cur === 'chats') localStorage.setItem('chats.left', String(Date.now() / 1000)); });
"""


def page(name, query=''):
    """The whole document, with tab `name` drawn and the others left to load."""
    css, body, js = tabs.render(name, query)
    sections = ''.join('<section id="tab-%s" class="tab"%s>%s</section>'
                       % (n, '' if n == name else ' hidden', body if n == name else '')
                       for n, _p, _l in theme.TABS)
    shell_js = ('const BOOT_TAB = %s;\n' % json.dumps(name)) + SHELL_JS % {
        'paths': json.dumps(NAMES),
        'titles': json.dumps({n: tabs.MODULES[n].TITLE for n in NAMES})}
    boot = 'badge(0); badgePoll();\n' if name != 'chats' else 'badge(0);\n'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s</style><style>%s</style></head><body>%s%s'
            '<script>%s</script><script>%s</script><script>%s</script></body></html>'
            % (html.escape(tabs.MODULES[name].TITLE),
               theme.CSS + SHELL_CSS + COMMON_CSS, css, theme.bar(name), sections,
               shell_js + MD + COMMON_JS + boot, js, 'TAB.hooks[BOOT_TAB]?.show?.();'))


def get(handler):
    """GET /, /chats, /files, /graph, /desk and /api/tab/<name>. True if handled."""
    path, _, query = handler.path.partition('?')
    if path in BY_PATH:
        handler._send(200, page(BY_PATH[path], query))
    elif path == '/desk':
        # The fragment (a conversation id) is kept by the browser across the redirect.
        handler._redirect('/chats')
    elif path.startswith('/api/tab/') and path[9:] in NAMES:
        css, body, js = tabs.render(path[9:], query)
        handler._send(200, json.dumps({'css': css, 'html': body, 'js': js}), 'application/json')
    else:
        return False
    return True
