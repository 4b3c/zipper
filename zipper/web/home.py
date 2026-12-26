"""The dashboard's front page.

Top row, four panels, one height: which day, that day's hours, what is due,
what they have taken on themselves. Read left to right. Under it, the Claude card (the
conversations and their terminal); then the queue and the Zipper panel; then next
actions and ventures; then how old each input is.

Chosen out of a run of contenders that lived at `/look/N` through September
2026; the reasoning that survived is in the comments here. The page before it was
retired on 2026-09-28.

Two rules this page exists to keep:

- **Nothing's height depends on what is in it.** The day is 06:00 to 23:00
  compressed to fit its panel exactly, so it never scrolls and never resizes;
  block height still means duration, at a tighter scale than a scrolling
  column could afford. All four panels share one height, set once as `--ph`.
- **Nothing appears twice.** Canvas work is in the Canvas panel and nowhere
  else; the week column carries counts, never titles.

Every positioned element writes **one** `style` attribute, via `_style()`. Two
`style=` attributes on a tag is not an error -- the browser keeps the first and
silently drops the rest, which once left every block stacked at 06:00 with the
arithmetic behind it perfectly correct.
"""
from .base import *
from .base import box, core, canvas, events, metrics, usage
from .feed import feed_load, feed_rows, note_rows
from .js import TICKJS
from .closewhy import CLOSE_CSS, CLOSE_JS, close_form
from .conv import _queue_prompt, current_conversation
from .live import LIVE_JS, live_sig
from .cards import CARD_CSS, CARD_JS
from .data import (work_items, flags, monday_of, open_tasks,
                   priority, ranked, today_split, week_canvas)
from .render import _gcal_link, _join_link, _lanes, _view_html, del_button, esc, views_blob


DOW = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')

# The day column always spans the same hours, whatever is booked. 06:00-23:00
# covers every event these calendars have carried; anything outside it renders
# clamped to the edge, because a clipped block beats a column that resizes the
# page.
DAY_LO, DAY_HI = 6 * 60, 23 * 60
SPAN = DAY_HI - DAY_LO


def _style(*parts):
    """One style attribute, always.

    Two `style=` attributes on one tag is not a parse error -- the browser keeps
    the first and drops the rest. That is how every block in round one lost its
    geometry and piled up at 06:00 while the numbers behind it were correct.
    Everything positioned here goes through this.
    """
    return 'style="%s"' % ';'.join(p for p in parts if p)


def hue(name):
    """A stable hue per course/label. Not random per load -- the point of a
    colour is that CSE 434 is the same colour tomorrow."""
    if not name:
        return 210
    h = 0
    for ch in str(name):
        h = (h * 31 + ord(ch)) % 360
    return (h * 47) % 360


def _blocks(day, is_today):
    """Positioned blocks for one day, as fractions of the fixed span.

    Percentages rather than pixels: each look gives the day a different fixed
    height, and one builder serves a 430px rail, a 150px horizontal band and a
    seven-column week grid without a second set of numbers.
    """
    _, timed = today_split(day)
    laned, _daywide = _lanes(timed)
    notes = events.event_note_map()
    now = datetime.datetime.now()
    nowm = now.hour * 60 + now.minute if is_today else None
    out = []
    for b in laned:
        e = b['ev']
        s, en = max(b['s'], DAY_LO), min(b['e'], DAY_HI)
        if en <= DAY_LO or s >= DAY_HI:
            continue
        out.append({
            'ev': e, 'rec': notes.get((e.get('uid', ''), core._fmt_dt(e['start']))),
            'top': (s - DAY_LO) * 100.0 / SPAN,
            'h': max(en - s, 16) * 100.0 / SPAN,
            # `_lanes` sets this per overlap cluster, so a block that collides
            # with nothing stays full width however busy the rest of the day is.
            'lane': b['lane'], 'nlanes': b['nlanes'], 'hue': hue(e['label']),
            'past': bool(nowm is not None and b['e'] <= nowm),
            'live': bool(nowm is not None and b['s'] <= nowm < b['e']),
            'span': '%02d:%02d–%02d:%02d' % (b['s'] // 60, b['s'] % 60,
                                                  b['e'] // 60, b['e'] % 60),
            'from': '%02d:%02d' % (b['s'] // 60, b['s'] % 60),
            'mins': b['e'] - b['s'], 's': b['s'], 'e': b['e'],
        })
    nowpct = ((nowm - DAY_LO) * 100.0 / SPAN
              if nowm is not None and DAY_LO <= nowm <= DAY_HI else None)
    return out, nowpct


def _hours(step=1):
    return [(m, (m - DAY_LO) * 100.0 / SPAN)
            for m in range(DAY_LO, DAY_HI + 1, 60 * step)]


def _blk_acts(e, rec, cls='act'):
    """The same actions the live grid offers, in shape if not in markup."""
    acts = []
    if rec:
        acts.append('<a class="%s" href="obsidian://open?vault=%s&amp;file=%s">%s</a>'
                    % (cls, urllib.parse.quote(os.path.basename(core.VAULT)),
                       urllib.parse.quote('Events/' + rec['title']),
                       'write the debrief' if rec['state'] == 'due' else 'open note'))
    j = _join_link(e)
    if j:
        acts.append('<a class="%s" href="%s" target="_blank" rel="noopener">join</a>'
                    % (cls, esc(j)))
    g = _gcal_link(e, False)
    if g:
        acts.append('<a class="%s" href="%s" target="_blank" rel="noopener">calendar</a>'
                    % (cls, g))
    return ''.join(acts)


def _why(rec):
    if not (rec and rec.get('why')):
        return ''
    return '<div class="why">%s</div>' % ''.join(
        '<p>%s</p>' % esc(x) for x in (rec.get('why_all') or [rec['why']]))


def plain(title):
    """A task title without its wiki-link brackets. Display only -- the ledger
    keys on the raw string, so nothing downstream sees this."""
    return esc(re.sub(r'\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]', r'\1', title))


def canvas_on(day):
    """Canvas work due on one date, newest ranking applied.

    Its own function because every look now has a *Due <day>* section, and the
    whole point of the day chips is that this list and the schedule move
    together.
    """
    out = []
    for w in work_items():
        if w['due'] != day:
            continue
        it = {k: w[k] for k in ('source', 'title', 'due', 'at', 'tag', 'url', 'points',
                                'next', 'elsewhere', 'kind', 'links', 'submitted', 'done')}
        it['score'] = priority(it)
        it['overdue'] = bool(it['due'] < core.TODAY.isoformat() and not it['done'])
        it['key'] = w['key']
        out.append(it)
    out.sort(key=lambda i: (i['done'], i['at'] or '99:99', i['title']))
    return out


def task_rows():
    """`Tasks/` lines only. Never mixed into a Canvas list again."""
    _, allitems = ranked(limit=1)
    return [i for i in allitems if i['source'] == 'task']


def done_task_rows():
    """Ticked `Tasks/` lines. `data.open_tasks` drops these by design, so the
    Done tab needs its own pass over the same files.

    Keyed exactly like an open task -- `data.override_key`'s task branch -- so
    the tick box un-ticks the real markdown line rather than orphaning it.
    """
    from .data import task_text
    out = []
    from .data import generated
    for p in sorted(glob.glob(os.path.join(core.VAULT, 'Tasks', '*.md'))):
        ro = bool(generated(p))
        for line in core.defenced(open(p, encoding='utf-8')):
            m = core.TASK_RE.match(line)
            if not m or m.group(1).lower() != 'x':
                continue
            raw = m.group(2)
            proj = re.search(r'\[project::\s*\[\[([^\]]+)\]\]', raw)
            due = re.search(r'\[due::\s*(\d{4}-\d{2}-\d{2})\]', raw)
            text = task_text(raw)
            tag = proj.group(1) if proj else ''
            out.append({'source': 'task', 'title': text, 'tag': tag,
                        'due': due.group(1) if due else '', 'done': True,
                        'overdue': False, 'points': 0, 'url': '', 'at': '',
                        'readonly': ro,
                        # Same alias trap as `data.override_key` -- the tag must
                        # not contain the delimiter or the title cannot be read
                        # back out of the key.
                        'key': 'task:%s|%s' % (tag.split('|')[0], text),
                        'score': 0})
    return out


def _page(title, css, body, extra_js=''):
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s%s</style></head><body>%s'
            '<script>%s%s</script></body></html>'
            % (esc(title), BASE_CSS + CLOSE_CSS, css, body, TICKJS + CLOSE_JS, SCROLLJS + extra_js))


SCROLLJS = """
document.addEventListener('click',e=>{
  const b=e.target.closest('.blk'); if(!b||e.target.closest('a')) return;
  b.classList.toggle('open');
});
// A row opens on a click anywhere in it except the two things that already mean
// something: the tick box crosses it off, a link opens the assignment.
document.addEventListener('click',e=>{
  const r=e.target.closest('li.row.has');
  if(!r||e.target.closest('a')||e.target.closest('.tick')||e.target.closest('.del')||e.target.closest('.closewhy')) return;
  r.classList.toggle('open');
});
// Delegated, not bound per panel: a live update swaps panels for new nodes.
document.addEventListener('click',e=>{
  const t=e.target.closest('[data-tab]'), w=t&&t.closest('[data-tabs]'); if(!w) return;
  w.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('on',x===t));
  w.querySelectorAll('[data-pane]').forEach(p=>p.hidden=p.dataset.pane!==t.dataset.tab);
});
"""

# The list pages set their furniture -- labels, clocks, counts, metadata -- in
# --mono. The home page sets everything in --sans, as the desk does.
BASE_CSS = """
:root{--mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif}
*{box-sizing:border-box}
body{margin:0;font:15px/1.5 var(--sans);-webkit-font-smoothing:antialiased}
a{color:inherit}
ul{list-style:none;margin:0;padding:0}
.tick{flex:none;width:17px;height:17px;margin-top:2px;border:1.5px solid currentColor;opacity:.5;
  border-radius:5px;background:none;color:inherit;cursor:pointer;font:11px/1 var(--mono);
  padding:0;display:flex;align-items:center;justify-content:center}
.tick:hover{opacity:1}
.tick[disabled]{opacity:.25;cursor:default}
/* Faint until the row is hovered: a destructive control should be findable,
   not the loudest thing on forty rows. Still visible on a phone, which has no
   hover. */
.del{flex:none;align-self:flex-start;width:20px;height:20px;margin:1px 0 0 auto;border:0;
  background:none;color:inherit;cursor:pointer;font:16px/1 var(--mono);padding:0;opacity:.18}
li:hover .del{opacity:.45}
.del:hover{opacity:1;color:#d0453a}
li.crossed{opacity:.42}
li.crossed .rowtitle{text-decoration:line-through}
.rowbody{display:flex;flex-direction:column;gap:3px;min-width:0;flex:1}
/* The title carries the row. It was the same size as the metadata under it,
   which is what made a list of forty read as a wall of text rather than as
   forty things. */
.rowtitle{font:500 15.5px/1.32 var(--sans);letter-spacing:-.005em;overflow-wrap:anywhere}
/* Closed by default; the whole of it on click. */
.rowdesc{display:none;font:12.5px/1.5 var(--sans);opacity:.68;overflow-wrap:anywhere;
  padding:1px 0 2px}
.row.open .rowdesc{display:block}
/* The caret is the only thing that says a row has more in it, so it is on the
   title line where the eye already is -- and it only exists on rows that do. */
.row.has{cursor:pointer}
.row.has .rowtitle:after{content:'\\203a';display:inline-block;margin-left:6px;
  font:400 14px/1 var(--mono);opacity:.35;transform:translateY(-1px)}
.row.has:hover .rowtitle:after{opacity:.7}
.row.has.open .rowtitle:after{transform:translateY(-1px) rotate(90deg)}
.rowmeta{font:10.5px/1.45 var(--mono);opacity:.62;letter-spacing:.03em}
.nav{display:flex;gap:6px;flex-wrap:wrap;align-items:center;
  font:11px/1 var(--mono);padding:10px 0 0;letter-spacing:.05em}
.nav a{text-decoration:none;opacity:.55;padding:4px 9px;border-radius:99px;
  border:1px solid currentColor}
.nav a:hover{opacity:1}
.nav .gap{margin-left:auto}
[hidden]{display:none!important}
"""


NAV = ('<nav class="nav"><span class="seg"><a href="/desk">Desk</a><a href="/tasks">Tasks</a><a href="/canvas">Canvas</a></span>'
       '<a class="gap" href="/views/now">Views</a></nav>')


def daystrip_days(day):
    mon = monday_of(day)
    return [(mon + datetime.timedelta(days=i)).isoformat() for i in range(7)]


# One row, four panels, one height. The height is a variable rather than a
# number in four places -- "make them all the same height" is a rule, and a
# rule stated once cannot drift.
CSS = """
:root{--bg:#fbfaf8;--fg:#1c1a17;--dim:#6d675e;--line:#e2ded6;--card:#fff;
  --accent:#3f6f4a;--warn:#b3541e;--paper:#f1ece4;--sel:#e4dccf;--tl:35%;--ph:620px;--ph2:298px}
@media(prefers-color-scheme:dark){:root{--bg:#36383d;--fg:#e3e5e8;--dim:#b0b3b8;
  --line:#4a4d53;--card:#3f4147;--accent:#8cc598;--warn:#e9a46e;--paper:#45474d;--sel:#55585f;--tl:74%}}
body{background:var(--bg);color:var(--fg)}
.wrap{max-width:1380px;margin:0 auto;padding:16px 22px 46px}
.head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin:14px 0 14px}
h1{font:600 25px/1.15 var(--sans);margin:0;letter-spacing:-.02em}
.head .meta{font:12px/1 var(--sans);color:var(--dim);letter-spacing:.06em;text-transform:uppercase}
.head .back{margin-left:auto;font:11px/1 var(--sans);color:var(--accent);text-decoration:none}

.cols{display:grid;grid-template-columns:92px 216px minmax(0,1fr) minmax(0,1fr);gap:12px;
  align-items:start}
@media(max-width:1180px){.cols{grid-template-columns:92px 216px minmax(0,1fr)}
  .panel.tasks{grid-column:1/-1}}
@media(max-width:820px){.cols{grid-template-columns:1fr}.panel{height:auto!important;max-height:var(--ph)}
  .panel.day{height:var(--ph)!important}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;
  height:var(--ph);display:flex;flex-direction:column;overflow:hidden}
.ph{padding:13px 14px 11px;display:flex;align-items:center;gap:8px;flex:none;
  font:600 12px/1 var(--sans);text-transform:uppercase;letter-spacing:.06em;color:var(--dim);
  border-bottom:1px solid var(--line)}
.ph .n{margin-left:auto;color:var(--fg);letter-spacing:0}
/* The lists scroll inside their panel; the day never does. */
.pb{flex:1;min-height:0;overflow-y:auto;padding:4px 14px 12px}
.pb.fit{overflow:hidden;padding:8px 10px 10px}

/* --- 1. the week, down the left --------------------------------------- */
.wk{display:flex;flex-direction:column;height:100%;padding:6px}
.wd{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center;
  text-decoration:none;border-radius:9px;padding:5px 7px;border:1px solid transparent}
.wd:hover{background:var(--paper)}
.wd.on{background:var(--sel)}
.wd b{font:600 11.5px/1 var(--sans);letter-spacing:.06em;text-transform:uppercase;color:var(--dim)}
.wd.on b,.wd.today b{color:var(--fg)}
.wd .num{font:600 18px/1.25 var(--sans)}
.wd .sub{font:11px/1.45 var(--sans);color:var(--dim);display:flex;
  flex-direction:column;align-items:flex-start}

/* --- 2. the day, vertical and whole ------------------------------------ */
/* 06:00 to 23:00 compressed to fit the panel exactly -- no scrolling, and no
   height that depends on what is booked. Block height is still duration, just
   at a tighter scale than a scrolling column could afford. */
.day{position:relative;height:100%}
.hr{position:absolute;left:0;right:0;border-top:1px solid var(--line)}
.hr.q{border-top-style:dotted;opacity:.5}
.hr span{position:absolute;top:-5px;left:0;font:11px/1 var(--sans);color:var(--dim)}
.nowline{position:absolute;left:26px;right:0;border-top:2px solid var(--warn);z-index:6}
.nowline:after{content:'';position:absolute;left:-4px;top:-4px;width:6px;height:6px;
  border-radius:50%;background:var(--warn)}
.blk{position:absolute;border-radius:5px;padding:1px 5px;overflow:hidden;cursor:pointer;z-index:2;
  background:hsl(var(--hue) 55% 50% / .17);border-left:2px solid hsl(var(--hue) 50% 42%);
  display:flex;flex-direction:column;justify-content:center;min-height:11px}
@media(prefers-color-scheme:dark){.blk{background:hsl(var(--hue) 45% 55% / .22);
  border-left-color:hsl(var(--hue) 55% 60%)}}
.blk.past{opacity:.42}
.blk.live{box-shadow:0 0 0 1px var(--warn)}
.blk.open{height:auto!important;min-height:var(--h);z-index:20;overflow:visible;
  left:8px!important;right:4px!important;width:auto!important;justify-content:flex-start;
  background:var(--card);border:1px solid var(--line);border-left:2px solid hsl(var(--hue) 50% 42%);
  box-shadow:0 12px 30px rgba(0,0,0,.26);padding:7px 9px}
.bt{font:600 12px/1.2 var(--sans);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.blk.open .bt{white-space:normal;font-size:12.5px}
.bm{font:11px/1.35 var(--sans);color:var(--dim);white-space:nowrap;overflow:hidden}
.why{display:none;font:11.5px/1.45 var(--sans);color:var(--dim);margin-top:6px;
  border-top:1px solid var(--line);padding-top:6px}
.blk.open .why{display:block}
.why p{margin:0 0 5px}
.why p:last-child{margin:0}
.acts{display:none;gap:5px;flex-wrap:wrap;margin-top:7px}
.blk.open .acts{display:flex}
.act{font:12px/1.5 var(--sans);border:1px solid var(--line);border-radius:6px;padding:2px 9px;
  color:var(--fg);background:var(--card);text-decoration:none;white-space:nowrap}
.act:hover{border-color:var(--dim)}
.dayempty{position:absolute;left:30px;top:46%;font:11px/1 var(--sans);color:var(--dim);opacity:.6}

/* --- 3 & 4. the lists --------------------------------------------------- */
.tabs{display:flex;gap:6px;margin-left:auto;align-items:center}
.tabb{font:12.5px/1.3 var(--sans);background:var(--card);border:1px solid var(--line);color:var(--fg);
  border-radius:6px;padding:2px 10px;cursor:pointer;text-decoration:none;white-space:nowrap;
  text-transform:none;letter-spacing:0;font-weight:400}
.tabb:hover{border-color:var(--dim)}
.tabb[data-tab]{background:none;color:var(--dim);border-radius:0}
.tabb[data-tab]:hover{border-color:var(--line);color:var(--fg)}
.tabb[data-tab]:first-child{border-radius:7px 0 0 7px}
.tabb[data-tab]:not(:has(+ [data-tab])){border-radius:0 7px 7px 0}
.tabb[data-tab] + .tabb[data-tab]{margin-left:-7px}
.tabb[data-tab].on{background:var(--sel);color:var(--fg);font-weight:600}
.tabb .c{opacity:.65;margin-left:5px;font-weight:400}
.grp{border-bottom:1px solid var(--line);padding:8px 0}
.grp:last-child{border-bottom:0}
.grp.sel{background:var(--sel);border-radius:8px;padding:8px 9px;margin:0 -9px}
.grph{display:flex;align-items:baseline;gap:8px;margin-bottom:2px}
.grph .nm{font:600 12px/1.2 var(--sans);letter-spacing:.06em;text-transform:uppercase;
  color:hsl(var(--hue) 45% var(--tl))}
.grph .nm.warn{color:var(--warn)}
.grph .nm.dayhd{color:var(--dim)}
.grph .nm.dayhd.on{color:var(--fg)}
.grph .w{margin-left:auto;font:11px/1 var(--sans);color:var(--dim)}
li.row{display:flex;gap:8px;padding:5px 0;align-items:flex-start}
.rowtitle{font-size:13px;line-height:1.35}
.rowmeta{font-size:11.5px}
.pill{font:600 11.5px/1.6 var(--sans);flex:none;color:hsl(var(--hue) 45% var(--tl));
  white-space:nowrap;margin-top:1px}
.at{color:var(--dim)}
.od{color:var(--warn);font-weight:600}
.empty{font:11.5px/1.7 var(--sans);color:var(--dim);opacity:.65;padding:5px 0}
.carry{border-left:2px solid var(--warn);padding-left:10px;margin:2px 0 10px}
.carry .ch{font:600 11.5px/1 var(--sans);letter-spacing:.06em;text-transform:uppercase;
  color:var(--warn);margin-bottom:3px}
li.hid{display:none}
.grp.expand li.hid{display:flex}
.moretog{font:12px/1.6 var(--sans);color:var(--dim);background:none;
  border:0;padding:2px 0 0;cursor:pointer;text-align:left}
.moretog:hover{text-decoration:underline}
.grp.expand .moretog .lbl:after{content:'show less'}
.moretog .lbl:after{content:'show all'}
.grp.flags{margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--line)}
.ph .warn{color:var(--warn)}
.flag{font-size:13.5px;padding:4px 0;line-height:1.4;display:flex;gap:9px;align-items:baseline}
.flag:before{content:'';flex:none;width:8px;height:8px;border-radius:50%;background:var(--warn);
  transform:translateY(-1px)}

/* --- the second row: queue, flags, system ----------------------------- */
/* Shorter than the top row -- these are read to check on something, not
   worked through, and giving them equal weight said otherwise. */
.cols2{display:grid;grid-template-columns:minmax(0,1fr) 320px;
  gap:12px;align-items:start;margin-top:12px}
@media(max-width:820px){.cols2{grid-template-columns:1fr}}
.cols2 .panel{height:var(--ph2)}
.qrow{display:flex;gap:9px;align-items:baseline;font:12.5px/1.5 var(--sans);
  padding:2.5px 0}
.qrow .qt{flex:none;color:var(--dim);font-size:11px}
.qrow .qx{white-space:pre-wrap;overflow-wrap:anywhere;min-width:0}
.qrow.crossed{opacity:.38;text-decoration:line-through}
.sub{font:12px/1.5 var(--sans);color:var(--dim);margin:10px 0 2px}
.sub code{font-size:11.5px}
.ok{font-size:12.5px;color:var(--accent);margin:2px 0 0}

/* meters and gauges share one bar so the plan and the box read as one scale */
.mt{margin:0 0 9px}
.mtl{display:flex;justify-content:space-between;font:13px/1.2 var(--sans);color:var(--fg)}
.mtl .v{color:var(--fg);font-weight:600}
.bar{height:6px;border-radius:99px;background:var(--paper);margin:5px 0 3px;
  overflow:hidden}
.bar i{display:block;height:100%;background:var(--accent);border-radius:99px}
.bar i.hot,.gb i.hot{background:var(--warn)}
.mtr{font:11px/1 var(--sans);color:var(--dim);letter-spacing:.06em}
/* --- the box, as three small multiples -------------------------------- */
/* One chart per metric. Three lines on shared axes would say cpu, memory and
   disk are comparable quantities, and the eye would try to compare them. */
.sparks{border-top:1px solid var(--line);margin-top:4px;padding-top:9px}
.spark{margin:0 0 13px}
.skh{display:flex;align-items:baseline;gap:7px;font:12px/1 var(--sans);color:var(--dim)}
.skl{color:var(--fg);font-size:13px}
.skv{color:var(--fg);margin-left:auto;font-variant-numeric:tabular-nums}
.skt{position:absolute;right:0;top:0;font-size:11px;opacity:0;
  font-variant-numeric:tabular-nums}
.skh{position:relative}
.spark svg{display:block;width:100%;height:30px;margin:5px 0 1px;overflow:visible}
/* Hairline, solid, one shade off the surface -- a dashed rule would read as a
   threshold when it is only the midpoint. */
.spark .gl{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.spark .ln{fill:none;stroke:var(--accent);stroke-width:2;stroke-linejoin:round;
  stroke-linecap:round;vector-effect:non-scaling-stroke}
.spark .end{fill:var(--accent)}
.spark svg.hot .ln{stroke:var(--warn)}
.spark svg.hot .end{fill:var(--warn)}
.spark .cross{stroke:var(--fg);stroke-width:1;opacity:.45;vector-effect:non-scaling-stroke}
.skx{display:flex;justify-content:space-between;font:11px/1 var(--sans);
  color:var(--dim);letter-spacing:.06em;opacity:.75}
.skempty{font:11.5px/1.4 var(--sans);color:var(--dim);margin:6px 0 2px}
/* The trend sits where the axis label is until the pointer arrives, then the
   readout takes the same slot -- one line of furniture, never two. */
.spark:hover .skt,.spark.live .skt{opacity:1}
.spark:hover .skv,.spark.live .skv{opacity:0}
/* --- the Claude row ----------------------------------------------------- */
.termp{margin-top:12px;height:auto}
.termp .pb{overflow:visible;padding:4px 14px 14px}
/* Fullscreen: the body has to take the height, or the iframe runs off the bottom. */
.termp.full .pb{flex:1;min-height:0;display:flex;flex-direction:column}
.termp.full #chatside{max-height:none;overflow-y:auto}
#termstate{font:12px/1 var(--sans);color:var(--dim);letter-spacing:.04em}

/* --- execution metrics, top of the zipper panel ------------------------- */
.ems{display:grid;grid-template-columns:repeat(auto-fit,minmax(60px,1fr));gap:6px;margin:0 0 4px}
.em{display:flex;flex-direction:column;gap:2px}
.em b{font:600 18px/1.1 var(--sans)}
.em span{font:12px/1.2 var(--sans);color:var(--dim)}
.ems + .sub{margin:4px 0 12px}

/* --- next tasks and ventures ------------------------------------------ */
.cols3{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start;margin-top:12px}
@media(max-width:820px){.cols3{grid-template-columns:1fr}}
.cols3 .panel{height:auto}
.vtable{width:100%;border-collapse:collapse;font-size:13px}
.vtable th{text-align:left;font:11.5px/1.4 var(--sans);color:var(--dim);letter-spacing:.06em;
  text-transform:uppercase;padding:0 10px 6px 0;border-bottom:1px solid var(--line)}
.vtable td{padding:7px 10px 7px 0;border-bottom:1px solid var(--line);vertical-align:top}
.vtable tr:last-child td{border-bottom:0}
.vlink{color:var(--accent);text-decoration:none}
.vlink:hover{text-decoration:underline}
.vnone{color:var(--dim)}

/* --- footer ---------------------------------------------------------------- */
.foot{margin:16px 0 28px;display:flex;flex-direction:column;gap:8px;
  font:12px/1.4 var(--sans);color:var(--dim)}
.foot .chip{display:inline-flex;align-items:center;gap:5px;margin:0 16px 4px 0}
.foot .chip b{color:var(--fg);font-weight:600}
.foot .chip .tabb{padding:0 7px;font-size:12px;line-height:1.5}
.foot .vn a{color:var(--dim)}
/* the page's own links, as the desk's top bar */
.nav{font:13px/1 var(--sans);letter-spacing:0;padding:6px 0 0;gap:10px}
.nav .seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.nav a{border:0;border-radius:0;padding:5px 14px;opacity:1;color:var(--dim);background:var(--card)}
.nav .seg a + a{border-left:1px solid var(--line)}
.nav a:hover{color:var(--fg);background:var(--paper)}
.nav a.gap{border:1px solid var(--line);border-radius:6px;padding:4px 10px}
.rowmeta,.del,.tick{font-family:var(--sans)}
.rowmeta{letter-spacing:0}
/* Sections, not cards: one surface, as the desk is, with hairlines between
   rows and between the panels in a row. `body` outranks CARD_CSS, which loads
   after this. */
body .panel{background:none;border:0;border-radius:0}
body .panel .ph{border-bottom:0;padding-bottom:6px}
body .cols,body .cols2,body .cols3,body .cardrow{gap:0;margin-top:0;border-top:1px solid var(--line)}
body .panel:has(> .pb > .pgcat){margin-top:0;border-top:1px solid var(--line)}
body :is(.cols,.cols2,.cols3,.cardrow) > .panel + .panel{border-left:1px solid var(--line)}
/* Without a card's frame, a list cut off at the rule reads as broken; a fade
   says it scrolls. */
body .pb:not(.fit){-webkit-mask-image:linear-gradient(to bottom,#000 calc(100% - 22px),transparent);
  mask-image:linear-gradient(to bottom,#000 calc(100% - 22px),transparent);padding-bottom:18px}
body .foot{margin-top:0;padding-top:14px;border-top:1px solid var(--line)}
@media(max-width:1180px){body .cols > .panel.tasks{border-left:0;border-top:1px solid var(--line)}}
@media(max-width:820px){body :is(.cols,.cols2,.cols3,.cardrow) > .panel + .panel{border-left:0;
  border-top:1px solid var(--line)}}
.closewhy button{font:12.5px/1.3 var(--sans);letter-spacing:0;padding:5px 10px;opacity:1;
  border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
.closewhy button:hover{border-color:var(--dim)}
.closewhy input{border-color:var(--line);background:var(--bg)}
"""

PAGE_JS = """
document.addEventListener('click',e=>{
  const b=e.target.closest('.moretog'); if(!b) return;
  b.closest('.grp').classList.toggle('expand');
});

// A line chart that cannot be interrogated is a picture. The crosshair snaps to
// the nearest real sample rather than interpolating along the line, so the
// readout is always a number that was actually measured.
function bindSparks(root){ root.querySelectorAll('.spark[data-spark]').forEach(el=>{
  const pts=JSON.parse(el.dataset.spark), svg=el.querySelector('svg');
  if(!svg||!pts.length) return;
  const cross=svg.querySelector('.cross'), out=el.querySelector('.skt');
  const trend=out.textContent, W=240, DAY=86400;
  // The server's clock, not the browser's: the points were placed against
  // `now` at render time, and snapping against a different one would put the
  // crosshair a few pixels off its own dot.
  const now=+el.dataset.now;
  svg.addEventListener('pointermove',ev=>{
    const r=svg.getBoundingClientRect();
    const t=now-DAY*(1-(ev.clientX-r.left)/r.width);
    let best=pts[0];
    for(const p of pts) if(Math.abs(p[0]-t)<Math.abs(best[0]-t)) best=p;
    const x=W*Math.max(0,1-(now-best[0])/DAY);
    cross.setAttribute('x1',x); cross.setAttribute('x2',x); cross.hidden=false;
    out.textContent=best[1]+'% at '+
      new Date(best[0]*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
    el.classList.add('live');
  });
  svg.addEventListener('pointerleave',()=>{
    cross.hidden=true; out.textContent=trend; el.classList.remove('live');
  });
}); }
bindSparks(document);
"""


SYSNAME = {'github': 'GitHub', 'calendar': 'Calendar', 'canvas': 'Canvas', 'gmail': 'Gmail',
           'slack': 'Slack', 'vault': 'Vault'}


def _gb(n):
    """Bytes as a short human string. One decimal below 10, none above -- a
    dashboard number is read at a glance and `13.7G` and `14G` say the same
    thing at different widths."""
    if n is None:
        return '--'
    for unit, size in (('T', 1 << 40), ('G', 1 << 30), ('M', 1 << 20)):
        if n >= size:
            v = n / size
            return ('%.1f%s' if v < 10 else '%.0f%s') % (v, unit)
    return '%dK' % (n / 1024)


def _dur(secs):
    if secs is None:
        return '--'
    secs = int(secs)
    if secs >= 86400:
        return '%dd %dh' % (secs // 86400, (secs % 86400) // 3600)
    if secs >= 3600:
        return '%dh %dm' % (secs // 3600, (secs % 3600) // 60)
    return '%dm' % (secs // 60)


def queue_panel(fl):
    """The queue, grouped by the system an event came from, with the flags on
    top.

    **Ticked rows are not drawn.** They were there to show the panel had been
    worked -- but a ticked row is a finished thought, and the queue is a list of
    unfinished ones. Keeping them meant the count in the header and the length
    of the list disagreed, and the thing being counted was the one that mattered.
    They are still in `Inbox/feed.json`; `zipper commit` prunes them.

    **Still read-only**, the same rule the old card states at length: a row means
    something happened that the vault has not accounted for, and the only thing
    that accounts for it is a pass. A tick box would offer to shorten the list
    without the reasoning the list exists to prompt.

    The flags sit above the events rather than in a panel of their own because
    they are read in the same glance and answer the same question -- what has not
    been dealt with. They are a different *kind* of thing, though, so they keep
    their own heading and their own colour: an event happened once and clears by
    being accounted for, a flag is a condition derived fresh every run and stops
    only when the underlying data changes.
    """
    rows = [r for r in (feed_rows() or feed_load()) if not r.get('done')]
    notes = note_rows()
    groups = {}
    for r in rows:
        groups.setdefault(r.get('system') or 'other', []).append(
            {'at': r.get('at') or '', 'text': r.get('text') or ''})
    for r in notes:
        groups.setdefault('vault', []).append(
            {'at': (r.get('when') or '')[11:16],
             'text': r.get('text') or '%-11s %s' % (r.get('action'), r.get('path'))})
    nopen = sum(len(g) for g in groups.values())

    out = []
    for sysk in ('vault', 'github', 'canvas', 'calendar', 'gmail', 'slack'):
        g = groups.pop(sysk, None)
        if g:
            out.append((sysk, g))
    out.extend(sorted(groups.items()))

    html_ = []
    if fl:
        html_.append('<div class="grp flags"><div class="grph">'
                     '<span class="nm warn">flags</span><span class="w">%d</span></div>%s'
                     '</div>'
                     % (len(fl),
                        ''.join('<div class="flag">%s</div>' % esc(x) for x in fl)))
    for sysk, g in out:
        g.sort(key=lambda r: r['at'], reverse=True)
        html_.append(
            '<div class="grp"><div class="grph"><span class="nm" %s>%s</span>'
            '<span class="w">%d</span></div>%s</div>'
            % (_style('--hue:%d' % hue(sysk)), esc(SYSNAME.get(sysk, sysk)), len(g),
               ''.join('<div class="qrow"><span class="qt">%s</span>'
                       '<span class="qx">%s</span></div>'
                       % (esc(r['at'][:5]), esc(r['text'])) for r in g)))
    if not html_:
        html_ = ['<p class="ok">Nothing outstanding &mdash; no open events, no flags.</p>']
    return nopen, len(fl), ''.join(html_)


SPARK_W, SPARK_H = 240.0, 40.0


def spark(samples, key, label, unit='%'):
    """One metric over 24 hours. A small multiple, not a third line on a shared
    chart: cpu, memory and disk are three different questions and putting them
    on one pair of axes would make them look comparable.

    **The y domain is 0-100 and fixed.** These are percentages of a capacity, and
    a sparkline auto-scaled to its own range turns 39.6%-40.1% of memory into an
    alarming climb. The trend question is answered by the delta printed beside
    the label instead -- a number that cannot be exaggerated by a scale.

    **The x domain is always the full 24 hours**, so a history that only goes
    back ten minutes draws ten minutes of line on the right and leaves the rest
    empty. That is the honest picture the first day the sampler runs.

    A gap longer than three sample intervals breaks the line rather than joining
    across it. `zipper-web` restarting is a normal event here, and a straight
    segment drawn over the hole would be invented data at exactly the moment
    someone is looking to see what happened.
    """
    now = time.time()
    pts = [(r['t'], r.get(key)) for r in samples if r.get(key) is not None]
    cur = pts[-1][1] if pts else None
    head = ('<span class="skl">%s</span><span class="skv">%s</span>'
            % (esc(label), '--' if cur is None else '%g%s' % (round(cur, 1), unit)))
    if len(pts) < 2:
        return ('<div class="spark"><div class="skh">%s</div>'
                '<p class="skempty">collecting &mdash; %d sample%s</p></div>'
                % (head, len(pts), '' if len(pts) == 1 else 's'))

    def xy(t, v):
        return (SPARK_W * max(0.0, 1 - (now - t) / box.WINDOW),
                SPARK_H * (1 - min(100.0, max(0.0, v)) / 100.0))

    segs, cur_seg = [], []
    prev_t = None
    for t, v in pts:
        if prev_t is not None and t - prev_t > box.SAMPLE_EVERY * 3:
            segs.append(cur_seg)
            cur_seg = []
        cur_seg.append('%.2f,%.2f' % xy(t, v))
        prev_t = t
    segs.append(cur_seg)

    first = pts[0][1]
    delta = cur - first
    span = (now - pts[0][0]) / 3600.0
    # "Over the last N hours" and not "over 24h" until there are 24 hours of it.
    trend = ('%+.1f%s in %s' % (delta, unit,
                                '%dh' % round(span) if span >= 1 else '%dm' % round(span * 60))
             if abs(delta) >= 0.05 else 'flat')
    ex, ey = xy(*pts[-1])
    hot = (cur or 0) >= 85
    return ('<div class="spark" data-spark="%s" data-now="%d">'
            '<div class="skh">%s<span class="skt">%s</span></div>'
            '<svg viewBox="0 0 %g %g" preserveAspectRatio="none" class="%s">'
            '<line class="gl" x1="0" y1="%g" x2="%g" y2="%g"/>'
            '%s<circle class="end" cx="%.2f" cy="%.2f" r="2.2"/>'
            '<line class="cross" x1="0" y1="0" x2="0" y2="%g" hidden/>'
            '</svg><div class="skx"><span>24h ago</span><span>now</span></div></div>'
            % (esc(json.dumps([[int(t), v] for t, v in pts])), int(now),
               head, esc(trend),
               SPARK_W, SPARK_H, 'hot' if hot else '',
               SPARK_H / 2, SPARK_W, SPARK_H / 2,
               ''.join('<polyline class="ln" points="%s"/>' % ' '.join(sg)
                       for sg in segs if len(sg) > 1),
               ex, ey, SPARK_H))


def system_panel():
    """The plan and the box, in one panel.

    Both answer "can I keep working right now", which is why they are one panel
    and not two: the session meter and the disk bar fail the same way, and the
    answer is the same shape.

    The usage meters are Anthropic's own numbers -- see `zipper.usage`; nothing
    on this box can compute them, and a locally-estimated meter that looked
    authoritative would be worse than none. The box's own numbers are the
    opposite case: they are entirely local, so they get a series rather than a
    bar, because "39%" is worth much less than "39% and falling".
    """
    u = usage.read()
    b = box.read()
    bits = []

    for m in u.get('meters', []):
        r = ''
        if m.get('resets'):
            try:
                t = datetime.datetime.fromisoformat(m['resets'].replace('Z', '+00:00'))
                r = t.astimezone().strftime('%a %H:%M')
            except Exception:
                r = ''
        bits.append('<div class="mt"><div class="mtl"><span>%s</span>'
                    '<span class="v">%s%%</span></div>'
                    '<div class="bar"><i class="%s" %s></i></div>'
                    '<div class="mtr">%s</div></div>'
                    % (esc(m['label']), esc('%g' % m['pct']),
                       'hot' if m['pct'] >= 80 else '',
                       _style('width:%.1f%%' % m['pct']),
                       'resets %s' % esc(r) if r else ''))
    if not u.get('meters'):
        bits.append('<p class="sub">usage: %s</p>'
                    % esc(u.get('error') or 'unavailable'))
    elif u.get('stale'):
        bits.append('<p class="sub">last good reading &mdash; %s</p>'
                    % esc(u.get('error') or 'refetch failed'))

    hist = box.history()
    mem, dsk = b.get('mem'), b.get('disk')
    bits.append('<div class="sparks">%s%s%s</div>'
                % (spark(hist, 'mem', 'memory'),
                   spark(hist, 'cpu', 'cpu'),
                   spark(hist, 'disk', 'disk')))
    bits.append('<p class="sub">%s of %s memory &middot; %s disk free &middot; '
                'load %.2f</p>'
                % (_gb(mem and mem['used']), _gb(mem and mem['total']),
                   _gb(dsk and (dsk['total'] - dsk['used'])), (b.get('load') or [0])[0]))

    bits.append('<p class="sub">up %s &middot; %d cpu</p>'
                % (_dur(b.get('uptime')), b.get('cpus') or 1))
    return ''.join(bits)


def _row(it, showat=True, showdue=False, pill=False):
    """One assignment or task. Shared by both list panels so the two read as
    one family: same tick, same title weight, same monospaced metadata."""
    title = plain(it['title'])
    if it.get('url'):
        title = '<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(it['url']), title)
    meta = []
    if showdue and it.get('due'):
        meta.append('<span class="%s">%s</span>'
                    % ('od' if it.get('overdue') else '', it['due'][5:]))
    if showat and it.get('at') and it['at'] not in ('', '23:59'):
        meta.append('<span class="at">%s</span>' % esc(it['at']))
    if it.get('points'):
        meta.append('%s pts' % esc(str(it['points'])))
    if it.get('elsewhere'):
        meta.append('on %s' % esc(it['elsewhere']))
    if it.get('overdue') and not showdue:
        meta.append('<span class="od">late</span>')
    # The day is the section heading in the Canvas panel, so without this the
    # course is nowhere on the row -- and which class a thing belongs to is most
    # of what makes a week legible at a glance.
    tag = ('<span class="pill" %s>%s</span>'
           % (_style('--hue:%d' % hue(it.get('tag'))), esc(it['tag']))
           if pill and it.get('tag') else '')
    # The description is the rest of what they wrote, kept off the title line and
    # **closed until the row is clicked**. A list is for finding the thing you
    # meant; the reasons are for after you have found it. Open, it shows in
    # full -- there is no second click, so there is nothing to truncate to.
    #
    # A task's description is always shown: they wrote it, and the title rule
    # means it is where the content deliberately went. A Canvas one is only
    # shown when it is short enough to be a summary -- those bodies run to
    # thousands of characters of course boilerplate, and two clamped lines of
    # "Submit your work using the template below" on twenty rows is the wall
    # this whole change is getting rid of. `/canvas` shows the full text.
    d = it.get('desc') or ''
    if it.get('source') == 'canvas' and len(d) > 140:
        d = ''
    desc = '<span class="rowdesc">%s</span>' % plain(d) if d else ''   # plain() escapes
    # A task opens even with no description: inside is the box for closing it
    # with a reason (closewhy.py).
    form = close_form(it)
    return ('<li class="row%s%s"><button class="tick%s" data-key="%s"%s>%s</button>'
            '<span class="rowbody"><span class="rowtitle">%s</span>%s%s'
            '<span class="rowmeta">%s</span></span>%s%s</li>'
            % (' crossed' if it.get('done') else '', ' has' if desc or form else '',
               ' ghost' if it.get('readonly') else '', esc(it['key']),
               ' disabled title="submitted in Canvas"' if it.get('submitted')
               else ' title="read-only: change it on GitHub"' if it.get('readonly') else '',
               '&#10003;' if it.get('done') else '', title, desc, form,
               ' &middot; '.join(meta), tag, del_button(it)))




def _day_state(day):
    day = day or core.TODAY.isoformat()
    today_iso = core.TODAY.isoformat()
    return day, today_iso, day == today_iso, datetime.date(*map(int, day.split('-')))


def day_label(day):
    day, _t, is_today, d = _day_state(day)
    return ('Today' if is_today else
            'Tomorrow' if d == core.TODAY + datetime.timedelta(days=1) else
            d.strftime('%A'))


def week_panel(day=None):
    """The week, a column down the left: selecting a day is a vertical gesture right
    beside the panels it changes."""
    day, today_iso, _is_today, _d = _day_state(day)
    wk = week_canvas(day)
    days = daystrip_days(day)
    wdays = []
    for i, dd in enumerate(days):
        items = [it for it in wk['days'][dd] if not it['done']]
        nmeet = len(today_split(dd)[1])
        dd_d = datetime.date(*map(int, dd.split('-')))
        # Counts only; meetings first and on their own line -- they are the fixed
        # points of a day, and stacking them keeps the column narrow.
        sub = []
        if nmeet:
            sub.append('<span>%d mtg</span>' % nmeet)
        if items:
            sub.append('<span>%d due</span>' % len(items))
        wdays.append('<a class="wd%s%s" href="/?day=%s"><b>%s</b>'
                     '<span class="num">%s</span><span class="sub">%s</span></a>'
                     % (' on' if dd == day else '', ' today' if dd == today_iso else '',
                        dd, DOW[i], dd_d.strftime('%d'),
                        ''.join(sub) or '<span>&mdash;</span>'))
    return ('<div class="panel" data-live="week"><div class="ph">week</div>'
            '<div class="wk">%s</div></div>' % ''.join(wdays))


def day_panel(day=None):
    """The selected day as a time grid."""
    day, _t, is_today, _d = _day_state(day)
    blocks, nowpct = _blocks(day, is_today)
    grid = []
    for m, p in _hours():
        # Every hour ruled, only every second labelled: seventeen labels is a stack
        # of numbers, not an axis.
        grid.append('<div class="hr%s" %s>%s</div>'
                    % ('' if (m // 60) % 2 == 0 else ' q', _style('top:%.3f%%' % p),
                       '<span>%02d</span>' % (m // 60) if (m // 60) % 2 == 0 else ''))
    if nowpct is not None:
        grid.append('<div class="nowline" %s></div>' % _style('top:%.3f%%' % nowpct))
    for b in blocks:
        e = b['ev']
        # A 30-minute block is ~16px tall: short blocks carry the title alone.
        meta = ('<div class="bm">%s</div>' % b['span']) if b['mins'] >= 45 else ''
        grid.append('<div class="blk%s%s" data-s="%d" data-e="%d" %s><div class="bt">%s</div>%s%s'
                    '<div class="acts">%s</div></div>'
                    % (' past' if b['past'] else '', ' live' if b['live'] else '',
                       b['s'], b['e'],
                       _style('--hue:%d' % b['hue'], 'top:%.3f%%' % b['top'],
                              '--h:%.3f%%' % b['h'], 'height:%.3f%%' % b['h'],
                              # Lanes tile the area after the hour gutter.
                              'left:calc(28px + (100%% - 32px) * %.5f)'
                              % (float(b['lane']) / b['nlanes']),
                              'width:calc((100%% - 32px) * %.5f - 3px)'
                              % (1.0 / b['nlanes'])),
                       esc(e['summary']), meta, _why(b['rec']),
                       _blk_acts(e, b['rec'])))
    if not blocks:
        grid.append('<p class="dayempty">nothing scheduled</p>')
    return ('<div class="panel day" data-live="day"><div class="ph">%s<span class="n">%d</span></div>'
            '<div class="pb fit"><div class="day" data-lo="%d" data-span="%d"%s>%s</div></div></div>'
            % (esc(day_label(day)), len(blocks), DAY_LO, SPAN,
               ' data-today' if is_today else '', ''.join(grid)))


def day_sections(day, wk, pred):
    """The week's work items by day, only days that have something (the week
    column already draws the week's shape). Shared by cards that list the week."""
    day, today_iso, _i, _d = _day_state(day)
    out = []
    for i, dd in enumerate(daystrip_days(day)):
        items = [it for it in wk['days'][dd] if pred(it)]
        if not items:
            continue
        dd_d = datetime.date(*map(int, dd.split('-')))
        out.append('<div class="grp%s"><div class="grph"><span class="nm%s">%s %s</span>'
                   '<span class="w">%d</span></div><ul>%s</ul></div>'
                   % (' sel' if dd == day else '',
                      ' dayhd' + (' on' if dd == today_iso else ''),
                      DOW[i], dd_d.strftime('%d'), len(items),
                      ''.join(_row(it, pill=True) for it in items)))
    return ''.join(out)


def project_groups(rows, by_score):
    """Tasks by project, three each, ordered by each project's most pressing item
    (volume should not outrank urgency); done work has no priority, so count."""
    byproj = {}
    for t in rows:
        byproj.setdefault(t['tag'] or 'unfiled', []).append(t)
    if by_score:
        order = sorted(byproj, key=lambda k: (-max(t['score'] for t in byproj[k]), k))
    else:
        order = sorted(byproj, key=lambda k: (-len(byproj[k]), k))
    out = []
    for tag in order:
        items = sorted(byproj[tag], key=lambda t: (-t['score'], t['due'] or '9999', t['title']))
        shown = ''.join(
            _row(t, showat=False, showdue=True).replace(
                '<li class="row', '<li class="row hid', 1) if n >= 3
            else _row(t, showat=False, showdue=True)
            for n, t in enumerate(items))
        extra = len(items) - 3
        out.append('<div class="grp"><div class="grph"><span class="nm" %s>%s</span>'
                   '<span class="w">%s%d</span></div><ul>%s</ul>%s</div>'
                   % (_style('--hue:%d' % hue(tag)), esc(tag),
                      'top 3 of ' if extra > 0 else '', len(items), shown,
                      '<button class="moretog"><span class="lbl"></span> '
                      '&middot; %d more</button>' % extra if extra > 0 else ''))
    return ''.join(out)


def queue_card():
    fl = flags()
    nqueue, nflags, queue_html = queue_panel(fl)
    return ('<div class="panel" data-live="queue"><div class="ph">queue%s<span class="n">%d</span></div>'
            '<div class="pb">%s</div></div>'
            % ((' <span class="warn">&middot; %d flag%s</span>'
                % (nflags, '' if nflags == 1 else 's')) if nflags else '',
               nqueue, queue_html))


def zipper_card():
    return ('<div class="panel" data-live="zipper"><div class="ph">zipper</div>'
            '<div class="pb">%s</div></div>' % (metrics_block() + system_panel()))


def page(day=None):
    """The whole page: the date, then the rows of cards the settings file names."""
    from . import cards
    day, _t, is_today, d = _day_state(day)
    label = day_label(day)
    body = ('<div class="wrap">%s'
            '<div class="head" data-live="head"><h1>%s</h1><span class="meta">%s</span>%s</div>'
            '%s</div>'
            % (NAV, esc(d.strftime('%A %d %B')), esc(label),
               '' if is_today else '<a class="back" href="/">back to today &rarr;</a>',
               cards.body(day)))
    state = '<script>window.__sig=%s;</script>' % json.dumps(live_sig(day))
    card_css, card_js = cards.assets()
    return _page('Zipper', CSS + CARD_CSS + card_css, body + state,
                 PAGE_JS + LIVE_JS + CARD_JS + card_js)


def claude_panel():
    """The Claude card: every conversation down the left, the terminal beside it.

    The element ids are what `TERM_JS` drives; the buttons start hidden and
    `drawTerm` decides which to show.
    """
    return ('<div class="panel termp" id="termcard"><div class="ph">claude'
            '<span id="termstate" class="n"></span><span class="tabs">'
            '<button id="termnew" class="tabb" hidden>new conversation</button>'
            '<button id="termfull" class="tabb" hidden>fullscreen</button>'
            '<a id="termpop" class="tabb" href="#" target="_blank" rel="noopener" hidden>pop out</a>'
            '</span></div><div class="pb"><div id="termbody">'
            '<aside id="chatside" hidden><div id="chatlist"></div></aside>'
            '<div id="termstart"></div><div id="termwrap"></div></div></div></div>')


def metrics_block():
    """The execution metrics: numbers built to be hard to game (Metrics/Metrics.md)."""
    try:
        sc, det = metrics.compute_score()
    except Exception as e:
        return '<p class="sub">metrics: %s</p>' % esc(str(e))
    cells = ''.join('<div class="em"><b>%s</b><span>%s</span></div>'
                    % (esc(str(sc[k])), esc(k.replace('_', ' ')))
                    for k in ('projects_drifting', 'tasks_open', 'tasks_overdue'))
    ignored = ', '.join(t for t, _ in det.get('ignored', []))
    return ('<div class="ems">%s</div>%s'
            % (cells, '<p class="sub">ignored a month: %s</p>' % esc(ignored) if ignored else ''))


def views_row():
    """Next tasks and ventures, from the saved queries. Full lists live under /views."""
    vb = views_blob()
    v = vb.get('views', {})
    return ('<div class="cols3">'
            '<div class="panel"><div class="ph">next tasks<span class="tabs">'
            '<a class="tabb" href="/views/now">all</a></span></div>'
            '<div class="pb">%s</div></div>'
            '<div class="panel"><div class="ph">ventures<span class="tabs">'
            '<a class="tabb" href="/views/ventures">all</a></span></div>'
            '<div class="pb">%s</div></div></div>'
            % (_view_html(v.get('next_actions'), compact=True),
               _view_html(v.get('scoreboard'), compact=True)))


def footer():
    """How old each input's data is, and the saved-query pages."""
    vb = views_blob()
    chips = ''.join('<span class="chip"><b>%s</b> %s</span>' % (esc(k), esc(ago(v)))
                    for k, v in sorted(freshness().items(), key=lambda kv: kv[0] != 'vault'))
    links = ' &middot; '.join('<a href="/views/%s">%s</a>' % (pg['key'], esc(pg['title']))
                              for pg in vb.get('pages', []))
    return '<footer class="foot"><div>%s</div><div class="vn">%s</div></footer>' % (chips, links)




