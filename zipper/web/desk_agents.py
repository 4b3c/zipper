"""Subagents on the desk: finding an `Agent` call's own transcript, and reading it.

Claude Code writes each subagent's transcript beside its parent session, as
`<session>/subagents/agent-<agentId>.jsonl`, with `agent-<agentId>.meta.json`
naming the parent's `tool_use` id (`toolUseId`). The rows themselves carry no
pointer back to the call that started them, so the call is matched three ways,
most certain first:

1. **The agent id**, once the parent knows it: the `Agent` result says it at
   once for a background agent, and at the end for a foreground one.
2. **`toolUseId` in the meta file.** Usually written as the agent starts, but
   not always: some are only written when the agent finishes.
3. **The prompt.** The transcript's first row is the call's `prompt`, verbatim,
   so the page sends a hash of it (`phash`, from `desk._items`) and an unclaimed
   transcript whose first row hashes the same is the one. Only a unique match
   counts: two calls with the same prompt wait for one of the other two.

Until one of them holds, the answer is `found: false` and the page asks again;
that is the gap between the call being written and the agent's first line.

Every path is built from the parent transcript (found by session id inside the
projects directory) and ids checked against a strict pattern, then resolved and
kept inside the projects directory, so nothing in a query string can reach a
file outside it.
"""
import glob, hashlib, json, os, re

from .. import convcore, convhead

ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,100}$')
_found = {}                  # (parent transcript, tool id) -> agent transcript, once known
FOUND_MAX = 500


def phash(prompt):
    """What the page sends to match a call to its transcript by prompt."""
    return hashlib.sha1((prompt or '').encode('utf-8', 'replace')).hexdigest()[:16]


def _inside(p):
    root = os.path.realpath(convcore.CLAUDE_PROJECTS) + os.sep
    return os.path.realpath(p).startswith(root)


def _meta(path):
    try:
        with open(path[:-len('.jsonl')] + '.meta.json', encoding='utf-8') as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _first_prompt(path):
    try:
        with open(path, 'rb') as fh:
            line = fh.readline()
        if not line.endswith(b'\n'):
            return None                # still being written
        c = (json.loads(line.decode('utf-8', 'replace')).get('message') or {}).get('content')
    except (OSError, ValueError, AttributeError):
        return None
    return c if isinstance(c, str) else None


def find(parent, tool_id, agent_id='', ph=''):
    """The subagent transcript for the call `tool_id` in `parent`, or ''."""
    if not parent or not ID_RE.match(tool_id or ''):
        return ''
    key = (parent, tool_id)
    if key in _found:
        return _found[key]
    d = os.path.join(os.path.splitext(parent)[0], 'subagents')
    hit = ''
    if agent_id and ID_RE.match(agent_id):
        p = os.path.join(d, 'agent-%s.jsonl' % agent_id)
        hit = p if os.path.isfile(p) else ''
    files = sorted(glob.glob(os.path.join(d, 'agent-*.jsonl'))) if not hit else []
    metas = {f: _meta(f) for f in files}
    if not hit:
        hit = next((f for f in files if metas[f].get('toolUseId') == tool_id), '')
    if not hit and ph:
        # A transcript already claimed by another call's meta is not a candidate.
        free = [f for f in files if not metas[f].get('toolUseId')]
        same = [f for f in free if phash(_first_prompt(f) or '') == ph]
        hit = same[0] if len(same) == 1 else ''
    if hit and not _inside(hit):
        return ''
    if hit:
        if len(_found) >= FOUND_MAX:
            _found.clear()
        _found[key] = hit
    return hit


def agent(session, tool_id, after=-1, agent_id='', ph=''):
    """One subagent as the desk's agent block shows it: who it is, and its rows since `after`."""
    from .desk import _read
    if not ID_RE.match(session or '') or not ID_RE.match(tool_id or ''):
        return {'ok': False, 'error': 'bad id'}
    parent = convhead.transcript(session)
    if not parent or not _inside(parent):
        return {'ok': False, 'error': 'no such session'}
    p = find(parent, tool_id, agent_id, ph)
    if not p:
        return {'ok': True, 'found': False, 'items': [], 'offset': -1}
    m = _meta(p)
    out = {'ok': True, 'found': True,
           'agent_id': os.path.basename(p)[len('agent-'):-len('.jsonl')],
           'type': m.get('agentType') or '', 'description': m.get('description') or '',
           'finished': bool(m.get('finished'))}
    out.update(_read(p, after))
    return out
