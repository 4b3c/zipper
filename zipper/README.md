# The engine — operational reference

    cd <your checkout>
    python3 -m zipper --help

`ZIPPER_VAULT` comes from `.env` (see below), so the engine finds the notes from anywhere.
What was removed, and why, is in `../HISTORY.md`.

## Configuration

The vault's `settings.json` holds structure; `.env` (outside the vault) holds secrets. `zipper/settings.py` fills any
unset environment variable from the settings file when the package is imported, and
`core.cfg(key)` then reads `.env` first, then the environment -- so a shell that started
before a key was added still sees it. **Anything reading config at call time goes through
`cfg`.** `zipper settings show|get|set|check|migrate`.

## Scoops

The core is the Discord relay, the Claude conversations, the vault and its queue, lint
and commit. Everything else is a scoop: a folder in `scoops/` at the top of the
repository.

    scoops/<name>/scoop.json    manifest: name, title, about, default settings,
                                  secrets it needs, env variables its settings stand for
    scoops/<name>/__init__.py    the code, imported only when the scoop is enabled
    scoops/<name>/GUIDE.md       optional: how Claude works its rows, flags and data

**On means `scoops.<name>.enabled` in settings** (a manifest's `default_on` covers an
absent key; only the dashboard has it). `zipper scoop list|info|enable|disable`.
Commands that belong to a scoop refuse, with the line that turns it on, while it is
off. With the dashboard off, the web process still runs: it is where the bot hands in
Discord messages, and it serves only that relay and scoop posts.

A scoop provides whichever hooks it has data for (the full list is in
`zipper/scoops.py`): `pull`, `receive` (`POST /api/inputs/<name>`), `fetched`,
`snapshot` + `events` (queue rows), `target`, `timeline` (event rows), `work` (work
items), `facts` (through `zipper/writer.py`, the only thing that writes scoop facts
into frontmatter), `toggle`, `CALENDARS`, `flags`, `on_commit`, `jobs` (scheduled runs
under `zipper run`).

**Guides.** The code moves facts; `GUIDE.md` carries the judgment that goes with them, so
a scoop brings and takes its instructions with it instead of growing every vault's
CLAUDE.md. An owner adds their own rules in a vault note named by `scoops.<name>.guide`
(every scoop accepts the key). `zipper scoop guide <name>` prints both. Queue rows carry
the `scoop` that made them, and the brief puts *Read first: `zipper scoop guide <name>`*
under each section with rows, so a pass reads only the guides it needs. A guide is
generic: anything naming a person, school or label belongs in the owner's note.

**Callers go through the registry** (`scoops.timeline`, `scoops.work`,
`scoops.toggle`), never a scoop's files: each dashboard card once read `canvas.json`
itself, and a cross-off made in one place came back in the others.

**The writer** applies only `last_push`, `commits_recent`, `commits_mine` and
`last_touched`, moves `last_touched` only forward, and refuses (and logs) anything else —
a scoop can never set `status`.

**Adding a scoop:** a folder with `scoop.json`, `__init__.py` (with `name`) and a
`SETUP.md` — the section the setup guide shows for it: what it is, and the exact commands.
If it makes queue rows, a `GUIDE.md` saying how to work them. Its
settings default in the manifest and appear under `scoops.<name>`; any the rest of the
code reads as environment variables go in the manifest's `env` map. A newly enabled
scoop's first snapshot is a baseline and emits no rows.

## Feeds

**Canvas due dates** — Canvas → Calendar → *Calendar Feed* → copy the `webcal://` URL:

    python3 -m zipper ingest-ics "webcal://<canvas-host>/feeds/calendars/xxx.ics" --label canvas

**Google Calendar** — Settings → *Settings for my calendars* → *Secret address in iCal format*:

    python3 -m zipper ingest-ics "https://calendar.google.com/calendar/ical/.../basic.ics" --label gcal

A URL is remembered in `Inbox/calendars.json` and refetched whenever the calendar scoop pulls; a file goes
stale. The secret URL grants read access to anyone holding it, so it lives only in `Inbox/`.

**Writing to Google Calendar** — `zipper cal add --title "..." --start 2026-11-17T18:00
[--end ...] [--note "details"] [--key ...]`, `zipper cal list`, `zipper cal rm --key ...`.
Events go on a calendar called Zipper that the engine creates in the Google account (scope
`calendar.app.created`: it can't see or touch any other event). The same key updates one event
rather than adding a second; the default key is the date and title. Each change, and each
calendar pull, rewrites `Inbox/calendar-zipper.json`, so the events reach the agenda like any
feed. Every add, change and removal also leaves a calendar queue row marked "written by
Zipper", so the next bookkeeping pass looks at it again (`scoops/calendar/GUIDE.md`).

**Budget** — `python3 -m zipper ingest-budget transactions.csv`. Column detection is
best-effort; only monthly totals are written.

`Inbox/` and `Log/` are skipped by vault scans; `Tasks/` is not. `sync` only moves
`last_touched` forward.

## Canvas submission status

`Inbox/canvas.json` is the only place that knows **submitted** rather than **due**. It is
written by the browser extension (`../extension/`), which POSTs to `/api/canvas` from a
logged-in tab; the engine holds no Canvas credential. `/bookmarklet` still accepts the older
bookmarklet payload. `zipper canvas --file planner.json` ingests a saved dump.

**Cross-offs.** Canvas can't be written to, so a hand cross-off goes in
`Inbox/overrides.json` and is reattached at read time by `canvas.stamp_overrides`, matching
on course + normalized title *or* `plannable_id`, so it survives renames and the extension's
wholesale rewrites. `zipper canvas` lists the cross-offs, since they rest on the operator's
word rather than Canvas.

**The join lives in the Canvas scoop.** An ICS row learns whether its assignment is done
there (matching on date and normalized title, accepting the next day too, since Canvas
files a 23:59 deadline on its own day and the feed often on the next).

## Dashboard

    python3 -m zipper.serve --port 8800 [--host ADDR] [--daemon] [--open]

`--daemon` keeps it up with no tabs open; without it the last tab closing (after a 4s grace
for reloads) stops the server. The service always runs `--daemon`.

**No fetch at launch.** Each scoop pulls on its own timer (`zipper pull --due`), and every
pass pulls what is due first; a scoop's card can pull just that scoop (`POST
/api/pull/<scoop>`). The `sources` card shows each scoop's age — every data bug so far was
stale data shown as current.

**The page is rows of cards** (`scoops.dashboard.rows` in the vault's settings). The
contract, the three sources and the isolation rules are in `zipper/web/cards.py`; the ones a
new vault is given, and how to write one, are in `template/vault/Dashboard/README.md`. A card
button posts to `/api/card/<id>/<action>`, which calls the card's `act_<action>(args, ctx)`.
**More boards** sit at `/p/<key>`, one per entry in `scoops.dashboard.pages`, each with its
own rows; the `pages` card is the catalog that links them. A card id is unique across pages.
With the dashboard scoop off, the web process serves only the Discord relay and scoop posts.

### Today

A time grid: height is duration (`PX_PER_MIN` = 0.85), overlaps get lanes, a hairline marks
now, finished items dim and strike through. `‹ ›` or ←/→ walk days (`window.__day`, passed to
`/api/panels?day=`, so an SSE refresh keeps your day).

- Events with an `Events/` note get an accent border, a 📝 and the note's *why*, fading out
  where the block ends. The block is a flex column — **never size text by counting lines**.
- Click a block for *open note* / *write the debrief*, *join* (a meeting URL in the
  location), *calendar*, *Canvas*. A block with no note offers **+ event note**, which POSTs
  `/api/eventnote` and runs `events.cmd_event` — identical to the CLI.
- **The calendar link is built.** `eid` = `base64url("<event id> <calendar id>")`, the
  calendar id parsed from the iCal URL, plus `_<UTC stamp>` for a recurring instance. A wrong
  `eid` fails silently as a Google error page; check changes against a real `htmlLink`.
- Every event needs an `end`; `parse_ics` copies the master's duration onto occurrences.

### The queue card

**One queue:** `Inbox/feed.json`. `Meta/Queue.md` is its rendering plus the note diff and
the flags. Rows are typed events (`system`, `action`, optional `who`/`when`); uncommitted
notes (`vault` rows, from `git status`) sit in the same list and count as outstanding.
Polled every 4s, because another conversation's edits write no file to watch.

**The card is read-only.** A row means the vault hasn't accounted for something; the only
thing that accounts for it is working out what it affected. So rows clear two ways:
`zipper commit` closing a pass, or `--mark` from the session that did the work. Commit ticks
only the rows in the brief that pass pulled (`Inbox/passes/<id>.json`, per conversation, or
per scheduled pass via `ZIPPER_PASS`); a commit from a conversation that never pulled ticks
nothing, so a row that arrives mid-pass waits for the next one.

    python3 -m zipper.serve --queue           # list, with keys
    python3 -m zipper.serve --mark <key>      # key or unique prefix; toggles, so also undo
    python3 -m zipper.serve --mark-all        # cross off everything open

A watcher pushes changes to every open tab within a second. Rows are keyed by a hash of
their text, so a repeated fact is one row.

- **Flags never enter the queue** — they go to **Signals**.
- **Terminal lifecycle isn't an event.** Session start/stop publishes `status` or nothing.
- **No "no changes" row.** An empty queue shows nothing.

The **Canvas** and **Projects** panels do tick: a task writes back to its markdown line; a Canvas item goes
to `overrides.json`.

## Terminals

Each conversation gets its own ttyd from `ZIPPER_TTYD_BASE` (8810) up, remembered in the
registry:

    ttyd -p <port> -i 127.0.0.1 -W --base-path /t/<port> tmux attach-session -t <name>

**`-W` is a live shell. It binds loopback, always.** nginx proxies `^/t/(88[0-9][0-9])(/.*)?$`
with WebSocket headers, on the dashboard's own origin, so one sign-in covers every terminal.
The port range is pinned so the proxy can't be walked onto other loopback services. The page
builds `location.origin + '/t/' + port + '/'`; ttyd needs `--base-path` to match.
`serve.py` refuses a non-loopback `--term-host` without `--term-cred`.

**The session outlives the server.** `zipper-web.service` sets `KillMode=process`, so a
restart leaves ttyd and tmux running and the new server adopts them. Check `tmux ls`
creation times.

**Nothing starts on its own.** Opening the dashboard costs no tokens; starting a session is a
button. `new conversation` adds one (a `local-` id, no Discord thread) and closes nothing.

**PATH.** systemd gives services a minimal PATH without `ttyd`, `tmux`, `gh` or `claude`.
`web/base.py` and `claude-session.sh` prepend `~/.local/bin` and `/usr/local/bin`. Without
it, `gh auth token` fails silently and a fetch writes public-repo-only data over the notes.

Traps, each already hit:
- **ttyd attaches, never creates.** With `tmux new -A`, Ctrl-C ended Claude, the browser
  reconnected, and the session resurrected forever. Sessions are started separately
  (`conversations.start()`).
- **Kill ttyds by port** (`kill_ttyd_on`, only if `/proc/<pid>/comm` is `ttyd`). An adopted
  ttyd keeps its original argv; after changing ttyd's command, kill running ones —
  restarting `zipper-web` doesn't.
- **`sweep()` drops a ttyd whose session is gone** (or whose pane is a bare shell), so it
  can't serve a new conversation under an old name. `reap_terminal()` does the same for the
  dashboard's own terminal.
- **Ask the pane's process, not `pane_current_command`.** During a tool call the foreground
  is `bash`; trusting it killed two working conversations. `running_claude()` reads `/proc`,
  and the sweep double-checks before ending anything.
- **A row adopted from a running pane has no stated session id.** `detect_session()` infers
  it (newest unclaimed transcript) and re-checks on every listing.

## The chat list

One row per conversation: a name and a light. **Yellow** working, **green** waiting,
**grey** closed. Polled every 6s.

- **Busy is read from Claude Code's status line** — `esc to interrupt` or the spinner, in the
  bottom 14 lines, anchored on line starts, sticky for 25s so a blank frame doesn't flicker
  green. Not the whole pane (anything that *prints* those words looked busy), and not
  transcript writes (resuming writes too).
- **Clicking a closed row selects it** and offers **reload conversation**. Resuming re-reads
  the transcript at full price, so it's never a side effect. A page reload auto-opens the
  top *live* conversation only.
- **Order is the last message's timestamp** from the transcript — not the registry (misses
  typed input) and not mtime (resuming appends untimestamped bookkeeping).
- **Names come from Claude's `ai-title`**, falling back to the Discord thread name, then the
  id. Titles are user-influenced: escape them (`chatEsc`).
- The selected row isn't scrolled into view; a list moving under you is worse.

### Usage meters

Two bars under the list: the 5-hour and 7-day plan windows, amber at 70%, red at 90%. One
line each — bar, percentage in a fixed column, reset time (local; bare time if today, weekday
otherwise).

From Anthropic's OAuth usage endpoint (`zipper/usage.py`), the same source as Claude Code's
`/usage`; nothing local knows the denominator. `/api/usage` caches 5 minutes
(`ZIPPER_USAGE_TTL`). The token is read from `~/.claude/.credentials.json` at call time and
never stored; `Inbox/usage.json` holds percentages only. `_pct` hunts for the number and
`normalise` drops unreadable windows — a blank meter beats a wrong one. A failed call shows
the last good numbers dimmed; a 401 means Claude Code hasn't refreshed its token yet.

### Copy and paste

**Copy needs a secure context**, so the dashboard is also served by `tailscale serve` at
`https://<machine>.<tailnet>.ts.net:8443` → nginx on `127.0.0.1:8899`. Plain http works but
can't copy.

- **Claude Code owns the selection**, not xterm: it copies into a **tmux buffer**. So the
  page polls `/api/tmuxbuffer` and writes the clipboard **from inside the iframe**, the
  focused document; if refused for want of a gesture, it writes on the next click or key.
- In panes not running Claude Code, the xterm selection path is used (`term.getSelection()`,
  written synchronously inside the event; `execCommand('copy')` as fallback). Ctrl/Cmd+C
  copies only with a selection, so bare Ctrl-C still interrupts. On macOS both ttyd launches
  set `macOptionClickForcesSelection` and `rightClickSelectsWord`.
- **Images** go to `/api/pasteimage`, land in `<tmp>/zipper-pastes/` (last 40; png, jpeg,
  gif, webp; ≤16MB), and the *path* is typed into the prompt.
- **`/api/clipdebug`** reports browser-side failures to `journalctl -u zipper-web`. The
  browser is the one thing the box can't test; keep it.

## Discord conversations

One conversation per Discord thread, headless: `claude -p` over streaming JSON
(`zipper/convhead.py`).

| Piece | Where |
|---|---|
| Registry, start/resume | `convcore.py` |
| Liveness, titles, listing, idle sweep | `convstate.py` |
| One import for all of it | `conversations.py` |
| Routing a message to its thread | `web/http.py`, `/discord` |
| Forwarding the reply | `hooks/forward_reply.py` on `Stop` |
| Opening a thread | `bot/client.py`, `on_message` |
| Typing indicator | `chat.py` → the bot's `/typing` |
| CLI | `zipper conversations [--close THREAD]`, `zipper extras on\|off\|status` |

- **The session id is derived:** `uuid5(NS, thread_id)`. Nothing to fall out of sync; losing
  `conversations.json` costs timers and titles, not conversations. `--session-id` starts,
  `--resume` continues; the transcript on disk decides which.
- **`ZIPPER_DISCORD_THREAD`** is set for Discord conversations only;
  **`ZIPPER_CONVERSATION`** for all. Panes use `local-` ids and never get a thread.
- **Registry writes go through `convcore.mutate()`** (flock'd).
- **Connectors and synced plugins are off by default** (Claude's user settings) and opted into
  per conversation: `zipper extras on|off|status [--thread]`, a registry flag that adds a
  `--settings` overlay (`extras.py`). Headless: from the next message. Pane: on reopen.

### Forwarding replies

`forward_reply.py` runs on `Stop`. It posts the turn's last assistant text to the thread **if
any prompt in that turn** (including mid-turn `enqueue` rows) matches a delivery fingerprint
from `note_delivery` (a set: 12 entries, 6 hours). Otherwise it was typed, and the terminal
already shows the answer. So a session writes its reply once and never `discord send`s an
answer.

The hook's rules:
- **Always exit 0.** Exit 2 on `Stop` blocks the turn from ending — an outage would loop.
- **Dedupe on the assistant message uuid.** It can fire twice; posting isn't idempotent.
- **Skip `local-` ids.**
- **Wait for the closing row.** `Stop` fires while the final message is still being written;
  reading too early finds an empty turn and the reply is lost for good.
- **Log every decision** to `Inbox/forward.log`, including "decided this was typed".
- `discord_send` clears the typing indicator in a `finally`.

### The app: one page, four tabs

`/`, `/chats`, `/files` and `/graph` are one page (`zipper/web/shell.py`): a bar with four
tabs, Dashboard, Chats, Files and Graph, one in front at a time. Each tab is a module in
`zipper/web/tabs/` with `TITLE` and `render(query)` → (css, html, js). The page draws the
tab it was asked for and fetches another from `/api/tab/<name>` the first time it is
opened; after that it stays alive, hidden. The address follows the tab (pushState), so
reload, bookmarks and Back work. `/desk` redirects to `/chats`.

- **Styles are scoped** to the tab's section (`tabs.scope`, `#tab-<name>`): four tabs'
  CSS share one document, and the dashboard's `.row` or `.sub` must not restyle a chat.
  `:root`/`body` at the head of a selector become the section itself.
- **Scripts share one global scope.** The shell's script and `tabs/common.py` (`$`, `api`,
  `esc`, `md()`, the file renderer) load first. A tab talks to the shell only through
  `TAB.hooks[name]` (`show(arg)`, `hide()`, `file(at)`) and `tabShow(name, arg)`; every
  poll checks `tabOn(name)`, so a hidden tab costs nothing. The Chats shortcuts only listen
  while Chats is in front.
- **A path or [[link]]** clicked anywhere goes to the front tab's `file` hook: Chats opens it
  in its peek pane, beside the conversation within the chat's width, with a draggable divider
  (`chats.peekw` in localStorage); Files opens it; elsewhere it opens in Files.
- **The Chats badge** in the bar counts conversations with an unseen reply that came in after
  he last left Chats (`/api/desk/unseen?since=`), and goes in the browser tab's title.
- **Colours** are `zipper/web/theme.py`, once, for the app and every page outside it (list
  pages, views, boards, sign-in, the secret page), which also get its bar.

### Chats

The Chats tab (`zipper/web/desk.py` for the API, `tabs/chats.py` for the page) is a chat
view of every thread conversation, for the operator at a computer. It is **not a second kind of conversation**: a
desk message goes through `conversations.deliver(tid, text, 'desk')`, the same headless path
as a Discord message, and a new desk conversation first opens a Discord thread to key on. No
tmux pane is involved, so the pane/thread coupling in HISTORY.md (2026-09-17) stays gone.

- Each desk message is mirrored into the thread first, `silent` (Discord's @silent), marked 🖥️.
  The thread's starter message and the status message are silent too.
- The page reads the transcript by byte offset (`/api/desk/log`), so it shows tool calls and
  results as they happen, and only parses complete lines.
- **How loudly the reply goes** is the hook's call: a turn whose prompts all came from the desk
  is sent `silent` while `deskstate.present(tid)` (a heartbeat in the last 90 s; the page beats
  every 15 s while the Chats tab is the one in front, whether or not the browser window is),
  and with `ping` (mentions the server owner) once he is gone: another tab of the app (said at
  once, `here: false`), the page closed, the laptop shut. Any
  prompt from Discord means the phone is in hand, so it notifies as always.
- `stop` typed at the desk stops the turn like a thread's `stop`, with silent notices.
- **A topic** can be picked for a new conversation (`/api/desk/topics`, pills over the box).
  It opens as if typed in that topic's channel: the thread goes there, the first prompt is
  `topics.conversation(...)` and the row carries `topic`, the same three things `/discord` does.
- **Prompts he didn't type** (`desk_origin.py`): a scheduled pass, a topic run or check, a
  peer zipper's report, a `zipper later` wakeup, a review verdict and the note before his
  message after he stops a turn are each a collapsed block
  with a one-line title. They are recognised by each sender's fixed first line (the delivery
  record is pruned after hours; a transcript is read for as long as it exists), and
  `tests/test_desk_origin.py` builds each from its sender's template so a reworded one fails
  there. A topic conversation's opening context is a block and his message in it stays his.
- **Blocks** (`tabs/chats_stream.py`): tool calls in a row collapse into one line ("Ran 4
  commands, read 2 files"), red if any failed. A test command gets its own block, judged from
  the suite's summary line. `zipper code review` gets a review block that follows
  `/api/desk/review` (the job, plus the tester's transcript) and draws the tester working,
  live, until the verdict. The tester can be followed because `review.tester` gives it a
  `--session-id` of its own and saves it on the job (`testers`, by round) before it starts.
  Each `Agent` call is an agent block (`tabs/chats_agents.py`): description, type, starting /
  running / done / failed / stopped, a live count of its steps with the latest, its own
  transcript inside, and its report under the header, clipped. `/api/desk/agent`
  (`desk_agents.py`) finds the subagent's transcript in `<session>/subagents/` by agent id,
  then the meta file's `toolUseId`, then a hash of the prompt (its first row), and returns
  `found: false` until one matches. Hand-backs and task notifications go to their block.
- **Drafts**: what he has typed and not sent is kept per thread in `localStorage`
  (`desk.draft.<thread>`, `desk.draft.new` before a conversation exists), so a reload or a
  thread switch never loses it; sending clears it, and a failed send puts it back in its own
  thread's draft. A send goes to the thread it was typed in, even if he moved on mid-upload.
- **Pasted or dropped files** are uploaded to the attachments folder and added to the message
  as `attached file saved here: <path>`, the line Discord attachments use; the mirror posts
  them to the thread as files.
- **Attachments are pruned**: once a day the server's reaper deletes each folder under the
  attachments dir (Discord's and the desk's) whose newest file is over a week old
  (`desk.ATTACH_MAX_AGE`); links are never followed.
- **The empty page** (a new conversation) shows the status the dashboard's zipper card does
  and more (`desk_stats.py`, `/api/desk/stats`, every 30 s while empty): plan usage with
  reset times, cpu/memory/disk, this zipper's own processes (the children `zipper run` would
  start, found in `/proc`, plus the schedule's last job), and through the host daemon's
  silent `containers` and `service.status` reads every container and host service. Host
  answers are cached 30 s and cut off after 4 s; without a host socket the section is absent.
- **Files** (`zipper/web/files.py`, the Files tab in `tabs/files.py`): read only, three roots (vault,
  this checkout, attachments), every path resolved and kept inside its root. Markdown renders
  with tables and `[[wikilinks]]`; images, PDFs, audio and video show inline. Raw bytes go out
  with `nosniff` and a sandbox CSP, and only images, PDF and media keep their type, so an
  HTML or SVG file can't run script on the dashboard's origin. `.pem`, `.key`, `.env` and
  the like are listed, never served. A path in `code` in the chat opens in the peek pane.
- **Graph** (`zipper/web/graph.py`, `/api/desk/graph`; the Graph tab in `tabs/graph.py`): Obsidian's
  graph view without Obsidian. Every note is a node and every link an edge, resolved as
  Obsidian resolves them (`[[Name]]` by file name anywhere, shortest path first; `#heading`,
  `|alias` dropped; relative `.md` links too; nothing inside code). Tags, linked attachments
  and unresolved links are their own node kinds, each a toggle. `Inbox/` and generated views
  are left out. The graph is rebuilt in memory only when a file's mtime changes, and the
  page polls with its `sig` every 20 s. The layout runs in the page (springs, Barnes-Hut
  repulsion, a centre pull, cooling to a stop); a click opens the note in Files, **Local**
  shows the open file's neighbourhood. Settings live in the browser's localStorage.
- **The sidebar** (`desk_list.py`, UI in `tabs/chats_side.py`) puts every thread on one of seven
  shelves, top to bottom. **Pinned**, in pin order. **Working**: a turn is running (or ended
  under 2 s ago), newest message first. **Unread** and **Read** hold threads whose prompt cache
  is still warm (under `convcore.IDLE_EXPIRY`, an hour, since the last turn from either door):
  Unread while there is a reply he has not opened or he marked it unread, tinted and bold,
  Read once he has. Each row counts the cache down ("cache 23m", amber under ten minutes), and
  the open conversation's header says "cache expires in ~Nm" or "cache expired", the same
  hour the Discord thread's notice is about. **Active**: cold threads, read or not, by when
  each last came back, meaning his last message from either door, the last turn's end, or
  the titler marking it needs-you, whichever is latest.
  **Snoozed**: a manual snooze, or a pending `zipper later` wakeup (read from later's own jobs,
  with its note), by wake time. **Settled**: his mark-done, a scheduled turn the titler found
  quiet, or a day with nothing new (`desk_list.QUIET`, derived on read, never for an amber or
  failed thread or one he marked unread; unsettling sets `kept_at`, which counts as activity), newest first, in a drawer pinned to the foot of the sidebar: shut by default, open or
  shut as he last left it (`localStorage`), and shut it is out of j/k's reach. Active and
  Settled page ("Show more"); nothing is cut.
- **Marks** (`zipper/deskmarks.py`) are one file per thread in `Inbox/desk-marks/`, each
  read-modify-written under its own flock and replaced whole. Kept out of the registry so the
  heartbeat's writes never share a lock with delivery provenance. Writers:
  `convcore.deliver` and `later.run` record a message before handing it over, which unsettles
  and unsnoozes the thread (his own message also counts as seen and clears `needs`);
  `convhead._run_turn` and the Stop hook record a turn's end, and whether it failed (a
  `stop` is not a failure); the page records views and his choices (`/api/desk/mark`); the
  titler records its verdict (`classified`).
- **Dots**: working (pulsing), needs you (amber), failed (red: the last turn errored or never
  delivered), unseen (green: a turn ended or a snooze woke after he last viewed it, or he
  marked it unread). A thread counts as viewed while it is open in a visible tab, and when he
  writes in it from Discord. Read rows with nothing new dim slightly.
- **Actions** (hover ⋯, right-click, or keys): pin, settle, snooze (1 hour, 3 hours, 18:00,
  tomorrow 09:00, Monday 09:00 in the browser's timezone, sent as a timestamp), unsnooze, mark
  unread, and undo of the last one. Settling archives the Discord thread; the next message in
  it from either side unarchives it. A snooze ends by its time passing, read lazily, so it
  starts no turn. Keys, with the message box unfocused (Esc leaves it): `j`/`k` or Alt+↑/↓
  move, `e` settle, `p` pin, `s` snooze then `1`-`5` (`0` unsnoozes), `u` unread, `c` new,
  `z` or Ctrl+Z undo, `?` the list. While typing, Alt+Shift+E/P/S/U/Z.
- **The titler** (`zipper/titler.py`). After every finished turn (`convhead._mark_end` and the
  Stop hook, which both report it; and when a scheduled pass or topic check opens a thread),
  one Haiku call reads a condensed transcript -- each turn's prompts and final reply, newest
  first, about 3k tokens, the latest reply whole, no tool calls -- and answers `title`,
  `needs` and `urgent`.
  - **Title**: stored on the registry row (`title`, `title_src: haiku`). `convstate.title`
    returns it before Claude's own `ai-title`, so the desk, the dashboard list and the thread
    rename all read one record. The thread is renamed through the bot's `/threadrename` when
    the name differs from what it is known to be called (`discord_name`), at most once per 10
    minutes. The title is set once, from the first finished turn, and kept: later turns run
    Haiku only for the marks, and a rename the 10-minute limit deferred goes out under the
    kept title.
  - **Needs**: `needs` sets the amber dot (`deskmarks.classified`), wakes a snoozed or settled
    thread, and counts as a return, so the row goes to the top of Active. His next message from
    either door, or settling it, clears it; the titler never clears it. `urgent` alone (a
    reminder, a deadline he is told about) is not a question: it wakes the thread and keeps a
    pass from settling, with the ordinary unseen dot that reading clears.
  - **Passes settle themselves**: a turn nobody typed -- the opening turn of a pass's or topic
    check's thread, or one whose every prompt came from `later` or a topic check (the
    delivery record's source) -- that Haiku calls neither needs nor urgent is settled and its
    thread archived, as the desk's settle does. Not while an earlier question stands, not a
    pinned thread, never one with a prompt of his or of unknown source, never by age.
  - **One call at a time on the box.** A request is a file per thread in
    `Inbox/titler/pending/` (a burst collapses to the latest); one detached drainer holds
    `run.lock` and works them, each once its turn is over and `SETTLE` seconds have passed.
  - **Stale verdicts drop.** A message recorded after the turn's last prompt, a turn running,
    or a newer request: needs and settling are skipped, the title still applies.
  - **The call**: `claude -p --model haiku --output-format json --tools "" --no-session-persistence
    --disable-slash-commands --strict-mcp-config --settings '{"disableAllHooks": true, ...}'
    --system-prompt ...`, transcript on stdin, 60 s limit, run from `~/haiku`
    (`ZIPPER_HAIKU_DIR`) so no CLAUDE.md or project memory loads. `--bare` would skip hooks
    too but refuses an OAuth login. A failure changes nothing and goes to `Inbox/titler.log`.
  - `zipper titles` shows the queue and the log; `--backfill [--limit N]` titles older
    conversations through the same queue, newest first, skipping any Haiku already titled.
    `ZIPPER_TITLER=off` stops it.
- **Layout.** Chats and Files are independent toggles in the top bar: both on splits the
  page in half (chats and the open chat left, the tree and the open file right), one on
  takes the full width, neither shows nothing. Opening a file turns Files on. The tree
  expands folders in place, so siblings and parents stay visible; which halves are on, the
  open folders and the open file survive a reload. Under 760px only one half shows. A
  selected row is a darker fill, never a coloured left edge.

### The idle sweep

A price signal, not a saving: an idle instance costs nothing, but after the prompt cache
expires the next message re-reads everything.

| | When | What |
|---|---|---|
| **warn** | `ZIPPER_IDLE_SECONDS`, 55 min | Notice in the thread with the re-read size, while answering is still cheap |
| **close** | `ZIPPER_CACHE_TTL_SECONDS`, 60 min | Closes the row silently |

Activity resets the clock (`last_active()`: newest of the registry stamp and transcript
mtime) and clears the warned mark. **Idle is not `!alive()`** — a headless process exits after
every turn, so the sweep asks about idle time, never tmux. `alive()` still means tmux
everywhere else.

**Nothing locks the vault between conversations.** Deliberate (2026-09-06). Don't work one
project in two threads at once; if that becomes a problem, the lock belongs in `convcore.py`.

## The fan-out check

`zipper/fanout.py`, run by the vault's `pre-commit` hook. When a staged note changes `status`,
`stage`, `revenue_to_date`, `paying_users` or `customers`, it lists every line in an undated
note (not `log`, `tasks`, `event` or `view`) that links that note, and the hook
refuses the commit until it is re-run with `ZIPPER_FANOUT_CHECKED=1`. The point is the list:
copies of a fact elsewhere go stale silently, and an edit-date freshness check passes them.
Staged notes are listed too, since a note its own commit edited can still carry the old value.

`zipper commit` runs it before ticking rows. `zipper pull` and `init` install the hook,
pointing at the checkout that installed it; a hook without the `# zipper fanout hook` line is
never overwritten. The hook fails open: only the check's own exit code (3) blocks a commit, so
a broken checkout can't stop the vault committing.

## Timers

`zipper-fetch.timer` runs `zipper pull --due` every five minutes; under `zipper run` the
supervisor does the same, plus each scoop's `jobs()`.

### The scheduled pass

`zipper pass` runs at 09:00 and 21:00 (`zipper-pass.timer`, or the passes scoop under
`zipper run`). It pulls what is due; if the brief is
empty it stops. Otherwise a headless `claude -p` does the middle step of a pass and commits,
and its final message starts `NOTIFY: yes` or `NOTIFY: no`. Only *yes* reaches Discord: a new
thread in the main channel, attached to the pass's session (`session_fixed` on the registry
row), so replying there continues the conversation that did the work. An unparseable answer
counts as *yes*. `--dry-run` never posts; `--force` runs on an empty brief.

Under `zipper run` a pass also starts early when the queue holds `scoops.passes.queue_trigger`
unticked rows (default 50; 0 is off), at most once per two hours after any pass, so one a
live conversation kept from committing is not retried every tick. systemd timers have no
trigger.

It never passes `--force` to `commit`. A conversation counts as live if it has a pane with
Claude in it *or* a headless turn holding its lock (`convhead.turn_running`), so a pass
cannot sweep up edits a Discord conversation is in the middle of.

### The evening digest

`zipper digest` posts what's due tomorrow, tomorrow's timed events, what's overdue, and the
week ahead. `zipper-digest.timer` runs it at 19:00; `--dry-run` prints it.

- **Reads through `web/data.py`**, so it and *What to work on* never disagree.
- **Daily habits come first.** Each metric key in `scoops.digest.daily` gets a line: done
  today or not, and the streak. A habit is a metric row above zero (`zipper metric leetcode 1`).
- **Coursework and self-set tasks are counted separately** — different obligations, and a
  merged ranking pushes homework below the cut.
- **Goes to `ZIPPER_NOTIFY_CHANNEL`**, not the main channel the operator writes in. Unset
  falls back to main.
- **Once per date**, recorded in `Inbox/digest-sent.json` only after a successful send — which
  is what makes `Persistent=true` safe.

