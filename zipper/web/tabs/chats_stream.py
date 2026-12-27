"""How a conversation is drawn on the desk: messages, and blocks for the work between them.

Tool calls in a row collapse into one **command block** ("Ran 6 commands · read 2
files"), because a turn is mostly tools and the words are what he reads. Two
kinds of work get a block of their own, since he wants to see them at a glance:

- **Tests**: a command that runs a test suite, summarised as passed or failed.
- **Code review**: `zipper code review`. The block follows the review job
  (`/api/desk/review`) and draws the tester's own transcript inside it, with the
  same blocks, live, until the verdict.
- **Secrets**: `zipper secret NAME --discord`, drawn as a private form
  (`chats_secret.py`) so he can answer on the desk as well as in Discord.
- **Agents**: each `Agent` call, following the subagent's own transcript
  (`chats_agents.py`).

A prompt zipper wrote rather than him (a pass, a topic run or check, a peer's report,
a wakeup, a review verdict: `desk_origin.py`) is a collapsed block under a one-line
title, and any words of his inside it follow as his message. This script runs before the chat script and, inside its functions, uses its
`$`, `api`, `esc` and `md`.
"""
from .chats_agents import AGENT_CSS, AGENT_JS
from .chats_secret import SECRET_CSS, SECRET_JS

STREAM_CSS = r"""
.blk{margin:8px 0;font-size:13.5px;color:var(--dim);border:1px solid var(--line);border-radius:8px;background:var(--card);padding:0 12px}
.blk > summary{cursor:pointer;list-style:none;padding:7px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.blk > summary::-webkit-details-marker{display:none}
.blk > summary::before{content:'›';display:inline-block;width:1.1em;font-weight:700;color:var(--dim);transition:transform .12s}
.blk[open] > summary::before{transform:rotate(90deg)}
.blk > summary:hover b{text-decoration:underline;text-decoration-color:var(--line)}
.blk > summary b{color:var(--fg);font-weight:600}
.blk.err{border-color:color-mix(in srgb,var(--warn) 45%,var(--line))}
.blk.err > summary b,.blk .bad{color:var(--warn)}
.blk .good{color:var(--ok)}
.blk .live{color:var(--ok)}
.blk > .body{border-top:1px solid var(--line);padding:6px 0 8px}
.blk > .body > .tool{padding:2px 0}
.blk.review .tester{max-height:70vh;overflow-y:auto}
.blk.review .tester .msg{font-size:14px;color:var(--fg)}
.blk.review .detail{white-space:pre-wrap;font:12px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--fg)}
.blk.sys{background:var(--me)}
.blk.sys > .body{color:var(--fg);font-size:14px}
.edge{text-align:center;color:var(--dim);font-size:12px;padding:6px 0 2px}
""" + AGENT_CSS + SECRET_CSS

STREAM_JS = r"""
const IMG = /\.(png|jpe?g|gif|webp|bmp)$/i;
const TEST_RE = /\bunittest\b|\bpytest\b|\b(npm|yarn|pnpm)\s+(run\s+)?test\b|\bjest\b|\bvitest\b|\bgo test\b|\bcargo test\b|\bxcodebuild\b[^|;&]*\btest\b/;
const REVIEW_RE = /\bzipper code review\b|\bpython3 -m zipper code review\b/;
// How a run of tools reads: "Ran 4 commands, read 2 files, made 1 edit".
const VERB = {Bash: ['Ran', 'command', 'commands'], Read: ['Read', 'file', 'files'], Edit: ['Made', 'edit', 'edits'],
  Write: ['Wrote', 'file', 'files'], Grep: ['Searched', 'time', 'times'], Glob: ['Searched', 'time', 'times'],
  Agent: ['Ran', 'agent', 'agents'], Task: ['Ran', 'agent', 'agents'], WebFetch: ['Fetched', 'page', 'pages'],
  WebSearch: ['Searched the web', 'time', 'times']};
function phrase(name, c){ const v = VERB[name] || ['Used', name, name]; return v[0] + ' ' + c + ' ' + (c === 1 ? v[1] : v[2]); }

function userBody(el, text){
  text.replace(/^\u{1F5A5}️?\s*/u, '').split('\n').forEach((line, i, all) => {
    if (line.startsWith(ATTACH)) {
      const p = line.slice(ATTACH.length).trim(), src = '/api/files/raw?abs=' + encodeURIComponent(p);
      if (IMG.test(p)) { const im = document.createElement('img'); im.className = 'att'; im.src = src; im.onclick = () => openAbs(p); el.appendChild(im); }
      else { const a = document.createElement('code'); a.className = 'path'; a.dataset.p = p; a.textContent = p.split('/').pop(); el.appendChild(a); el.appendChild(document.createTextNode('\n')); }
    } else el.appendChild(document.createTextNode(line + (i < all.length - 1 ? '\n' : '')));
  });
}

function block(cls, html){
  const d = document.createElement('details'); d.className = 'blk ' + cls;
  d.innerHTML = '<summary>' + html + '</summary><div class="body"></div>';
  return d;
}

function toolEl(it){
  const el = document.createElement('details'); el.className = 'tool';
  el.innerHTML = '<summary>▸ <b>' + esc(it.name) + '</b> ' + esc(it.summary) + '</summary><pre>' + esc(it.input) + '</pre>';
  el.dataset.done = '';
  return el;
}

// One conversation (or a tester's or agent's run) drawn into `root`. `brief`
// (true, or what to call it) draws the first message as the brief it was handed.
class Stream {
  constructor(root, brief){ this.root = root; this.tools = {}; this.group = null; this.brief = brief; }
  reset(){ this.root.innerHTML = ''; this.tools = {}; this.group = null; this.seen = false; this.report = ''; }
  add(it){
    if (it.kind === 'handback') { this.lastUser = null; return agentHandback(it) || this.sysBlock('An agent reported back', md(it.text)); }
    // A background task ending: an agent block takes it; anything else is drawn as before.
    if (it.kind === 'notify') { if (agentNotify(it)) return; it = {kind: 'user', text: it.text, wake: true}; }
    // `lastUser` only spans back-to-back user rows (the queued copy, then the
    // turn's own): anything drawn in between means a repeat is a new message.
    if (it.kind !== 'user') this.lastUser = null;
    if (it.kind === 'result') return this.result(it);
    if (it.kind === 'tool') return this.tool(it);
    this.group = null;
    if (it.kind === 'file') return this.sent(it);
    if (it.kind === 'user') return this.user(it);
    this.lastSaid = it.text;
    const el = document.createElement('div'); el.className = 'msg assistant'; el.innerHTML = md(it.text);
    this.root.appendChild(el);
  }
  user(it){
    // A prompt can be recorded twice in a row (queued, then as the turn's message); draw it once.
    if (it.text === this.lastUser) return;
    this.lastUser = it.text;
    const i = S.pending.findIndex(p => it.text.endsWith(p.text));
    if (i >= 0) { S.pending[i].el.remove(); S.pending.splice(i, 1); }
    if (this.brief && !this.seen) {
      // A tester's first message is the brief it was handed: long, and the same every time.
      this.seen = true;
      const b = block('sys', '<b>' + esc(this.brief === true ? 'The brief the tester was given' : this.brief) + '</b>');
      b.querySelector('.body').innerHTML = md(it.text);
      return this.root.appendChild(b);
    }
    if (it.wake) {
      const b = block('sys', '<b>A background task finished</b>');
      b.querySelector('.body').innerHTML = '<pre>' + esc(it.text) + '</pre>';
      return this.root.appendChild(b);
    }
    // Written by zipper, not him (desk_origin.py): a collapsed block under its title,
    // then whatever he did type inside it as his own message.
    if (it.origin) {
      const said = it.said || '', body = said ? it.text.slice(0, it.text.lastIndexOf(said)) : it.text;
      const b = block('sys from-' + it.origin, '<b>' + esc(it.title) + '</b>');
      b.querySelector('.body').innerHTML = md(body.replace(/\n## Their message\s*$/, ''));
      this.root.appendChild(b);
      if (!said) return b;
      it = {kind: 'user', text: said};
    }
    const el = document.createElement('div'); el.className = 'msg user'; userBody(el, it.text);
    this.root.appendChild(el);
  }
  // A file zipper sent with `discord send --file` (desk.py:_sent_files): drawn as a
  // message of its own, so it is not buried in the command block that sent it.
  sent(it){
    const el = document.createElement('div'); el.className = 'msg assistant sent';
    const p = it.path, name = p.split('/').pop();
    if (IMG.test(p)) {
      const im = document.createElement('img'); im.className = 'att'; im.alt = name;
      im.src = '/api/files/raw?abs=' + encodeURIComponent(p); im.onclick = () => openAbs(p);
      el.appendChild(im);
    }
    const a = document.createElement('code'); a.className = 'path'; a.dataset.p = p; a.textContent = '📎 ' + name;
    el.appendChild(a);
    return this.root.appendChild(el);
  }
  sysBlock(title, html){
    this.group = null;
    const b = block('sys', '<b>' + esc(title) + '</b>');
    b.querySelector('.body').innerHTML = html;
    return this.root.appendChild(b);
  }
  tool(it){
    // An agent's hand-back is its report, shown by the agent block, not a step.
    if (it.name === 'SubagentHandback') { this.report = it.report || this.report; if (this.owner) drawAgent(this.owner); return; }
    if (it.name === 'SendMessage') agentResumed(this, it);
    if (it.agent) {
      this.group = null;
      const a = agentBlock(this, it);
      this.tools[it.id] = {el: a.b, it, agent: a};
      return this.root.appendChild(a.b);
    }
    const t = toolEl(it), cmd = it.cmd || '';
    this.tools[it.id] = {el: t, it};
    if (it.name === 'Bash' && REVIEW_RE.test(cmd)) {
      this.group = null;
      const b = block('review', '<b>Code review</b> <span class="st">submitting…</span>');
      b.querySelector('.body').appendChild(t);
      this.tools[it.id].review = b;
      return this.root.appendChild(b);
    }
    const ask = it.name === 'Bash' && !this.brief && !this.owner && secretAsk(cmd);
    if (ask) {
      // A private form for the secret this asks for (chats_secret.py).
      this.group = null;
      const s = secretBlock(this, it, ask);
      s.b.querySelector('.body').appendChild(t);
      this.tools[it.id].secret = s;
      return this.root.appendChild(s.b);
    }
    if (it.name === 'Bash' && TEST_RE.test(cmd)) {
      this.group = null;
      const b = block('tests', '<b>Tests</b> <span class="st live">running…</span>');
      b.querySelector('.body').appendChild(t);
      this.tools[it.id].tests = b;
      return this.root.appendChild(b);
    }
    if (!this.group) {
      this.group = block('cmds', '');
      this.group.items = [];
      this.root.appendChild(this.group);
    }
    this.group.items.push(this.tools[it.id]);
    this.group.querySelector('.body').appendChild(t);
    this.tools[it.id].group = this.group;
    this.summarize(this.group);
  }
  result(it){
    const t = this.tools[it.id]; if (!t) return;
    if (t.agent) { t.done = true; t.error = it.error; agentResult(t.agent, it); if (this.owner) drawAgent(this.owner); return; }
    const pre = document.createElement('pre'); if (it.error) pre.className = 'err';
    pre.textContent = it.text || '(no output)'; t.el.appendChild(pre);
    t.done = true; t.error = it.error;
    if (it.error) t.el.querySelector('summary').classList.add('err');
    if (t.group) this.summarize(t.group);
    if (t.tests) this.testsDone(t.tests, it);
    if (t.review) startReview(t.review, it.text, it.error);
    if (t.secret) secretResult(t.secret, it);
  }
  // A chunk drawn from further back can end on a tool whose result was in the
  // next chunk (already on the page). Mark them done so nothing says "running".
  settle(){
    Object.values(this.tools).forEach(t => {
      if (t.done) return;
      t.done = true;
      if (t.group) this.summarize(t.group);
      if (t.tests) { const st = t.tests.querySelector('.st'); st.className = 'st'; st.textContent = 'finished'; }
      if (t.review) { const st = t.review.querySelector('.st'); st.className = 'st'; st.textContent = 'see below'; }
      if (t.agent) agentSettle(t.agent);
      if (t.secret) { t.secret.done = t.secret.ok = true; secretPoll(); }
    });
  }
  summarize(g){
    const n = {}; let running = null, err = 0;
    g.items.forEach(x => { n[x.it.name] = (n[x.it.name] || 0) + 1; if (!x.done) running = x.it; if (x.error) err++; });
    const said = Object.entries(n).map(([k, c], i) => { const t = phrase(k, c); return i ? t[0].toLowerCase() + t.slice(1) : t; }).join(', ');
    g.classList.toggle('err', err > 0);
    g.querySelector('summary').innerHTML = '<b>' + esc(said) + '</b>'
      + (err ? ' · <span class="bad">' + err + ' failed</span>' : '')
      + (running ? ' · <span class="live">' + esc(running.summary || running.name) + '</span>' : '');
  }
  testsDone(b, it){
    const out = it.text || '';
    let ran = 0; (out.match(/Ran (\d+) tests?/g) || []).forEach(m => ran += +m.match(/\d+/)[0]);
    // A suite's own summary lines, not any line with "failed" in it: a verbose run
    // prints test names like test_a_failed_close_is_retried.
    const failed = it.error || /(^|:\s*)FAILED \(/m.test(out) || /\b\d+ failed\b/.test(out) || /TEST FAILED/.test(out);
    const passed = !failed && (/(^|:\s*)OK\b/m.test(out) || /\b\d+ passed\b/.test(out) || /TEST SUCCEEDED/.test(out));
    const st = b.querySelector('.st');
    st.className = 'st ' + (failed ? 'bad' : passed ? 'good' : '');
    st.textContent = (failed ? 'failed' : passed ? 'passed' : 'finished') + (ran ? ' · ' + ran + ' tests' : '');
    b.classList.toggle('err', failed);
  }
}

// ---- review blocks: follow the job, draw the tester inside
const STAGE = {queued: 'queued', checks: 'running checks', tester: 'tester working', merging: 'approved, merging'};
function startReview(b, text, error){
  const m = (text || '').match(/review:\s+\S*?([\w.-]+) is being tested \(round (\d+)/);
  const st = b.querySelector('.st');
  if (!m) { st.textContent = error ? 'did not start' : 'not started'; st.className = 'st bad'; b.open = true; return; }
  const body = b.querySelector('.body');
  const tester = document.createElement('div'); tester.className = 'tester';
  const detail = document.createElement('div'); detail.className = 'detail';
  body.appendChild(tester); body.appendChild(detail);
  const r = {slug: m[1], round: m[2], offset: -1, stream: new Stream(tester, true), b, st, detail, busy: false, done: false};
  b.querySelector('summary b').textContent = 'Code review · round ' + r.round;
  REVIEWS.push(r); pollReview(r);
}
const REVIEWS = [];
async function pollReview(r){
  if (r.done || r.busy) return;
  r.busy = true;
  try {
    const d = await api('/api/desk/review?slug=' + encodeURIComponent(r.slug) + '&round=' + r.round + '&after=' + r.offset);
    if (!d.ok) { r.st.textContent = d.error || 'unknown'; r.done = true; return; }
    r.stream.session = d.session;
    if (r.offset < 0) r.stream.reset();
    const stick = r.stream.root.scrollHeight - r.stream.root.scrollTop - r.stream.root.clientHeight < 60;
    (d.items || []).forEach(it => r.stream.add(it));
    if (d.items && d.items.length && stick) r.stream.root.scrollTop = 1e9;
    r.offset = d.offset || r.offset;
    let state = d.state, label;
    if (state === 'superseded') {
      // The tester's own last words, never the brief (which quotes both verdicts).
      const v = (r.stream.lastSaid || '').match(/^\W*VERDICT:\s*(APPROVE|REJECT)\b/m);
      label = !v ? 'superseded' : v[1] === 'APPROVE' ? '✅ approved' : '❌ rejected';
    } else if (state === 'merged') label = '✅ approved, merged and live';
    else if (state === 'rejected') label = '❌ rejected at ' + (d.stage || '?');
    else label = STAGE[d.stage] || STAGE[state] || state || '';
    r.st.textContent = label;
    r.label = label; r.stage = d.stage;
    r.st.className = 'st ' + (/✅/.test(label) ? 'good' : /❌/.test(label) ? 'bad' : 'live');
    r.b.querySelector('summary b').textContent = 'Code review · round ' + r.round + (d.title ? ' · ' + d.title : '');
    if (['merged', 'rejected', 'superseded'].includes(state)) {
      r.done = true; r.label = '';
      if (state === 'rejected' && d.stage !== 'tester' && d.detail) r.detail.textContent = d.detail;
    }
  } catch (e) {} finally { r.busy = false; if (typeof busy === 'function') busy(S.running); }
}
setInterval(() => { if (tabOn('chats')) REVIEWS.forEach(pollReview); }, 2500);
""" + AGENT_JS + SECRET_JS
