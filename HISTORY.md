# History

What Zipper used to do, and the bugs that shaped what it does now. How it works today is
in `README.md`, `zipper/README.md` and `CLAUDE.md`.

**Belongs here:** something removed or replaced, a fixed bug, and what each cost to learn.
**Doesn't:** rationale for the current code. That stays at the call site, in the present
tense.

---

## 2026-12-26 — the desk and the dashboard became one page

`/` (the dashboard) and `/desk` (Chats, Files and Graph as toggles, any mix side by side)
were two pages with two palettes, and the desk's three halves could all be on at once. He
wanted one app: four tabs, one in front at a time. The side-by-side case that mattered, a
file next to the chat, became the chat's own peek pane. The desk's single script, whose
halves borrowed each other's helpers, was split into `zipper/web/tabs/` with the shared
helpers in `tabs/common.py`, so a tab can load without the others.

Presence changed with it: being on another tab of the app now counts as away at once, where
before only a closed page did (90 s of silence). A reply he can't see from the Dashboard
should ping his phone.

---

## 2026-11-17 — every zipper goes through a gateway

- **A zipper used to run its own bot with the real token in its `.env`**, and the shared
  gateway was only for friends' zippers built from invite codes. Two setups meant two
  sets of instructions, and a self-hoster who later wanted a second zipper had to move the
  first by hand (zipper-0 did, on 2026-11-16). Now the bot always talks to a relay
  (`DISCORD_RELAY`), and `zipper discord connect` makes the machine's gateway and pairs
  the zipper with a code. `GATEWAY_IGNORE_GUILDS` went with it: it existed only so the
  gateway stayed out of servers served by a zipper sharing its token directly.
- **`zipper secret DISCORD_TOKEN` no longer sets Discord up.** The real token belongs to
  the gateway, a container the zipper cannot write to, so it is typed on the machine.

## 2026-11-17 — the bot's status line is gone

- **The bot used to set its Discord status to one word** (*Working*, *Thinking*, *Testing*,
  *Waiting*) from `zipper/presence.py`, every 30 seconds. On the shared gateway one bot is
  every zipper's, so the relay drops status updates, and the loop ran for nothing. It was
  removed rather than made shared: any shared status is either meaningless or shows one
  person's activity to everyone. The gateway's bot is always online, so offline means it
  is down; each thread's typing indicator says a zipper is working. (It was invisible for an
  hour, which made it look broken.)

## 2026-10-25 — plugins became scoops

- **"Plugin" collided with Claude Code**, which has plugins of its own (and skills,
  connectors, MCP servers), so every sentence about one needed a qualifier. Zipper's
  parts are now *scoops*, a name from zipper anatomy (moulded zipper teeth). `plugins/` is
  `scoops/`, `plugin.json` is `scoop.json`, the setting is `scoops.<name>` and the command
  is `zipper scoop`.
- **The old name still works where something outside the repo holds it.** `zipper
  plugin` is an alias, because vaults made before the rename have it in their CLAUDE.md.
  A settings file that says `plugins` is read as `scoops` and written back under
  `plugins`, so a rollback or a process from before the rename never finds its settings
  gone; `zipper settings migrate` renames it when the operator chooses. Queue rows saved
  with a `plugin` field still find their guide.

## 2026-10-14 — the dashboard's basic-auth dialog

- **A browser's basic-auth prompt is not a page**, so no password manager can fill it:
  every sign-in meant opening the vault and copying the password. The dashboard now
  redirects to a `/login` form and keeps a session cookie; basic credentials still
  work for scripts. `tests/shot.py` sends them up front, since nothing challenges a
  browser any more and Playwright only answers a challenge.

## 2026-10-14 — `stop` from Discord

- **"No interrupt" was decided on 2026-09-17** (a follow-up should land after the turn,
  not steer it), and it held for queued messages. What it left out was a way to end a
  turn from the phone: a wrong turn could only be waited out, or closed at a keyboard.
  The bare word `stop` now ends the turn and drops its queue; anything else still waits.
- **Signalling the turn's process group was not enough.** Claude Code starts each tool
  in a group of its own, so in testing a `sleep 120` outlived the `claude` that ran it.
  `stopturn` walks the process tree instead, read before anything is signalled.

## 2026-09-29 — one night: the core, plugins, cards, and setup by conversation

Replaced, all through PRs #1–#9:

- **`zipper/inputs/` and `ZIPPER_INPUTS`** became `plugins/<name>/` with manifests, loaded
  only when the settings file turns them on. The dashboard, passes, digest, backup and host
  access became plugins too.
- **The global `zipper fetch` and its hourly timer** became a timer per plugin
  (`poll_minutes`) and `zipper pull --due` every five minutes. `fetch` survives as an alias.
- **`zipper.settings.json` in the checkout** became one `settings.json` in the vault, found
  through `ZIPPER_VAULT`. Settings had moved out of `.env` only that morning.
- **The interactive `zipper setup` wizard** (a numbered checklist on stdin, each input's
  `setup(w)`) became a setup guide in a new vault's `CLAUDE.md`, walked through by Claude and
  deleted section by section, with `zipper secret` for tokens.
- **The hand-written dashboard page** (`page()` laying out ten panels in one function) became
  rows of cards from settings; his personal panels moved into his vault.
- **The 900-second limit on a Discord turn** was removed outright.

What it cost to learn:

- **A killed turn loses its reply.** The 900s cap killed a fifteen-minute build over Discord
  mid-push; the Stop hook runs inside the process, so the answer died with it and nothing was
  logged. The next message resumed the session and Claude filled the gap with "No response
  requested."
- **A message queued behind a long turn was reported failed and then answered into the void.**
  Its echo wait timed out at 120s, the delivery fingerprint was cleared, and when it finally
  ran, its reply was not forwarded.
- **A sandbox that inherits a conversation's environment is production.** A test supervisor
  logged a second Discord bot in with the live token and ran a fetch against the live vault.
- **`.gitignore` hid a template.** A root rule for `compose.yml` also matched
  `template/home/compose.yml`; every local test found it on disk, and a fresh clone's init
  made no compose file. CI caught it. Tests now also run from a clean clone.
- **The vault backup had not been pushed for 12 days** (116 commits): `zipper commit`
  committed and stopped. Commit pushes now, and the brief flags a backup a day behind.
- **A new vault crashed on its first commit** and wrote generated views into a `Meta/` that
  did not exist yet.
- **One slow card made the page 8.7s**, waited on once to draw and again to fingerprint, and
  every ten-second poll would have waited again.
- **After #8, zipper-1 read its code folder as its vault**: its image never set
  `ZIPPER_VAULT`, and #8 stopped reading the old settings file's `vault` key. `update`'s check
  passed only because the process running it still had the old value in its environment.

## 2026-09-28 — the Reddit watcher, removed

`zipper reddit` searched Reddit hourly for threads matching a watch list, asked `claude -p`
(no tools, run from `/tmp`) which were worth a reply, and posted the survivors to the
notifications channel. The watch list and the judging standard lived in a vault note, so
no product or market ever appeared in this repo.

Removed because it could not work with the operator's Reddit account. It had been paused
since 09-21. What it taught still applies elsewhere: Reddit 403s anonymous JSON from
datacenter IPs, so any reader needs an OAuth "script" app; a batch the judge failed on was
deliberately not marked seen, so it would be retried rather than silently dropped; and its
timer was not `Persistent`, so a box that had been down wouldn't wake and post hours of
stale links at once. Last code: `zipper/reddit.py` before this commit.

## 2026-09-08 → 09-17 — the Discord delivery bugs

Each of these dropped or misrouted a reply. The rules they left behind are in the
operator's Discord doc; this is what each one cost.

- **Unlocked registry.** `conversations.json` was read-modify-written across processes
  with no lock. The slower writer reverted the other's `last_delivered`, the `Stop` hook
  compared against a stale fingerprint, and the reply was dropped. Long turns lost most.
  Six concurrent writers lost four rows without `convcore.mutate()`, none with it.
- **One provenance slot.** A follow-up sent mid-turn overwrote the fingerprint the running
  turn was about to be judged against, so its reply was read as typed and dropped. Now a
  bounded set.
- **Queued messages aren't user rows.** Claude Code records a mid-turn message as a
  `queue-operation` `enqueue`, not a `user` row, so the hook compared the wrong text.
  `read_turn` now treats `enqueue` as a prompt.
- **Ghost text.** An unsent draft redraws dimmed in an empty input box; `_input_line` read
  it as typed input, so `_submit` burned 20s and reported failure for a message that had
  landed. At least two messages were lost this way. Moot for Discord once delivery went
  headless.
- **Silent drops, endless typing.** The hook swallowed send errors, and the typing
  indicator was cleared after the send, so a failed send left "typing" up forever. The
  clear moved into a `finally` and every decision now goes to `Inbox/forward.log`. The
  root cause of the drop that exposed this was never found.
- **False "disconnected".** Every failed post, including a slow one, said the service was
  down. The bot now checks the service and a second endpoint before saying so.
- **Buffered logs.** The bot ran without `-u`; `"logged in as"` never once reached the
  journal.
- **A turn bigger than the tail** (09-28). The hook read only the transcript's last 1MB;
  a turn that rewrote many large files was 1.7MB, its prompt fell outside the window, and
  the reply was logged `empty turn` and never sent. With no turn start in view, `read_turn`
  now reads the whole file.
- **Panes bound to threads** (09-17). Panes were started with `ZIPPER_DISCORD_THREAD` so a
  keyboard conversation could continue on a phone. Once delivery went headless this
  forwarded typed replies into Discord, and a thread with a pane could start a second
  `claude --resume` on the same transcript. `bind()` was removed and panes moved to
  `local-` ids.

## 2026-09-15 — streaming replies to Discord, removed the same day

For about two hours `hooks/stream_watch.py` posted a Discord reply as it was written,
editing the message in place as more arrived, with `forward_reply.py` on `PostToolUse`
forwarding each block and reconciling at `Stop`. It is gone. `Stop` alone posts the
finished turn, which is what it did before.

It was removed because Abram did not want it, not because it could not be made to work —
by the end it did work. That is the part worth recording: the feature shipped and then
broke five times in one morning, once per concurrency scenario nobody had walked it
through, and each fix was sound. Several conversations sharing one state file. A turn
that had ended being read as still running. A watcher and a hook disagreeing about
whether a message had been delivered, leaving a truncated reply standing as the final
answer. The cost was not the streaming; it was that live editing of a message Discord
keeps no history of has no undo, so every bug destroyed something instead of merely
showing it late.

What survives the removal is the guidance it earned, kept in `CLAUDE.md` because it is
not about Discord: walk every change through several conversations at once, messages
arriving mid-turn, a process killed at any line, and two components answering the same
question differently. Also **overwriting is worse than duplicating**, and **a freshness
check fed by the thing it is checking measures nothing** — the watcher rewrote its own
state file on every post, so the mtime it was gated on never aged out.

The two `~/.claude/settings.json` hooks it needed (`PostToolUse`, `UserPromptSubmit`)
were unwired at the same time. A mid-turn hook is the shape to be suspicious of: it is
the one that cannot be tested without a live conversation to break.

## 2026-09-15 — last-block-only forwarding

For a day `hooks/forward_reply.py` posted exactly one message per turn: the assistant text
block whose row did not stop to call a tool. Earlier blocks were classed as preamble and
deliberately dropped, so the Discord thread read as clean question-and-answer while the
working narration stayed in the terminal.

That rule was introduced on 2026-09-14 to fix a real ordering bug — a 95-character "let me
check" forwarded *instead of* the 3057-character answer behind it — and it fixed it by
suppression, which was the wrong axis. The cost: a phone showed nothing while a long turn
ran, and nothing at all for a turn that ended on a tool call, since no closing row was ever
written. A turn could be worked and still deliver silence.

Replaced by forwarding every block in order, deduped per message uuid. A preamble cannot
displace an answer when the two are not competing for one slot.

Forwarding every block, but still only on `Stop`, lasted about ten minutes in use: the whole
turn arrived in one burst at the end, which is the same silence as before with a longer
message at the end of it. The hook now also runs on `PostToolUse`, so narration reaches the
thread while the turn is still working.

## 2026-09-15 — `/stream`, the reveal that made delivery slower

A `bot/server.py` endpoint that posted a message and then edited it forward a few words at a
time, on a one-second tick, so a reply appeared to type itself. It lived about half an hour.

It was built to answer "would streaming look good in Discord", and it answered a different
question, because **the text was already complete before the first word was posted.** Nothing
upstream streamed: hooks hand over finished messages. So the effect was a typewriter playing
back a finished reply — six seconds to deliver something that had been ready at zero. Strictly
worse latency, no information sooner, and it spent the channel's whole edit budget doing it.

The measurements it produced are the part worth keeping, and they moved to
`hooks/stream_watch.py`: editing once per 0.3s asks ~3.3 edits/s against a limit of about 5
per 5s, discord.py absorbs the 429 by sleeping *inside* the bot, and the visible result is a
stream that freezes for five seconds and lurches — 51 word-by-word edits took 57.9s against a
requested 15.3s, p90 latency 4.51s. At ~1 edit/s the same text took 15.4s, p90 0.99s.

Replaced by reading the tmux pane, which is the only place the words exist before the turn
ends.

## 2026-09-07 — the removal archaeology moved here

The comments this file opens with were, until today, in `zipper/web/conv.py`,
`zipper/web/http.py` and `bot/client.py`. They described the Path A removal (below) in
three places, in the past tense, next to code that had no trace of it left. Each call site
keeps a one-line invariant in the present tense instead.

## 2026-09-06 — Path A: the dashboard's own fixed terminal

Until this date there were **two kinds of conversation**, side by side:

- **Path A** — one fixed conversation owned by the dashboard: tmux session `zipper`, ttyd on
  a fixed port 8801, held in a module-level `TERM` dict in `serve.py`.
- **Path B** — one conversation per Discord thread, owned by `conversations.py`, ttyd on
  8810-8829.

Path A predated threads and was simply never removed when they arrived. It was deleted
whole: the `TERM` dict, `serve.py`'s local `_t()` anchoring helper, and
`conv.deliver_to_claude` (which took a Discord message with no thread and pasted it into
the fixed terminal, starting it if cold).

**Why keeping both cost more than the duplication.** tmux resolves `-t` by prefix, so a bare
`-t zipper` matched `zipper-<any thread>`. Both files carried anchoring workarounds for that
collision, and it still produced: a dead terminal reported as alive, a reaper aimed at
somebody else's pane, and a bound row that read as live forever and blocked `zipper commit`
on every pass. One naming scheme makes that unrepresentable rather than defended against
twice.

**And Path A could not answer.** Every conversation is keyed on a Discord thread, which is
what reply forwarding posts to. A conversation without one is a conversation whose answers
cannot get back out.

The same reasoning removed the fallback in `bot/client.py`: when thread creation fails the
bot now says so, where it used to fall back to the channel id and open a session with
nowhere to reply to.

## 2026-09-06 — `_tagged()`, and eight replies posted to the wrong place

`conv.py` had a `_tagged()` that prefixed `[via discord]` to a delivered message and appended
an instruction to reply by running `zipper discord send`. The reasoning was that the session
had to know where a message came from, because the reply went back the same way.

Both halves became wrong when the `Stop` hook (`hooks/forward_reply.py`) took over
forwarding. The session neither sends nor needs to know: provenance is recorded at delivery
(`conversations.note_delivery`) and read back from the registry, where it is a fact the bot
can look up rather than a fact sitting in the context window forever.

Removing it also removed a real failure. The tag only ever landed on the message that
*started* a conversation, so a session that began on a phone and continued at the keyboard
still looked like Discord — and on 2026-09-06 that produced **eight replies posted to
Discord for messages typed at the terminal**. Routing is per-turn now, and nothing about it
is inferred from the prompt.

## 2026-09-06 — the second thing called the queue

There were two: `Inbox/feed.json` (the real one), and a `Meta/Queue.md` that diffed the
notes against a hand-rolled baseline in `Inbox/state.json`, reset by `zipper queue`.
Clearing the wrong one was silent and cost an hour on 2026-09-03. Git already answers what
that baseline answered.

`zipper queue` still runs and prints a deprecation line; it resets nothing. `runqueue.py`
unlinked a leftover `state.json` on every run for a year of hourly fetches — that cleanup
was removed on 2026-09-07.

## 2026-09-03 — the laptop era ended

Zipper ran on his Mac: a `Brain.app` launcher, a `Scripts/` directory inside the vault, ttyd
and tmux from Homebrew, and reconciliation something `launchd` could drive. All of it now
runs on the Debian VPS under systemd.

Two scars remain in the code on purpose:

- `zipper/web/base.py` and `claude-session.sh` prepend `~/.local/bin`, `/opt/homebrew/bin`
  and `/usr/local/bin` to `PATH`. Finder launched an app with
  `/usr/bin:/bin:/usr/sbin:/sbin`, where none of `ttyd`, `tmux`, `gh` or `claude` existed, so
  every shell-out failed silently — including `gh auth token`, which meant a launch-time
  fetch quietly wrote public-repo data over the notes. The Homebrew path is dead weight on
  Debian; the habit of not trusting an inherited `PATH` is not.
- `core.SKIP_DIRS` still lists `Scripts`. The directory was deleted from the vault on
  2026-09-03 and the entry now excludes nothing.

`ZIPPER_VAULT` exists because of this move: the code no longer has to live inside the data.
Its fallback — the parent directory — is the old `<vault>/Scripts/` layout.

## 2026-09-03 — `zipper-web` stopped killing its own terminals

The unit had no `KillMode`, so systemd's default control-group kill took ttyd and the tmux
server down with the service on every restart. From the browser that looked like the
terminal disconnecting at random. `KillMode=process` fixed it; conversations now survive a
`systemctl restart zipper-web`. Verify with `tmux ls` — the same creation time means the
conversation lived.

The same change added `Environment=HOME=/root`, so a service-started session reads
`~/.gitconfig` and the stored GitHub credentials instead of committing as `root@<hostname>`.
