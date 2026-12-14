"""Agent blocks on the desk: each `Agent` call drawn as its own block, following the subagent live.

A block names the agent (description and type), says whether it is starting,
running, in the background, done, failed or stopped, and counts what it is doing
("Read 4 files, ran 2 commands") with its latest step. Opened, it shows the
subagent's own transcript with the same blocks as the chat. Once the agent has
reported, the report sits under the header like an assistant message, clipped
past a few lines.

The transcript comes from `/api/desk/agent` (`desk_agents.py`), by byte offset
like the chat's own. Until the server can match the call to a transcript the
block says "starting" and asks again. Where the report comes from, in order: the
`SubagentHandback` call in the subagent's own transcript; the parent's result
(`report`) or hand-back message; the result text itself, when the harness put
the report there; the agent's last words.

Uses `Stream`, `phrase`, `api`, `esc`, `md` and `S` from the scripts around it.
"""

AGENT_CSS = r"""
.ag{margin:8px 0;font-size:13.5px;color:var(--dim);border:1px solid var(--line);border-radius:8px;background:var(--card);padding:0 12px}
.ag.err{border-color:color-mix(in srgb,var(--warn) 45%,var(--line))}
.ag > .work > summary{cursor:pointer;list-style:none;padding:7px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ag > .work > summary::-webkit-details-marker{display:none}
.ag > .work > summary::before{content:'›';display:inline-block;width:1.1em;font-weight:700;color:var(--dim);transition:transform .12s}
.ag > .work[open] > summary::before{transform:rotate(90deg)}
.ag > .work > summary b{color:var(--fg);font-weight:600}
.ag .ty{font-size:11.5px;border:1px solid var(--line);border-radius:4px;padding:0 5px;margin-left:2px}
.ag .live,.ag .good{color:var(--ok)}
.ag .bad{color:var(--warn)}
.ag > .work > .body{border-top:1px solid var(--line);padding:6px 0 8px}
.ag .inner{max-height:60vh;overflow-y:auto}
.ag .inner .msg{font-size:14px;color:var(--fg)}
.ag > .report{border-top:1px solid var(--line);padding:2px 0 6px;color:var(--fg);font-size:14.5px;word-wrap:break-word}
.ag > .report.clamp{max-height:8.5em;overflow:hidden;-webkit-mask-image:linear-gradient(#000 60%,transparent);mask-image:linear-gradient(#000 60%,transparent)}
.ag > .report.err{color:var(--warn);white-space:pre-wrap}
.ag > .report h1,.ag > .report h2,.ag > .report h3,.ag > .report h4{font-size:15px;margin:.7em 0 .3em}
.ag > .more[hidden]{display:none}
.ag > .more{display:block;background:none;border:0;color:var(--dim);font-size:12.5px;padding:0 0 8px;cursor:pointer}
.ag > .more:hover{color:var(--fg);text-decoration:underline}
"""

AGENT_JS = r"""
const AGENTS = [];
const HARNESS_NOTE = /^\s*(This agent's report was delivered to you as a message|Async agent launched)/;
function agentBy(f){ return AGENTS.find(a => a.b.isConnected && f(a)); }
// A stream drawn from further back, or inside an agent, asks with the conversation's session.
function sessionOf(st){ return (st && (st.session || (st.owner && sessionOf(st.owner.stream)))) || (S.stream && S.stream.session) || ''; }

function agentBlock(stream, it){
  const g = it.agent || {};
  const b = document.createElement('div'); b.className = 'ag';
  b.innerHTML = '<details class="work"><summary><b></b> <span class="ty"></span> · <span class="st"></span><span class="what"></span></summary>'
    + '<div class="body"><div class="inner"></div></div></details><div class="report md" hidden></div><button class="more" hidden>Show all</button>';
  b.querySelector('summary b').textContent = g.description || it.summary || 'Agent';
  b.querySelector('.ty').textContent = g.type || 'agent';
  const a = {b, stream, tool: it.id, ph: g.phash || '', bg: !!g.background, agentId: '', offset: -1,
             state: 'starting', done: false, report: '', fallback: '', shown: null, busy: false, polls: 0};
  a.inner = new Stream(b.querySelector('.inner'), 'The brief the agent was given');
  a.inner.owner = a;
  const more = b.querySelector('.more');
  more.onclick = () => { const r = b.querySelector('.report'), c = r.classList.toggle('clamp'); more.textContent = c ? 'Show all' : 'Show less'; };
  AGENTS.push(a); drawAgent(a); pollAgent(a);
  return a;
}

// The parent's result for the call: failed, sent to the background, or finished.
function agentResult(a, it){
  agentIs(a, it.agent);
  if (it.error) { a.state = 'failed'; a.done = true; a.fallback = it.text || ''; }
  else if (it.async) { a.bg = true; if (!a.done) a.state = 'running'; }
  else {
    a.state = 'done'; a.done = true;
    if (it.report) a.report = it.report;
    else if (it.text && !HARNESS_NOTE.test(it.text)) a.fallback = it.text.replace(/\n*agentId: [\s\S]*$/, '').trim();
  }
  drawAgent(a); pollAgent(a);
}

// A background task ended. Says nothing if it was not one of ours (the caller draws it then).
function agentNotify(it){
  const a = agentBy(x => (it.tool_use_id && x.tool === it.tool_use_id) || (it.task_id && x.agentId === it.task_id));
  if (!a) return false;
  a.done = true;
  a.state = it.status === 'completed' ? 'done' : /fail|error/.test(it.status) ? 'failed' : 'stopped';
  drawAgent(a); pollAgent(a);
  return true;
}

// A foreground agent's hand-back is written before the result that names it,
// so while any block does not know its agent yet, a stray one waits for it.
const HANDBACKS = {};
function agentHandback(it){
  const a = agentBy(x => x.agentId === it.agent);
  if (a) {
    a.report = it.text;
    // A resumed agent has no second result to say it finished; its hand-back is that.
    if (a.resumed && !a.done) { a.done = true; a.state = 'done'; pollAgent(a); }
    drawAgent(a); return true;
  }
  if (!agentBy(x => !x.agentId)) return false;
  HANDBACKS[it.agent] = it.text;
  return true;
}
function agentIs(a, id){
  if (!id || a.agentId === id) return;
  a.agentId = id;
  if (HANDBACKS[id]) { a.report = a.report || HANDBACKS[id]; delete HANDBACKS[id]; }
}

// SendMessage to a finished agent starts it again, in the same transcript. Only
// the parent's own stream counts, and only for a block it already drew a result
// for: a subagent's transcript, or an earlier chunk of history (its own Stream),
// can name a finished agent without resuming it, and must not reopen it.
function agentResumed(stream, it){
  if (stream.owner) return;
  let to = ''; try { to = JSON.parse(it.input).to || ''; } catch (e) {}
  const a = to && agentBy(x => x.agentId === to && x.stream === stream && x.done);
  if (!a) return;
  a.done = false; a.stopped = false; a.resumed = true; a.state = 'running'; drawAgent(a); pollAgent(a);
}

function agentSettle(a){
  if (a.done) return;
  a.done = true; if (a.state === 'starting' || a.state === 'running') a.state = 'finished';
  drawAgent(a); pollAgent(a);
}

const AG_LABEL = {starting: 'starting…', running: 'running…', done: 'done', finished: 'finished', failed: 'failed', stopped: 'stopped'};
function drawAgent(a){
  const b = a.b, st = b.querySelector('.st'), n = {}, tools = Object.values(a.inner.tools);
  const last = tools[tools.length - 1];
  tools.forEach(t => { n[t.it.name] = (n[t.it.name] || 0) + 1; });
  const said = Object.entries(n).map(([k, c], i) => { const t = phrase(k, c); return i ? t[0].toLowerCase() + t.slice(1) : t; }).join(', ');
  const live = !a.done && a.state !== 'stopped';
  st.textContent = (AG_LABEL[a.state] || a.state) + (a.bg && live ? ' in the background' : '');
  st.className = 'st ' + (live ? 'live' : a.state === 'failed' ? 'bad' : a.state === 'done' ? 'good' : '');
  const latest = live && last ? esc(last.it.summary || last.it.name) : '';
  b.querySelector('.what').innerHTML = (said ? ' · ' + esc(said) : '') + (latest ? ' · <span class="live">' + latest + '</span>' : '');
  b.classList.toggle('err', a.state === 'failed');
  const text = a.inner.report || a.report || (a.done ? a.fallback || (a.state !== 'failed' ? a.inner.lastSaid : '') : '') || '';
  if (text === a.shown) return;
  a.shown = text;
  const r = b.querySelector('.report'), more = b.querySelector('.more');
  r.hidden = !text; r.className = 'report md' + (a.state === 'failed' && !a.inner.report && !a.report ? ' err' : '');
  if (r.classList.contains('err')) r.textContent = text; else r.innerHTML = md(text);
  r.classList.add('clamp');
  more.hidden = true; more.textContent = 'Show all';
  if (text) requestAnimationFrame(() => { more.hidden = r.scrollHeight <= r.clientHeight + 4; if (more.hidden) r.classList.remove('clamp'); });
}

async function pollAgent(a){
  if (a.busy || a.stopped) return;
  const s = sessionOf(a.stream); if (!s) return;
  a.busy = true;
  const wasDone = a.done;
  try {
    const d = await api('/api/desk/agent?s=' + encodeURIComponent(s) + '&id=' + encodeURIComponent(a.tool) + '&after=' + a.offset
      + (a.agentId ? '&agent=' + encodeURIComponent(a.agentId) : '') + '&p=' + encodeURIComponent(a.ph));
    a.polls++;
    if (!d.ok) { a.stopped = true; return; }
    if (!d.found) { if (wasDone && a.polls > 3) a.stopped = true; return; }
    agentIs(a, d.agent_id);
    if (a.state === 'starting') a.state = 'running';
    if (d.type) a.b.querySelector('.ty').textContent = d.type;
    const box = a.inner.root, stick = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    if (a.offset < 0) a.inner.reset();
    (d.items || []).forEach(it => a.inner.add(it));
    if (stick && d.items && d.items.length) box.scrollTop = 1e9;
    a.offset = d.offset;
    // Done before this read began, so this read has everything: no need to ask again.
    if (wasDone) { a.stopped = true; a.inner.settle(); }
  } catch (e) {} finally { a.busy = false; drawAgent(a); }
}

setInterval(() => {
  for (let i = AGENTS.length - 1; i >= 0; i--) if (!AGENTS[i].b.isConnected) AGENTS.splice(i, 1);
  if (document.visibilityState !== 'visible') return;
  AGENTS.forEach(a => {
    // A turn that has ended cannot have an agent still working: it died with the process.
    if (!a.done && a.stream === S.stream && S.offset >= 0 && !S.running && a.polls > 1) { a.state = 'stopped'; a.done = true; }
    pollAgent(a);
  });
}, 2000);
"""
