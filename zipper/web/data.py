"""What the panels are made of.

Calendar days, Canvas items, tasks and their ranking, and the flags. Reads
what the engine already wrote; owns none of it.

Split out of `zipper/serve.py` on 2026-09-07. That file had grown to 2,788
lines, which meant no part of it could be read without loading all of it.
"""
from .base import *
from .base import core, inputs, conversations, events, gh, ics, metrics, usage


# ---------------------------------------------------------------- data

def _d(iso):
    try:
        return datetime.date(*map(int, iso[:10].split('-')))
    except Exception:
        return None

EVENT_KEYS = ('date', 'time', 'label', 'summary', 'loc', 'done', 'start', 'end', 'uid')


def upcoming(days=10):
    """Event rows from today through `days` ahead, from every input."""
    horizon = (core.TODAY + datetime.timedelta(days=days)).isoformat()
    rows = [{k: e[k] for k in EVENT_KEYS}
            for e in inputs.timeline(core.TODAY.isoformat(), horizon)]
    rows.sort(key=lambda r: (r['date'], r['time'] or '00:00'))
    return rows


def day_events(day):
    """Every event row on one date. `upcoming()` starts at today, so it cannot
    look backwards; the day arrows need to."""
    rows = [{k: e[k] for k in EVENT_KEYS + ('url',)} for e in inputs.timeline(day, day)]
    rows.sort(key=lambda r: (r['time'] or '00:00', r['summary']))
    return rows


def today_split(day=None):
    """One day, split the way it reads: things with a clock on the right,
    things merely due on the left. All-day items strike through when submitted;
    timed ones strike through once the clock has passed — but only on today,
    since 'already happened' is meaningless on a day they are looking ahead to."""
    day = day or core.TODAY.isoformat()
    is_today = day == core.TODAY.isoformat()
    now = datetime.datetime.now().strftime('%H:%M')
    allday, timed = [], []
    for e in day_events(day):
        if e['time']:
            e['past'] = is_today and e['time'] < now
            timed.append(e)
        else:
            allday.append(e)
    return allday, timed


def work_items():
    """Every input's work items. Cross-offs are already applied by the input that
    owns them -- reading an input's store directly is how a crossed-off
    assignment once came back as outstanding."""
    return inputs.work()


def class_notes():
    """Two maps over the class notes: code -> note title, and note title -> course id.

    Both mappings already exist as the `code:` and `canvas_course_id:` fields, so
    the note a course's work belongs to -- and the Canvas course a task about a
    class points at -- are derivable rather than hand-maintained twice. Nothing
    guesses: a course note missing either field simply gets no link.
    """
    by_code, course_of = {}, {}
    # Every `type: class` note, wherever it lives (`School/`, an archived term).
    for p in core.iter_notes():
        fm = dict(core.read_note(p)[0])
        if fm.get('type') != 'class':
            continue
        title = core.title_of(p)
        if fm.get('code'):
            by_code[str(fm['code']).strip()] = title
        if fm.get('canvas_course_id'):
            course_of[title] = str(fm['canvas_course_id']).strip()
    return by_code, course_of


def outstanding():
    return [w for w in work_items()
            if not w['done'] and w['due'] >= core.TODAY.isoformat()]


def monday_of(day=None):
    """The Monday of the week containing `day`. Weeks here are Monday-Sunday."""
    d = _d(day) if isinstance(day, str) else (day or core.TODAY)
    d = d or core.TODAY
    return d - datetime.timedelta(days=d.weekday())


def week_canvas(monday=None):
    """Every Canvas item due in one Monday-Sunday week, bucketed by day.

    Everything Canvas lists is shown, submitted and crossed-off included --
    those render struck through rather than disappearing. A week that hid what
    was already handed in would read as a lighter week than it was, and the
    vanishing row is exactly the ambiguity the cross-off mechanism exists to
    remove. `carried` is separate: unfinished work due *before* this Monday,
    which is still outstanding and belongs in the week they are looking at.
    """
    mon = monday if isinstance(monday, datetime.date) else monday_of(monday)
    sun = mon + datetime.timedelta(days=6)

    def row(w):
        it = {k: w[k] for k in ('source', 'title', 'due', 'at', 'tag', 'url', 'points',
                                'next', 'elsewhere', 'desc', 'kind', 'links', 'course',
                                'submitted', 'done')}
        it['score'] = priority(it)
        it['overdue'] = bool(it['due'] < core.TODAY.isoformat() and not it['done'])
        it['key'] = w['key']
        return it

    days = {(mon + datetime.timedelta(days=i)).isoformat(): [] for i in range(7)}
    carried = []
    for w in work_items():
        d = w['due']
        if d in days:
            days[d].append(row(w))
        elif d < mon.isoformat() and not w['done']:
            carried.append(row(w))
    for v in days.values():
        v.sort(key=lambda i: (i['done'], i['at'] or '99:99', i['title']))
    carried.sort(key=lambda i: (i['due'], i['title']))
    return {'monday': mon.isoformat(), 'sunday': sun.isoformat(),
            'days': days, 'carried': carried}


def week_worklist(monday=None):
    """The list the extension draws in Canvas' sidebar. One week, Canvas only.

    Deliberately not `ranked()`, which answers the dashboard's question: what is
    most pressing across everything, coursework and self-reported tasks
    together, cut at ten. Inside Canvas the question is narrower because the
    surroundings have already answered half of it -- they are looking at a course
    tool, about this week, and a `Tasks/` line about emailing a coffee shop has
    no business in a sidebar they opened to see assignments.

    Built on `week_canvas` rather than a second date filter so that "this week"
    means one thing in the vault. Carried work leads: unfinished work due before
    Monday is this week's problem whatever its own due date says.
    """
    wk = week_canvas(monday)
    items = []
    for it in wk['carried']:
        it['carried'] = True
        items.append(it)
    for day in sorted(wk['days']):
        items.extend(wk['days'][day])
    for it in items:
        # Submitted and crossed-off are two routes to the same display: the row
        # stays and goes quiet. A row that vanished would be indistinguishable
        # from the cross-off having failed, which is the ambiguity the whole
        # mechanism exists to remove.
        it['done'] = bool(it['done'] or it.get('submitted'))
    return {'items': items, 'monday': wk['monday'], 'sunday': wk['sunday']}


def worklist_at(offset=0):
    """`week_worklist` for the week `offset` weeks from this one.

    The Canvas panel steps between weeks by naming an offset; the server turns
    it into a Monday so the panel and the dashboard can't disagree about where
    a week starts. `offset` comes back so a slow reply can be matched to the
    step that asked for it.
    """
    mon = monday_of() + datetime.timedelta(weeks=int(offset))
    out = week_worklist(mon)
    if offset:
        # Carried work belongs to the week being lived. Shown on next week it
        # would list this week's open work twice; on a past week it would list
        # what was late *then*, which no longer means anything.
        out['items'] = [i for i in out['items'] if not i.get('carried')]
    out['offset'] = int(offset)
    return out


def task_text(raw):
    """Exactly the engine's normalisation, so the dashboard, ledger and queue all
    key a task the same way. A naive character class stops inside [[Note]] and
    leaves a trailing ']]' on every task that names a project."""
    t = re.sub(r'\[[a-z_]+::\s*(?:\[\[[^\]]+\]\]|[^\]]*)\]', '', raw)
    return re.sub(r'#\w+', '', t).strip()


def open_tasks():
    """Unticked `Tasks/` lines, with their descriptions.

    **A task is a title and, optionally, a description.** The title is the line
    itself and is meant to be short -- five to ten words, the action and nothing
    else. Anything that explains, qualifies or evidences it goes on indented
    continuation lines underneath, which markdown already treats as part of the
    list item, so Obsidian and the dashboard read the same file the same way::

        - [ ] Email three coffee shops the demo link [project:: [[My App]]]
          Nobody has ever verified the purchase flow end to end.

    The rule is about being able to *see* the list. A title carrying its own
    justification is unreadable at a glance, and a list of forty of them is a
    wall -- which is what this file used to produce.

    A continuation line is anything indented that is not itself a checkbox. A
    nested `- [ ]` stays a task of its own; that is the one shape this must not
    swallow.
    """
    out = []
    for p in sorted(glob.glob(os.path.join(core.VAULT, 'Tasks', '*.md'))):
        cur = None
        ro = generated(p)
        for line in core.defenced(open(p, encoding='utf-8')):
            m = core.TASK_RE.match(line)
            if m:
                cur = None
                if m.group(1).lower() == 'x':
                    continue
                raw = m.group(2)
                due = re.search(r'\[due::\s*(\d{4}-\d{2}-\d{2})\]', raw)
                proj = re.search(r'\[project::\s*\[\[([^\]]+)\]\]', raw)
                # Every note the line names, `project::` first and no duplicates.
                # A task is often about one project and done with another team's
                # work, and linking only `project::` sent the one about five CSE
                # 423 documents to a project note. What they wrote down is the
                # evidence; nothing here infers a link they did not type.
                links = [proj.group(1)] if proj else []
                for n in re.findall(r'\[\[([^\]|#]+)', raw):
                    n = n.strip()
                    if n and n not in links:
                        links.append(n)
                issue = re.search(r'\[issue::\s*([\w.-]+/[\w.-]+)#(\d+)\]', raw)
                cur = {'text': task_text(raw), 'desc': '',
                       'readonly': ro,
                       'url': ('https://github.com/%s/issues/%s' % issue.groups()
                               if issue else ''),
                       'due': due.group(1) if due else '',
                       'project': proj.group(1) if proj else '',
                       'links': links,
                       'next': '#next' in raw,
                       'overdue': bool(due and due.group(1) < core.TODAY.isoformat())}
                out.append(cur)
                continue
            if cur is None:
                continue
            if not line.strip():
                cur = None                      # a blank line ends the item
                continue
            if not line[:1].isspace():
                cur = None                      # back at the margin: not ours
                continue
            cur['desc'] = (cur['desc'] + ' ' + task_text(line.strip())).strip()
    return out


def priority(it):
    """Deliberately simple and explainable — urgency, then a little weight.

    Not a metric anyone is scored on, just a sort order. Kept legible so a
    surprising position can be argued with rather than trusted.
    """
    d = _d(it['due']) if it['due'] else None
    days = (d - core.TODAY).days if d else None
    base = ({None: 5}.get(days) if days is None else
            100 if days < 0 else 70 if days == 0 else 55 if days == 1 else
            40 if days <= 3 else 25 if days <= 7 else 10)
    bonus = 12 if it.get('next') else 0
    pts = it.get('points') or 0
    bonus += 8 if pts >= 100 else 4 if pts >= 50 else 0
    if it['source'] == 'canvas':
        bonus += 3                      # somebody else set this deadline
    return base + bonus


def ranked(limit=10):
    """Canvas work and self-reported tasks in one list, most pressing first."""
    items = []
    _, course_of = class_notes()
    # Not `outstanding()`: crossed-off work stays on this list and sinks,
    # rather than disappearing from it. A struck-through row is them seeing their
    # own decision reflected back; a row that vanishes is indistinguishable from
    # the cross-off having failed, which is the complaint this whole mechanism
    # exists to answer.
    for w in work_items():
        if w['submitted'] or w['due'] < core.TODAY.isoformat():
            continue
        # `desc` is the assignment body. It is the answer to "what even is this"
        # -- a title says when a thing is due and nothing about what the work is,
        # which is how six team documents read as nine personal essays.
        it = {k: w[k] for k in ('source', 'title', 'due', 'tag', 'url', 'points', 'next',
                                'elsewhere', 'desc', 'kind', 'links', 'course', 'key')}
        it['done'] = w['done_by_hand']
        items.append(it)
    for t in open_tasks():
        items.append({'source': 'task', 'title': t['text'], 'due': t['due'],
                      'tag': t['project'], 'url': t['url'], 'points': 0,
                      'readonly': t['readonly'],
                      'desc': t['desc'], 'kind': '', 'links': t['links'],
                      # Canvas assignments are what a class-backed task is
                      # actually about, so the course page is the link it wants
                      # -- the note is context, not the work.
                      'course': course_of.get(t['project'], ''),
                      'next': t['next'], 'done': False})
    for it in items:
        it['score'] = priority(it)
        it['overdue'] = bool(it['due'] and it['due'] < core.TODAY.isoformat())
        it['key'] = override_key(it)
    # Crossed-off work sinks, whatever it scores. The partition this replaces was undone
    # by the sort on the very next line, so a struck-through row kept its place at the top
    # and spent a slot in the top ten on something already handled — which reads from the
    # browser as the cross-off not having worked.
    items.sort(key=lambda i: (i['done'], -i['score'], i['due'] or '9999', i['title']))
    return items[:limit], items


def override_key(it):
    """The name the browser sends back to cross something off.

    An input's work item carries its own key, minted by the input that owns the
    cross-off store (`<input>:...`), so a key made here is the one looked up there.
    """
    if it['source'] != 'task':
        return it['key']
    # `|` is the delimiter, and a project link may legitimately carry an alias --
    # `[project:: [[Others#Mercy|Mercy]]]` captures as `Others#Mercy|Mercy` and
    # puts a second delimiter in the key. `toggle_done` then splits on the first
    # one and looks for a task called "Mercy|Buy Mercy a birthday present",
    # which exists nowhere, so the tick box silently does nothing. Keep the link
    # target and drop the display alias.
    return 'task:%s|%s' % (str(it['tag'] or '').split('|')[0], it['title'])

def generated(p):
    """A Tasks/ file a scoop writes (`generated: <scoop>` in its frontmatter). Its
    source owns the checkboxes, so nothing here may tick, untick or delete them."""
    try:
        head = open(p, encoding='utf-8').read(600)
    except OSError:
        return ''
    if not head.startswith('---'):
        return ''
    m = re.search(r'^generated:\s*(\S+)\s*$', head.split('\n---', 1)[0], re.M)
    return m.group(1) if m else ''


def toggle_done(key):
    """Cross something off by hand.

    A task is ticked in its own markdown file, so the vault stays the source of
    truth and the ledger sees the close. Canvas cannot be written to, so those
    live in overrides.json and are purely a display override.
    """
    if key.startswith('task:'):
        p, lines, i = _find_task(key)
        if p is None:
            return {'ok': False, 'error': 'task not found'}
        if generated(p):
            return {'ok': False, 'error': 'read-only: change it on %s' % generated(p)}
        done = core.TASK_RE.match(lines[i]).group(1).lower() == 'x'
        lines[i] = lines[i].replace('[x]' if done else '[ ]',
                                    '[ ]' if done else '[x]', 1)
        open(p, 'w', encoding='utf-8').write('\n'.join(lines))
        return {'ok': True, 'where': os.path.basename(p), 'done': not done}
    state = inputs.toggle(key)
    if state is None:
        return {'ok': False, 'error': 'no input owns %r' % key.split(':', 1)[0]}
    return {'ok': True, 'where': key.split(':', 1)[0], 'done': state}


def _find_task(key):
    """(path, raw lines, index) of the task a `task:` key names, or Nones.

    Matched on the *defenced* copy, so a checkbox in a code block is never a
    hit, but the lines returned are the raw ones: writing the defenced copy back
    would blank every fenced block in the file.
    """
    title = key.split('|', 1)[1]
    for p in sorted(glob.glob(os.path.join(core.VAULT, 'Tasks', '*.md'))):
        raw = open(p, encoding='utf-8').read().split('\n')
        for i, line in enumerate(core.defenced(raw)):
            m = core.TASK_RE.match(line)
            if m and task_text(m.group(2)) == title:
                return p, raw, i
    return None, None, None


def delete_task(key):
    """Remove a task and its indented description from its markdown file.

    For a task they will not do, or one that is finished but not by them -- the
    two cases a tick would misstate. The ledger sees the line vanish while the
    task count falls and records it as `dropped_on`, never as a completion, so
    deleting cannot pass for getting things done.
    """
    if not key.startswith('task:'):
        return {'ok': False, 'error': 'only tasks can be deleted'}
    p, lines, i = _find_task(key)
    if p is None:
        return {'ok': False, 'error': 'task not found'}
    if generated(p):
        return {'ok': False, 'error': 'read-only: change it on %s' % generated(p)}
    j = i + 1
    while j < len(lines) and lines[j].strip() and lines[j][:1] in (' ', '\t') \
            and not core.TASK_RE.match(lines[j]):
        j += 1
    del lines[i:j]
    open(p, 'w', encoding='utf-8').write('\n'.join(lines))
    return {'ok': True, 'where': os.path.basename(p)}

def close_task(key, reason):
    """Tick a task and write why under it: the dashboard's close-with-a-reason.

    The reason goes below the task's description, so the file keeps what was
    asked and how it was answered together, and a queue row asks the next pass
    to carry it into the notes it decides -- "Mini Charlotte will take all my
    hours unless Orbitscape is allowed to" belongs on the lab and project notes,
    not only under a ticked box.
    """
    from .closewhy import reason_line
    from .feed import publish
    if not key.startswith('task:'):
        return {'ok': False, 'error': 'only tasks can be closed with a reason'}
    if not ' '.join(str(reason or '').split()):
        return {'ok': False, 'error': 'no reason given'}
    p, lines, i = _find_task(key)
    if p is None:
        return {'ok': False, 'error': 'task not found'}
    if generated(p):
        return {'ok': False, 'error': 'read-only: change it on %s' % generated(p)}
    m = core.TASK_RE.match(lines[i])
    if m.group(1).lower() == 'x':
        return {'ok': False, 'error': 'already ticked'}
    lines[i] = lines[i].replace('[ ]', '[x]', 1)
    j = i + 1
    while j < len(lines) and lines[j].strip() and lines[j][:1] in (' ', '\t') \
            and not core.TASK_RE.match(lines[j]):
        j += 1
    line = reason_line(reason)
    lines.insert(j, line)
    tmp = '%s.%d.tmp' % (p, os.getpid())
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))
    os.replace(tmp, p)
    title = key.split('|', 1)[1]
    publish('diff', 'closed      "%s"  %s  (%s)'
            % (title, line.strip(), os.path.relpath(p, core.VAULT)),
            system='tasks', action='edit', who='operator',
            when=datetime.datetime.now().isoformat(timespec='minutes'))
    return {'ok': True, 'where': os.path.basename(p)}


def flags():
    try:
        return json.load(open(os.path.join(core.INBOX, 'queue.json'), encoding='utf-8')).get('flags', [])
    except Exception:
        return []


def content_sig():
    """Hash of what the page shows, excluding fetch timestamps."""
    import hashlib
    h = hashlib.sha1()
    for e in upcoming():
        h.update(('%s|%s|%s|%s' % (e['date'], e['time'], e['summary'], e['done'])).encode())
    for r in outstanding():
        h.update(('%s %s|%s' % (r['due'], r['at'], r['title'])).encode())
    for t in open_tasks():
        h.update(('%s|%s' % (t['text'], t['due'])).encode())
    for x in flags():
        h.update(x.encode())
    return h.hexdigest()[:12]
