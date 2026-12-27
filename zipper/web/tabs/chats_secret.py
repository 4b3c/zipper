"""The private form drawn under `zipper secret NAME --discord "label"` on the desk.

The same command that posts a button in the Discord thread draws this block in the
chat, so zipper asks once and he answers from whichever window he has open. The
block finds its ask (`/api/desk/secrets`, zipper/web/desk_secret.py) by name and kind:
the newest command for a name pairs with the newest ask for it. A new ask for the same
name replaces the old one (bot/secretask.py:new_ask), so only the newest form is open. What he types goes to `/api/desk/secret`
and from there to the bot, never into the conversation.

Only the conversation's own stream draws it, not a tester's or an agent's, whose
commands ran in someone else's thread.
"""

SECRET_CSS = r"""
.blk.secret > .body form{display:flex;gap:8px;margin:4px 0 6px}
.blk.secret input{flex:1;min-width:0;font:inherit;font-size:14px;padding:.45em .7em;color:var(--fg);background:var(--bg);border:1px solid var(--line);border-radius:6px}
.blk.secret input:focus{outline:none;border-color:var(--dim)}
.blk.secret .note{font-size:12.5px;color:var(--dim)}
.blk.secret .why{font-size:13px;color:var(--warn);min-height:0}
"""

SECRET_JS = r"""
const SECRET_RE = /\bzipper\s+(?:secret\s+([A-Za-z0-9_-]+)\b([^\n]*)|google\b([^\n]*))/;
const SECRETS = [];
// What a command asks for, or null: {name, kind}. Only the --discord form posts an ask.
function secretAsk(cmd){
  const m = (cmd || '').match(SECRET_RE); if (!m) return null;
  const rest = m[2] != null ? m[2] : m[3];
  if (!/--discord\b/.test(rest)) return null;
  if (m[1] == null) return {name: 'google', kind: 'google'};
  return {name: m[1], kind: /--calendar\b/.test(rest) ? 'calendar' : 'env'};
}
function secretBlock(stream, it, ask){
  const b = block('secret', '🔒 <b></b> <span class="st">asking…</span>');
  b.querySelector('summary b').textContent = (ask.label = (it.cmd.match(/--discord\s+(["'])(.*?)\1/) || [])[2] || ask.name);
  const body = b.querySelector('.body');
  body.innerHTML = '<form autocomplete="off"><input type="password" autocomplete="off" data-lpignore="true" placeholder="Paste it here">'
    + '<button>Save</button></form><div class="why"></div>'
    + '<div class="note">Goes straight to your zipper\'s private files: not into this chat, and never to Claude. The same ask has a button in the Discord thread; either one works.</div>';
  const form = body.querySelector('form');
  form.style.display = 'none';
  form.onsubmit = e => { e.preventDefault(); secretSave(s); };
  const s = {b, ask, form, input: form.querySelector('input'), st: b.querySelector('.st'), why: body.querySelector('.why'), done: false, ok: null, nonce: '', state: ''};
  b.secret = s;
  SECRETS.push(s);
  return s;
}
function secretResult(s, it){
  s.done = true;
  s.ok = !it.error && /Posted a button/.test(it.text || '');
  if (!s.ok) { secretDraw(s, 'failed'); return; }
  secretSoon();
}
// After the rest of the chunk is drawn: a poll made mid-chunk sees only the blocks
// so far and would pair an older one with the newest ask. One asked for while a
// poll is out runs when it returns.
let secretAgain = false;
function secretSoon(){ setTimeout(secretPoll, 0); }
function secretDraw(s, state){
  if (s.state === state) return;
  const first = !s.state;
  s.state = state;
  const say = {open: 'waiting for you', saved: 'saved', expired: 'expired · ask for a new one',
               gone: 'no longer open', replaced: 'replaced by a newer ask', failed: 'not asked · see the command', sending: 'saving…'}[state] || state;
  s.st.textContent = say;
  s.st.className = 'st ' + (state === 'open' ? 'live' : state === 'saved' ? 'good' : state === 'failed' ? 'bad' : '');
  s.form.style.display = state === 'open' || state === 'sending' ? '' : 'none';
  s.input.disabled = s.form.querySelector('button').disabled = state === 'sending';
  if (state === 'open' && first) s.b.open = true;
  if (state === 'saved') { s.input.value = ''; s.why.textContent = ''; }
}
// Pair this conversation's blocks with its asks, newest with newest, per name and kind.
let secretBusy = false;
async function secretPoll(){
  const live = SECRETS.filter(s => s.b.isConnected && s.ok);
  if (secretBusy) { secretAgain = true; return; }
  if (!live.length || !S.tid) return;
  secretBusy = true;
  const tid = S.tid;
  try {
    const d = await api('/api/desk/secrets?t=' + encodeURIComponent(tid));
    if (tid !== S.tid || !d.asks) return;
    const key = x => x.name + '|' + x.kind, byKey = {};
    d.asks.forEach(a => (byKey[key(a)] = byKey[key(a)] || []).push(a));
    const groups = {};
    live.forEach(s => (groups[key(s.ask)] = groups[key(s.ask)] || []).push(s));
    Object.entries(groups).forEach(([k, blocks]) => {
      blocks.sort((x, y) => x.b.compareDocumentPosition(y.b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
      const asks = byKey[k] || [];
      blocks.forEach((s, i) => {
        const a = asks[asks.length - blocks.length + i];
        if (s.state === 'sending') return;
        if (!a) return secretDraw(s, s.state === 'saved' ? 'saved' : 'gone');
        s.nonce = a.nonce;
        if (a.label) s.b.querySelector('summary b').textContent = a.label;
        secretDraw(s, a.state);
      });
    });
  } catch (e) {} finally {
    secretBusy = false;
    if (secretAgain) { secretAgain = false; secretSoon(); }
  }
}
async function secretSave(s){
  const value = s.input.value;
  if (!value.trim() || !s.nonce || s.state !== 'open') return;
  s.why.textContent = '';
  secretDraw(s, 'sending');
  let d = {};
  try { d = await api('/api/desk/secret', {thread_id: S.tid, nonce: s.nonce, value}); } catch (e) { d = {error: 'Could not reach the dashboard.'}; }
  if (d.ok) { secretDraw(s, 'saved'); s.st.textContent = 'saved · zipper is checking it'; return; }
  s.state = '';
  secretDraw(s, 'open');
  s.why.textContent = d.error || 'Not saved.';
  secretPoll();          // already answered in Discord, or expired: say so
}
setInterval(() => { if (tabOn('chats') && SECRETS.some(s => s.b.isConnected && s.ok && (s.state === 'open' || !s.state))) secretPoll(); }, 3000);
"""
