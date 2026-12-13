"""The desk's empty page: the plan, the box and what runs on it, at a glance.

A new conversation has nothing to show yet, so the space shows the numbers the
dashboard's zipper card does (`home.system_panel`) and what that card leaves
out: whether each process and container is up. Everything is read live and
nothing is written: like `zipper.box`, these are vital signs.

**Three sources, each allowed to fail alone.** The usage meters are Anthropic's
(`zipper.usage`, cached five minutes); the box is `/proc`; the containers come
from the host daemon's `containers` read, which needs no approval and announces
nothing. A zipper without a host socket simply has no containers section, and
a daemon that doesn't answer costs at most `HOST_TIMEOUT`, never a hung page.
"""
import datetime, json, os, re, threading, time

from .. import box, core, usage
from .render import esc

HOST_TIMEOUT = 4.0
HOST_TTL = 30.0
_HOST = {'at': 0.0, 'data': None}
_HOST_LOCK = threading.Lock()

# What each supervised child looks like in `ps`. nginx retitles itself, so its
# argv from `supervise._children` would never match.
_MARK = {'web': 'zipper.serve', 'nginx': 'nginx: master', 'bot': 'bot.discord_bot'}
SCHEDULE_STALE = 3 * 3600


def _gb(n):
    for unit, size in (('T', 1 << 40), ('G', 1 << 30), ('M', 1 << 20)):
        if n >= size:
            v = n / size
            return ('%.1f%s' if v < 10 else '%.0f%s') % (v, unit)
    return '%dK' % (n / 1024)


def _ago(secs):
    secs = max(0, int(secs))
    if secs >= 86400:
        return '%dd' % (secs // 86400)
    if secs >= 3600:
        return '%dh' % (secs // 3600)
    if secs >= 60:
        return '%dm' % (secs // 60)
    return '%ds' % secs


def _until(iso):
    """'Sat 20:39 (in 9h 27m)' -- the clock time and how far off it is, since
    "when can I work again" is asked both ways."""
    try:
        t = datetime.datetime.fromisoformat(iso.replace('Z', '+00:00')).astimezone()
    except Exception:
        return ''
    left = (t - datetime.datetime.now(t.tzinfo)).total_seconds()
    if left <= 0:
        return t.strftime('%a %H:%M')
    d, h, m = int(left // 86400), int(left % 86400 // 3600), int(left % 3600 // 60)
    rel = ('%dd %dh' % (d, h)) if d else ('%dh %dm' % (h, m)) if h else '%dm' % m
    return '%s (in %s)' % (t.strftime('%a %H:%M'), rel)


def _procs():
    """{marker: seconds running} for each supervised child found in /proc."""
    try:
        hz = os.sysconf('SC_CLK_TCK')
        btime = next(int(l.split()[1]) for l in open('/proc/stat') if l.startswith('btime'))
    except Exception:
        hz, btime = 100, None
    out = {}
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            cmd = open('/proc/%s/cmdline' % pid, 'rb').read().replace(b'\0', b' ').decode(
                'utf-8', 'replace')
            start = int(open('/proc/%s/stat' % pid).read().rsplit(')', 1)[1].split()[19])
        except Exception:
            continue
        for name, mark in _MARK.items():
            if mark in cmd and name not in out:
                out[name] = time.time() - (btime + start / hz) if btime else None
    return out


def _expected():
    """The children `zipper run` would start here, so a bot that isn't
    configured shows as absent rather than down."""
    try:
        from .. import supervise
        return [c.name for c in supervise._children()]
    except Exception:
        return ['web']


def _schedule():
    try:
        st = json.load(open(os.path.join(core.INBOX, 'schedule.json')))
        last = max(datetime.datetime.fromisoformat(v) for v in st.values())
    except Exception:
        return None
    return (datetime.datetime.now() - last).total_seconds()


def services():
    """[(name, ok, detail)] for this zipper's own processes."""
    running = _procs()
    rows = []
    for name in _expected():
        up = running.get(name, False)
        if up is False:
            rows.append((name, False, 'not running'))
        else:
            rows.append((name, True, 'up %s' % _ago(up) if up is not None else 'up'))
    age = _schedule()
    if age is None:
        rows.append(('schedule', False, 'never ran'))
    else:
        rows.append(('schedule', age < SCHEDULE_STALE, 'last job %s ago' % _ago(age)))
    return rows


def containers():
    """[(name, state, detail)] from the host, state 'ok' | 'warn' | 'down'; None
    when the host can't be asked. Cached: every open desk tab polls."""
    with _HOST_LOCK:
        if _HOST['data'] is not None and time.time() - _HOST['at'] < HOST_TTL:
            return _HOST['data']
    try:
        from scoops.host import call
        res = call('containers', timeout=HOST_TIMEOUT)
    except Exception as e:
        res = {'ok': False, 'error': str(e)}
    if not res.get('ok'):
        data = {'error': res.get('error') or 'no answer'}
    else:
        data = {'rows': _parse_ps(res.get('output') or ''), 'units': _units(call)}
    with _HOST_LOCK:
        _HOST.update(at=time.time(), data=data)
    return data


def _units(call):
    """The host's systemd services this zipper may ask about, from `verbs`.
    A unit the host doesn't have shows as absent, not down."""
    try:
        v = call('verbs', timeout=HOST_TIMEOUT).get('output') or ''
        names = re.search(r'service\.status\|logs\|restart <([^>]*)>', v).group(1).split('|')
    except Exception:
        return []
    rows = []
    for n in filter(None, names):
        try:
            out = call('service.status', [n], timeout=HOST_TIMEOUT).get('output') or ''
        except Exception:
            continue
        m = re.search(r'Active:\s*(\S+)\s*(\([^)]*\))?(?:\s*since [^;]*;\s*(.*))?', out)
        if 'could not be found' in out or not m:
            continue
        state = 'ok' if m.group(1) == 'active' else 'down'
        since = (m.group(3) or '').strip()
        if state == 'ok' and since.endswith(' ago'):
            detail = 'up ' + since[:-4]
        else:
            detail = ' '.join(x for x in (m.group(1), m.group(2) or '') if x)
        rows.append((n, state, detail))
    return rows


def _parse_ps(output):
    rows = []
    for line in output.splitlines():
        parts = line.split('\t')
        if len(parts) < 2:
            continue
        name, status = parts[0], parts[1]
        low = status.lower()
        if low.startswith('up'):
            state = 'warn' if 'unhealthy' in low else 'ok'
        elif low.startswith('restarting'):
            state = 'warn'
        else:
            # `docker stop` ends a container with 0, 143 (SIGTERM) or 137 (killed
            # after the grace period): someone turned it off. Any other code is
            # a crash, and that is what red is for.
            m = re.match(r'exited \((\d+)\)', low)
            state = 'off' if m and m.group(1) in ('0', '137', '143') else 'down'
        rows.append((name, state, re.sub(r'^Exited \(\d+\)', 'Stopped', status)
                     if state == 'off' else status))
    rows.sort(key=lambda r: ({'down': 0, 'warn': 1, 'ok': 2, 'off': 3}[r[1]], r[0]))
    return rows


def _dot(state):
    return '<i class="dot %s"></i>' % {True: 'ok', False: 'down'}.get(state, state)


def html():
    out = []
    u = usage.read()
    meters = []
    for m in u.get('meters', []):
        pct = float(m.get('pct') or 0)
        meters.append('<div class="st-m"><div class="st-ml"><span>%s</span><b>%g%%</b></div>'
                      '<div class="st-bar"><i class="%s" style="width:%.1f%%"></i></div>'
                      '<div class="st-sub">%s</div></div>'
                      % (esc(m.get('label', '')), round(pct, 1), 'hot' if pct >= 80 else '',
                         min(pct, 100), esc('resets ' + _until(m['resets']))
                         if m.get('resets') else ''))
    if not meters:
        meters.append('<p class="st-sub">usage: %s</p>' % esc(u.get('error') or 'unavailable'))
    elif u.get('stale'):
        meters.append('<p class="st-sub">last good reading &mdash; %s</p>'
                      % esc(u.get('error') or 'refetch failed'))
    out.append('<section><h4>Plan</h4>%s</section>' % ''.join(meters))

    b = box.read()
    mem, dsk = b.get('mem') or {}, b.get('disk') or {}
    vit = []
    for label, pct, sub in (
            ('cpu', b.get('cpu'), 'load %.2f &middot; %d cpu' % ((b.get('load') or [0])[0],
                                                                b.get('cpus') or 1)),
            ('memory', mem.get('pct'), '%s of %s' % (_gb(mem.get('used', 0)),
                                                     _gb(mem.get('total', 0)))),
            ('disk', dsk.get('pct'), '%s free of %s' % (_gb(dsk.get('total', 0) - dsk.get('used', 0)),
                                                        _gb(dsk.get('total', 0))))):
        p = float(pct or 0)
        vit.append('<div class="st-m"><div class="st-ml"><span>%s</span><b>%s</b></div>'
                   '<div class="st-bar"><i class="%s" style="width:%.1f%%"></i></div>'
                   '<div class="st-sub">%s</div></div>'
                   % (label, '--' if pct is None else '%.0f%%' % p,
                      'hot' if p >= 85 else '', min(p, 100), sub))
    up = b.get('uptime')
    out.append('<section><h4>VPS%s</h4>%s</section>'
               % (' <span>up %s</span>' % _ago(up) if up else '', ''.join(vit)))

    row = lambda n, st, d: ('<div class="st-r">%s<span>%s</span><em>%s</em></div>'
                            % (_dot(st), esc(n), esc(d)))
    c = containers()
    svc = ''.join(row(*r) for r in services())
    if c.get('units'):
        svc += '<h5>host</h5>' + ''.join(row(*r) for r in c['units'])
    out.append('<section><h4>Services</h4>%s</section>' % svc)
    if 'rows' in c:
        n_ok = sum(1 for r in c['rows'] if r[1] == 'ok')
        n_off = sum(1 for r in c['rows'] if r[1] == 'off')
        out.append('<section class="wide"><h4>Containers <span>%d of %d up%s</span></h4>'
                   '<div class="st-cols">%s</div></section>'
                   % (n_ok, len(c['rows']) - n_off,
                      ' &middot; %d stopped' % n_off if n_off else '', ''.join(row(*r) for r in c['rows'])))
    elif not str(c.get('error', '')).startswith('no host connection'):
        out.append('<section class="wide"><h4>Containers</h4><p class="st-sub">host: %s</p>'
                   '</section>' % esc(c['error']))
    return '<div class="stats">%s</div>' % ''.join(out)


CSS = r"""
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px 18px;align-items:start;text-align:left;margin:28px auto 0;max-width:780px}
.stats .wide{grid-column:1/-1}
.st-cols{columns:220px;column-gap:28px}
.st-cols .st-r{break-inside:avoid}
.stats h5{margin:8px 0 2px;font-size:11px;font-weight:normal;color:var(--dim)}
.stats section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px 6px}
.stats h4{margin:0 0 8px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);display:flex;justify-content:space-between}
.stats h4 span{text-transform:none;letter-spacing:0}
.st-m{margin:0 0 10px}
.st-ml{display:flex;justify-content:space-between;font-size:13px;color:var(--fg)}
.st-bar{height:6px;background:var(--line);border-radius:3px;overflow:hidden;margin:3px 0 2px}
.st-bar i{display:block;height:100%;background:var(--ok)}
.st-bar i.hot{background:var(--warn)}
.st-sub{font-size:12px;color:var(--dim);margin:0}
.st-r{display:flex;align-items:center;gap:8px;font-size:13px;padding:3px 0;color:var(--fg)}
.st-r span{flex:none}
.st-r em{font-style:normal;color:var(--dim);font-size:12px;margin-left:auto;text-align:right;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dot{width:8px;height:8px;border-radius:50%;flex:none;background:var(--dim)}
.dot.ok{background:var(--ok)}.dot.warn{background:var(--warn)}.dot.down{background:#c0392b}.dot.off{background:none;border:1.5px solid var(--dim)}
"""
