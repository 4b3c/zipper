# CLAUDE.md — working on this codebase

How this repository works and the rules for changing it. It says nothing about whose vault
it runs against: **the operator's context lives in `$ZIPPER_VAULT/CLAUDE.md`** — read that
at the start of a session. If it's absent you're working on code only; infer nothing about
the operator from this repo.

---

## 1. What this is

- **`python3 -m zipper`** — the engine. Reads a vault of markdown notes with YAML
  frontmatter, fetches from outside sources, writes back facts only.
- **`python3 -m zipper.serve`** — the dashboard.
- **`bot/`** — the Discord relay. Posts each message to the server's `/discord`, which hands
  it to that thread's Claude conversation. Replies return via the `Stop` hook in `hooks/`.
- **The vault** — plain markdown, one directory per note type. Not in this repository.

Dependencies are allowed where they earn their place; `requirements.txt` lists them.

## 2. Layout

| Path | What |
|---|---|
| `zipper/core.py` | Vault paths, frontmatter, shared helpers |
| `zipper/cli.py` | The whole command surface |
| `zipper/lint.py` `sync.py` `status.py` | Validation, evidence, the snapshot |
| `zipper/fanout.py` | The vault's pre-commit check: notes to re-read when a project's numbers or status change |
| `zipper/ics.py` `events.py` | Calendars, recurrence, event notes |
| `zipper/scoops.py` | The scoop loader and registry. See `zipper/README.md` § Scoops |
| `scoops/<name>/` | One scoop each: `scoop.json` (manifest) and `__init__.py` (code, imported only when enabled) |
| `zipper/writer.py` | The only place scoop facts enter frontmatter. Facts only; `last_touched` forward only |
| `zipper/gh.py` `canvas.py` `hours.py` | What the scoops wrap: fetching and storage |
| `zipper/metrics.py` | The numbers |
| `zipper/runqueue.py` `views.py` | The queue, the saved queries |
| `zipper/chat.py` | The Discord CLI |
| `zipper/conversations.py` | Front door over `convcore.py` (identity, registry), `convhead.py` (headless Discord conversations), `ttyd.py` (a ttyd per pane), `convstate.py` (liveness, reaper) |
| `zipper/serve.py` + `zipper/web/` | The dashboard. `serve.py` is the entry point |
| `zipper/web/cards.py` | The card framework: resolving `dashboard:`/`<scoop>:`/`vault:` cards, isolation, actions, the `ui` kit |
| `scoops/dashboard/cards/`, `scoops/<name>/cards/` | Built-in cards, and cards a scoop brings |
| `zipper/web/home.py` | The Dashboard tab's content and the built-in panels (week, day, queue, Claude, zipper) that cards wrap |
| `zipper/web/render.py` | The `/views`, `/tasks` and `/canvas` pages, and helpers `home.py` shares |
| `zipper/web/shell.py`, `zipper/web/tabs/`, `zipper/web/theme.py` | The app: one page with four tabs (Dashboard, Chats, Files, Graph), each a module in `tabs/`, loaded when first opened; `theme.py` is the one palette and bar every page uses |
| `zipper/web/desk.py`, `zipper/deskstate.py`, `desk_list.py`, `zipper/deskmarks.py` | The Chats tab's API: thread conversations, mirrored silently into Discord; presence decides whether a reply pings. Files (`files.py`) and the vault graph (`graph.py`) serve their tabs |
| `zipper/titler.py` | After each turn, one Haiku call at a time: the conversation's title, needs-you, and settling quiet scheduled turns |
| `zipper/web/js.py` `css.py` | `TERM_JS`/`TERM_CSS` drive the Claude card; the rest styles the list pages |
| `zipper/settings.py` `setup.py` | The vault's `settings.json`; `init`, the setup guide's assembly, the Stop hook |
| `zipper/supervise.py` | `zipper run`: web, nginx, bot and the schedule where there is no systemd |
| `zipper/code.py` | `zipper code` (proposing changes) and `zipper update` (taking them) |
| `zipper/hostd.py` `host.py` | The host daemon (root, on the host) and its client |
| `docker/` | The image, entrypoint and nginx generator; `compose.example.yml` runs several |
| `template/vault/` `template/starter/` | What every new vault gets; an optional suggested layout |
| `template/setup/`, `scoops/*/SETUP.md` | The setup guide `zipper init` puts on top of a new vault's CLAUDE.md, one removable section each |
| `template/home/` | A new zipper's compose file and its `./zipper` command |
| `zipper/secret.py` | `zipper secret NAME`: a one-time page, so a secret never passes through a chat |
| `bin/zipper` | Run the CLI from a checkout without installing: `./bin/zipper init ~/zipper` |
| `zipper/box.py` | The box's vital signs, sampled each minute into `Inbox/box-history.json` |
| `zipper/usage.py` | Plan usage meters. The OAuth token is read at call time, never stored |
| `hooks/forward_reply.py` | The `Stop` hook that posts a reply to its Discord thread |
| `hooks/session_start.py` | The `SessionStart` hook: a new conversation works the queue (claims its rows, files, commits) before answering |
| `zipper/locks.py`, `hooks/vault_guard.py`, `hooks/turn_commit.py` | Vault file locks: an edit claims the file, other conversations are refused, every turn ends by committing only its own files and releasing them. `zipper locks` lists them |
| `bot/` | Gateway client and HTTP surface. Saves attachments to `/tmp/zipper-discord-files/<message id>/`; the web server prunes folders older than a week |
| `gateway/` | A machine's one Discord bot, which every zipper on it goes through: a relay that looks like Discord to each zipper's `bot/`, scoped to its server. See its `__init__.py` |
| `zipper/discordsetup.py` | `zipper discord connect`, on the machine: makes the gateway and pairs a zipper with it |
| `utils/` | `constants.py`, `text.py` — the bot's only dependencies |
| `extension/` | The browser collector. **Collects, never concludes.** See its README |
| `zipper/README.md` | The operating reference. Read before changing anything |
| `HISTORY.md` | What was removed and why. Never how anything works today |

- **Read `core.TODAY` through the module; never import it by value.** The server runs for
  days and rolls the date at midnight. `import *` from `core` goes through an explicit
  `__all__`.
- **`PrivateTmp` must stay off** on `zipper-discord` and `zipper-web`, or attachment paths
  point at files the session can't see.

## 3. The vault contract

**A vault is a folder of markdown files in a git repository, and nothing else is required.**
No folder layout is assumed: code that reads a conventional folder (`Tasks/`, `Classes/`,
`Events/`) must treat it as optional, and a command that writes to one creates
it. The engine owns only `Inbox/` (machine state: regenerable, gitignored, may hold secret
URLs), the four generated `Meta/` views (never hand-edit), `Log/` and `Metrics/`.

Git is load-bearing: uncommitted edits are the queue's `vault` rows, so a vault that isn't a
repository loses that. Obsidian, CouchDB and LiveSync are ways some owners view and sync the
folder; **no code may depend on them.**

Every note needs `type` and `status`; enums are in `zipper/core.py`; `zipper lint` is the
authority. `template/vault/` is what every vault gets; `template/starter/` is an optional
suggested layout.

## 4. Rules the engine obeys, and so should you

- **Facts yes, judgments no.** Update dates, counts and links. Never decide a project is
  dormant or a person matters less; surface the contradiction and let the operator answer.
- **Evidence only moves dates forward.** A plan or a mention isn't proof of work.
- **Conclusions, not caches.** Keep the durable part of an external thing; leave the original.
- **Don't write about a repo you haven't read, and don't fuzzy-match repos to notes.**
- **Mark inference** with an italic line in the note.
- **Private-source rules are absolute.** Seeing a repository isn't permission to quote it;
  metadata isn't consent to read contents. A constraint in the vault's `CLAUDE.md` wins.

## 5. Working on the code

- **Restart to deploy.** A page reload doesn't pick up Python changes: `systemctl restart
  zipper-web`. Conversations survive (`KillMode=process`) — check `tmux ls` creation times.
- **Verify UI in a browser**, not in the HTML string: `python3 tests/shot.py [path] [out.png]
  [--click SELECTOR]` screenshots the page in headless Chromium and reports JS errors. Look
  at the picture.
- **Comments say why, in the present tense.** When something is removed, the reasoning goes
  in `HISTORY.md`, not in a comment about code that no longer exists.
- **Timestamps:** APIs and ICS are UTC; the vault is local. Convert, never slice. Don't touch
  `parse_ics` without a fixture.
- **Nothing here runs one at a time.** Walk every change through these four before calling it
  done — each has already broken something:
  1. **Several conversations at once.** Per-turn state needs the thread id in the filename
     *and* checked inside it. A shared file belongs to whoever wrote last.
  2. **Messages mid-turn, from either door.** *Recently written* never means *still running*;
     state must say when it's finished.
  3. **A process killed at any line.** What does a half-written file or orphaned lock do to
     the next start, and can you tell that failure from the feature being off?
  4. **Two components answering one question differently.** Make them consult the same record.

  Also: **overwriting is worse than duplicating** (a duplicate is visible; an overwrite
  destroys silently), and **a freshness check fed by what it checks measures nothing**.
- **`python3 -m unittest tests.test_units`** before proposing. CI runs it as the `check`
  job, the required status check on `main`, with `zipper update`'s own checks. A PR that
  changes `tests/` or `.github/workflows/` is labelled `touches-checks` by the `guard` job
  and must say why in its description -- weakening a test is how a bad change passes.
- Finish a session that touched the vault with `lint`, `status`, then `commit`. If lint isn't
  clean, you broke something.

## 6. Discord

The bot is a separate always-on process holding the gateway connection, with a small HTTP
API on `BOT_URL`. Nothing else imports `discord`.

**Inbound.** The bot POSTs each message to `/discord`, which routes it by thread:

| Conversation | What happens |
|---|---|
| running | Delivered over the headless protocol (`convhead`) |
| closed | `claude -p --resume`, then delivered |
| never spoken to | A new headless conversation, primed with the message |

**Panes and threads never mix.** Discord conversations are headless `claude -p` processes;
dashboard panes live under `local-` ids and carry no thread. Both `tmux_name` and
`session_id` derive from the conversation id, so a pane with a thread id means two processes
on one transcript and keyboard input forwarded to Discord. **Never give a pane a thread id.**
A pane started before a restart keeps its old environment — compare `systemctl show -p
ExecMainStartTimestamp` with the commit time before trusting a fix.

**Replies.** Messages arrive verbatim, untagged. `hooks/forward_reply.py` forwards the reply
on `Stop` if *that turn's* input matches a delivery fingerprint (`note_delivery`).
`ZIPPER_DISCORD_THREAD` (Discord only) and `ZIPPER_CONVERSATION` (both) say what kind of
conversation this is, not where a given message came from. **Write one reply, to the
terminal; never `discord send` an answer** — it posts twice.

**Out of band** — a scheduled result, a long job finishing, an alert:

```bash
python3 -m zipper discord send "text"            # to this conversation's thread
python3 -m zipper discord send "here" --file report.html
python3 -m zipper discord read --limit 5
python3 -m zipper discord status
```

**A background shell does not outlive a Discord turn** -- each turn is its own `claude -p`
process and exits with its reply. To come back later, `zipper later 5m "note"` or
`zipper later --after "<command>" "note"`: a detached runner waits, then delivers a message
that starts a normal turn, forwarded like any other. `zipper later --list` shows what's pending.

A Discord message is a request like any other; the same rules govern what it may ask for.

**Hook wiring** is in `~/.claude/settings.json`, outside both repos: one `Stop` entry running
`hooks/forward_reply.py`. A rebuilt box needs it re-added by hand. **Before adding any hook
that posts mid-turn, read the streaming entry in `HISTORY.md`.**

## 7. Configuration

**Structure in the vault's `settings.json`, secrets in `.env`** (outside the vault; see
`zipper.settings.example.json` and `.env.example`). `zipper/settings.py` fills unset
environment variables from the settings file at import, so the order everywhere is: real
environment, `.env`, settings. **Never open `.env`** -- read and change structure with
`zipper settings get|set`. `vault` in settings is the seam between this code and somebody's
life; every other default is empty or generic. **A default naming a real person, school or
host is a bug.**

**Test with an empty environment.** A process started from a conversation inherits the live
service's `.env` -- the real Discord token and vault. A sandbox that doesn't use
`env -i PATH=... HOME=... ZIPPER_SETTINGS=... ZIPPER_ENV_FILE=...` runs against production:
one logged a second bot in with the live token.

### Changing the code: branches and pull requests

**Every zipper runs this repository, and none edits its running checkout.** A change is a
branch named `<zipper id>/<slug>` in its own worktree, pushed as the GitHub App, opened as a
pull request, and **reviewed by testing it** (`zipper/review.py`):

```bash
zipper code start <slug>                          # worktree under data/work/<slug>
zipper code review "<title>" "<purpose>" --test "<how to test it>"   # from inside it
zipper code propose "<title>"     # instead, to ask the operator to review by hand
zipper code prs
zipper update                     # take merged changes: check, restart, or roll back
```

`review` checks compile, import, lint and the unit tests, then a tester agent exercises the
change against its purpose and ends `VERDICT: APPROVE` or `REJECT`. Approved: CI passes, it
is approved and merged with the operator's `GITHUB_TOKEN` -- a real review, so the ruleset
on `main` is enforced as for anyone -- and `zipper update`
restarts onto it. If it does not come up, this zipper rolls back and main is reverted at once
(a PR merged without a tester: it restores the tree that was running). Anything else comes back to the
conversation that asked, as its next message, with the trace. A change to `.github/` always goes to the operator. **End the turn after
`review`**: the restart waits for it. Three rejections of one branch means ask the operator.

The App can never merge; only the operator's token can. So another person's zipper, which
has only an App, cannot change main.

Pushes go through the App (`zipper ghapp --push`, which `propose` calls). **Never
`git push origin`** -- it falls back to the operator's credentials and lands as them.

- The key on disk only mints tokens -- a compromised box gets an hour of `contents` and
  `pull_requests` write, and cannot merge.
- The token never reaches `.git/config`, and is scrubbed from a failed push's stderr.
- **Reading stays on `GITHUB_TOKEN`.** The App isn't installed on orgs, so moving the
  fetcher onto it would silently lose most of the evidence.

**This applies to this repository only.** The vault is local-only and never pushed anywhere.

- `zipper ghapp` prints the identity, mints a token, and counts reachable repos.
  `selection=all` is intended.
