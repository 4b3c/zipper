"""aiohttp HTTP server — all handle_* route handlers."""

import asyncio
import io
import discord
from aiohttp import web

from utils.text import smart_split

# Discord's upload limit for a server without boosts. The HTTP app's own body limit
# (bot/__init__.py) sits above it, so an oversized file gets this check's clear 400
# rather than aiohttp's bare "Content Too Large" at 1 MiB.
SEND_MAX_BYTES = 8 * 1024 * 1024
from bot.client import client, post_to_zipper, resolve_thread, failure_notice

# Active typing tasks keyed by thread_id
_typing_tasks: dict[int, asyncio.Task] = {}


async def _typing_loop(channel):
    """Send a typing indicator every 8 seconds until cancelled."""
    while True:
        try:
            await channel._state.http.send_typing(channel.id)
        except Exception as e:
            print(f"[discord] typing error: {e}")
        await asyncio.sleep(8)


async def handle_inject(request: web.Request) -> web.Response:
    """Forward a synthetic prompt to zipper for a given thread."""
    try:
        body = await request.json()
        prompt = body.get("prompt", "").strip()
        thread_id = body.get("thread_id")
        if not prompt:
            return web.json_response({"error": "prompt required"}, status=400)
        if thread_id is None:
            return web.json_response({"error": "thread_id required"}, status=400)
        try:
            thread_id = int(thread_id)
        except (TypeError, ValueError):
            return web.json_response({"error": "thread_id must be an integer"}, status=400)

        async def _inject():
            # post_to_zipper returns (ok, error). Binding the pair to `ok` made
            # every inject look successful -- a non-empty tuple is always truthy
            # -- so a dropped synthetic prompt said nothing at all.
            ok, err = await post_to_zipper(prompt, thread_id)
            if not ok:
                notice = await failure_notice(err)
                if notice:
                    thread = await resolve_thread(thread_id)
                    if thread:
                        await thread.send(notice)

        asyncio.create_task(_inject())
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_send(request: web.Request) -> web.Response:
    """Send a message and/or file synchronously and return its ID."""
    try:
        # Handle both JSON and multipart requests
        if request.content_type and 'multipart' in request.content_type:
            reader = await request.multipart()
            fields = {}
            file_data = None
            file_name = "file"
            async for field in reader:
                if field.name == "file":
                    file_name = field.filename or "file"
                    file_data = await field.read()
                else:
                    fields[field.name] = await field.text()
            message = fields.get("message", "").strip()
            thread_id = fields.get("thread_id")
            silent = fields.get("silent") in ("1", "true")
            ping = fields.get("ping") in ("1", "true")
        else:
            body = await request.json()
            message = body.get("message", "").strip()
            thread_id = body.get("thread_id")
            silent = bool(body.get("silent"))
            ping = bool(body.get("ping"))
            file_data = None
            file_name = "file"

        if not message and not file_data:
            return web.json_response({"error": "message or file required"}, status=400)
        if not client.is_ready():
            return web.json_response({"error": "discord client not ready"}, status=503)

        # Import at call time to pick up the module-level DISCORD_CHANNEL_ID set by __init__
        import bot.client as _client_mod
        channel_id = _client_mod.DISCORD_CHANNEL_ID
        target = client.get_channel(int(thread_id)) if thread_id else client.get_channel(channel_id)
        if target is None:
            return web.json_response({"error": "channel not found"}, status=404)

        # Prepare file attachment if provided
        file_obj = None
        if file_data:
            if len(file_data) > SEND_MAX_BYTES:
                return web.json_response({
                    "error": f"file too large: {len(file_data) / 1024 / 1024:.1f}MB (Discord limit: 8MB)"
                }, status=400)
            file_obj = discord.File(io.BytesIO(file_data), filename=file_name)

        # `silent` is Discord's @silent: the message shows and marks the thread
        # unread, but buzzes nobody. `ping` is the opposite, for a reply to a
        # desk conversation he has walked away from: it mentions the server's
        # owner, which notifies him whether or not he is a member of the thread
        # (a desk thread he has never typed in has no members to notify).
        if ping and message and getattr(target, "guild", None) and target.guild.owner_id:
            message = "<@%d> %s" % (target.guild.owner_id, message)
        try:
            last_msg = None
            if message:
                chunks = smart_split(message)
                for i, chunk in enumerate(chunks):
                    # attach file to the last chunk only
                    f = file_obj if (i == len(chunks) - 1 and file_obj) else None
                    last_msg = await asyncio.wait_for(
                        target.send(chunk, file=f, silent=silent), timeout=60)
            else:
                last_msg = await asyncio.wait_for(target.send(file=file_obj, silent=silent),
                                                  timeout=60)
            return web.json_response({"ok": True, "message_id": str(last_msg.id)})
        except asyncio.TimeoutError:
            return web.json_response({"error": "send timed out"}, status=504)
        except Exception as e:
            return web.json_response({"error": f"send failed: {type(e).__name__}: {str(e)}"}, status=500)
    except Exception as e:
        return web.json_response({"error": f"send error: {str(e)}"}, status=500)


async def handle_history(request: web.Request) -> web.Response:
    """Return recent messages from a channel or thread."""
    try:
        body = await request.json()
        if not client.is_ready():
            return web.json_response({"error": "discord client not ready"}, status=503)
        thread_id = body.get("thread_id")
        limit = min(int(body.get("limit", 20)), 100)
        import bot.client as _client_mod
        channel_id = _client_mod.DISCORD_CHANNEL_ID
        target = client.get_channel(int(thread_id)) if thread_id else client.get_channel(channel_id)
        if target is None:
            return web.json_response({"error": "channel not found"}, status=404)
        messages = []
        async for msg in target.history(limit=limit):
            entry = {
                "id": str(msg.id),
                "author": msg.author.display_name,
                "content": msg.content,
                "timestamp": msg.created_at.isoformat(),
                "mine": msg.author == client.user,
            }
            if msg.thread:
                entry["thread_id"] = str(msg.thread.id)
            messages.append(entry)
        return web.json_response({"messages": messages})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_edit(request: web.Request) -> web.Response:
    """Edit a message by ID."""
    try:
        body = await request.json()
        if not client.is_ready():
            return web.json_response({"error": "discord client not ready"}, status=503)
        message_id = body.get("message_id")
        content = body.get("content", "").strip()
        if not message_id or not content:
            return web.json_response({"error": "message_id and content required"}, status=400)
        thread_id = body.get("thread_id")
        import bot.client as _client_mod
        channel_id = _client_mod.DISCORD_CHANNEL_ID
        target = client.get_channel(int(thread_id)) if thread_id else client.get_channel(channel_id)
        if target is None:
            return web.json_response({"error": "channel not found"}, status=404)
        msg = await target.fetch_message(int(message_id))
        await msg.edit(content=content)
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_react(request: web.Request) -> web.Response:
    """Add a reaction to a message."""
    try:
        body = await request.json()
        if not client.is_ready():
            return web.json_response({"error": "discord client not ready"}, status=503)
        message_id = body.get("message_id")
        emoji = body.get("emoji", "").strip()
        if not message_id or not emoji:
            return web.json_response({"error": "message_id and emoji required"}, status=400)
        if emoji.startswith("<:") or emoji.startswith("<a:"):
            return web.json_response({"error": "custom server emoji not supported, use standard unicode emoji only"}, status=400)
        thread_id = body.get("thread_id")
        import bot.client as _client_mod
        channel_id = _client_mod.DISCORD_CHANNEL_ID
        target = client.get_channel(int(thread_id)) if thread_id else client.get_channel(channel_id)
        if target is None:
            return web.json_response({"error": "channel not found"}, status=404)
        msg = await target.fetch_message(int(message_id))
        await msg.add_reaction(emoji)
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


async def handle_typing(request: web.Request) -> web.Response:
    """Start or stop the typing indicator for a thread."""
    try:
        body = await request.json()
        thread_id = body.get("thread_id")
        active = body.get("active", False)
        if thread_id is None:
            return web.json_response({"error": "thread_id required"}, status=400)
        thread_id = int(thread_id)

        existing = _typing_tasks.pop(thread_id, None)
        if existing:
            existing.cancel()

        if active:
            if not client.is_ready():
                return web.json_response({"error": "discord client not ready"}, status=503)
            channel = client.get_channel(thread_id) or await client.fetch_channel(thread_id)
            await channel._state.http.send_typing(channel.id)
            _typing_tasks[thread_id] = asyncio.create_task(_typing_loop(channel))

        return web.json_response({"ok": True})
    except Exception as e:
        print(f"[discord] typing setup error: {e}")
        return web.json_response({"error": str(e)}, status=500)


async def handle_thread(request: web.Request) -> web.Response:
    """Open a thread on a new channel message and return its id.

    Zipper's own messages never come back through on_message -- the client
    ignores itself -- so a conversation that starts on this side has no thread
    unless one is made deliberately. That is what this is for: adopting a
    session that began in the terminal so it can be carried on from a phone.

    `channel_id` puts it in another channel (a topic's own); replies in its
    thread reach Zipper like any thread's, wherever the channel is.
    """
    try:
        body = await request.json()
        message = (body.get("message") or "").strip()
        name = (body.get("name") or message or "conversation")[:60]
        if not message:
            return web.json_response({"error": "message required"}, status=400)
        if not client.is_ready():
            return web.json_response({"error": "discord client not ready"}, status=503)
        import bot.client as _client_mod
        channel_id = int(body.get("channel_id") or _client_mod.DISCORD_CHANNEL_ID)
        channel = client.get_channel(channel_id)
        if channel is None:
            return web.json_response({"error": f"channel {channel_id} not found"}, status=404)
        # `silent`: a thread opened from the dashboard's desk view. He is at the
        # desk, so neither the starter message nor the thread should buzz his phone.
        silent = bool(body.get("silent"))
        msg = await channel.send(smart_split(message)[0], silent=silent)
        thread = await msg.create_thread(name=name, auto_archive_duration=1440)
        for chunk in smart_split(message)[1:]:
            await thread.send(chunk, silent=silent)
        return web.json_response({"ok": True, "thread_id": str(thread.id),
                                  "message_id": str(msg.id)})
    except Exception as e:
        return web.json_response({"error": f"{type(e).__name__}: {e}"}, status=500)


async def handle_threadinfo(request: web.Request) -> web.Response:
    """The Discord-side name of a thread.

    The list in the dashboard should read exactly like Discord does, and Discord
    is the only thing that knows what it called a thread -- a title guessed from
    the message that started one drifts the moment anybody renames it.
    """
    try:
        body = await request.json()
        thread_id = body.get("thread_id")
        if thread_id is None:
            return web.json_response({"error": "thread_id required"}, status=400)
        thread = await resolve_thread(int(thread_id))
        if thread is None:
            return web.json_response({"error": "thread not found"}, status=404)
        return web.json_response({"ok": True, "name": getattr(thread, "name", ""),
                                  "archived": bool(getattr(thread, "archived", False))})
    except Exception as e:
        return web.json_response({"error": f"{type(e).__name__}: {e}"}, status=500)


async def handle_threadrename(request: web.Request) -> web.Response:
    """Rename a thread.

    A conversation started from the dashboard opens its thread before anyone
    knows what it is about, so the thread is born with a placeholder name. Once
    Claude has titled the conversation, the thread should say the same thing --
    otherwise the phone shows a list of timestamps and finding the right one
    means opening all of them.
    """
    try:
        body = await request.json()
        thread_id = body.get("thread_id")
        name = (body.get("name") or "").strip()[:100]
        if thread_id is None or not name:
            return web.json_response({"error": "thread_id and name required"}, status=400)
        thread = await resolve_thread(int(thread_id))
        if thread is None:
            return web.json_response({"error": "thread not found"}, status=404)
        if getattr(thread, "archived", False):
            # Discord refuses any edit to an archived thread except unarchiving it,
            # so the rename rides on that and the thread goes straight back: a
            # settled conversation still gets its title, and stays settled.
            await thread.edit(name=name, archived=False)
            await thread.edit(archived=True)
        else:
            await thread.edit(name=name)
        return web.json_response({"ok": True, "name": name})
    except Exception as e:
        return web.json_response({"error": f"{type(e).__name__}: {e}"}, status=500)


async def handle_threadarchive(request: web.Request) -> web.Response:
    """Archive a thread: it leaves the active list without a notification, and
    the next message posted in it -- by either side -- brings it back."""
    try:
        body = await request.json()
        thread_id = body.get("thread_id")
        if thread_id is None:
            return web.json_response({"error": "thread_id required"}, status=400)
        thread = await resolve_thread(int(thread_id))
        if thread is None:
            return web.json_response({"error": "thread not found"}, status=404)
        if not getattr(thread, "archived", False):
            await thread.edit(archived=True)
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": f"{type(e).__name__}: {e}"}, status=500)


async def handle_status(request: web.Request) -> web.Response:
    """Show or clear a thread's status message (bot/status.py)."""
    from bot import status
    try:
        body = await request.json()
        thread_id = body.get("thread_id")
        if thread_id is None:
            return web.json_response({"error": "thread_id required"}, status=400)
        slot = body.get("slot") or "turn"
        if slot not in ("turn", "review"):
            return web.json_response({"error": "unknown slot %r" % slot}, status=400)
        if body.get("active"):
            if not client.is_ready():
                return web.json_response({"error": "discord client not ready"}, status=503)
            res = await status.start(int(thread_id), slot, body.get("label") or "",
                                     silent=bool(body.get("silent")))
        else:
            res = await status.stop(int(thread_id), slot, body.get("label") or "")
        return web.json_response(res)
    except Exception as e:
        print(f"[discord] status error: {e}")
        return web.json_response({"error": str(e)}, status=500)


async def handle_secretask(request: web.Request) -> web.Response:
    """Post a button that opens a private form for one secret (bot/secretask.py)."""
    from bot import secretask
    try:
        body = await request.json()
        thread_id = int(body.get("thread_id") or 0)
        name = str(body.get("name") or "")
        kind = str(body.get("kind") or "env")
        label = " ".join(str(body.get("label") or name).split())[:80] or name
        bad = secretask.check(name, kind)
        if bad:
            return web.json_response({"error": bad}, status=400)
        if not client.is_ready():
            return web.json_response({"error": "discord client not ready"}, status=503)
        thread = await resolve_thread(thread_id)
        if thread is None or not secretask.is_home(getattr(thread, "guild", None)):
            return web.json_response({"error": "no such thread in this zipper's server"}, status=404)
        replaced = []
        nonce = secretask.new_ask(thread_id, name, label, kind, replaced)
        msg = await secretask.post(thread, nonce, label)
        secretask.set_message(nonce, msg.id)
        for mid in replaced:
            try:
                old = await thread.fetch_message(int(mid))
                await old.edit(content="🔒 **%s**: replaced by the newer button below." % label, view=None)
            except Exception:
                pass
        return web.json_response({"ok": True, "message_id": str(msg.id)})
    except Exception as e:
        return web.json_response({"error": f"{type(e).__name__}: {e}"}, status=500)


_finishing = set()


async def handle_secretanswer(request: web.Request) -> web.Response:
    """A value typed into the desk's form for an ask (zipper/web/desk_secret.py).
    The same claim as Discord's form, so one ask is saved once whichever door
    answers it. The value is never logged or echoed."""
    from bot import secretask
    try:
        body = await request.json()
        ask, why = secretask.claim(str(body.get("nonce") or ""), str(body.get("value") or ""),
                                   str(body.get("thread_id") or ""))
        if why:
            return web.json_response({"ok": False, "error": why})
        # Answered before the write: a Google sign-in can take seconds, and the
        # conversation hears the outcome through `[secret]` either way.
        t = asyncio.create_task(secretask.finish(ask, ask.pop("value")))
        _finishing.add(t)                       # a bare task can be collected mid-write
        t.add_done_callback(_finishing.discard)
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"ok": False, "error": type(e).__name__}, status=500)


def setup_routes(app: web.Application):
    app.router.add_post("/send", handle_send)
    app.router.add_post("/secretask", handle_secretask)
    app.router.add_post("/secretanswer", handle_secretanswer)
    app.router.add_post("/history", handle_history)
    app.router.add_post("/edit", handle_edit)
    app.router.add_post("/react", handle_react)
    app.router.add_post("/inject", handle_inject)
    app.router.add_post("/typing", handle_typing)
    app.router.add_post("/status", handle_status)
    app.router.add_post("/thread", handle_thread)
    app.router.add_post("/threadinfo", handle_threadinfo)
    app.router.add_post("/threadrename", handle_threadrename)
    app.router.add_post("/threadarchive", handle_threadarchive)
