"""Secrets through a Discord form (bot/secretask.py) and the relay's scoping of the
replies (gateway/relay.py). No Discord: interactions are fakes with the same shape."""
import asyncio, json, os, sys, tempfile, types, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix='zipper-secretask-')
_ENV = dict(os.environ)
os.environ.update(DISCORD_TOKEN='x', DISCORD_CHANNEL_ID='100',
                  ZIPPER_SETTINGS=os.path.join(TMP, 'settings.json'),
                  ZIPPER_ENV_FILE=os.path.join(TMP, 'env'),
                  ZIPPER_VAULT=os.path.join(TMP, 'vault'))
import discord                                      # noqa: E402
import bot.client as bc                             # noqa: E402
from bot import secretask                           # noqa: E402
from gateway import registry, relay                 # noqa: E402
os.environ.clear()
os.environ.update(_ENV)

HOME, OTHER, OWNER = 10, 20, 7


class Response:
    def __init__(self):
        self.modal, self.sent = None, []

    async def send_modal(self, m):
        self.modal = m

    async def send_message(self, text, ephemeral=False):
        self.sent.append((text, ephemeral))


def interaction(kind, custom_id, user=OWNER, guild=HOME, value=None):
    data = {'custom_id': custom_id}
    if value is not None:
        data['components'] = [{'type': 1, 'components': [{'type': 4, 'custom_id': 'v',
                                                           'value': value}]}]
    edits = []

    async def edit(**kw):
        edits.append(kw)
    return types.SimpleNamespace(
        type=kind, data=data, user=types.SimpleNamespace(id=user),
        guild=types.SimpleNamespace(id=guild, owner_id=OWNER), response=Response(),
        message=types.SimpleNamespace(edit=edit), edits=edits)


class SecretFormTest(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = os.path.join(self.dir, 'env')
        for target, value in ((secretask, 'PATH'), ):
            p = mock.patch.object(target, value, os.path.join(self.dir, 'asks.json'))
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(secretask.core, 'ENV_FILE', self.env)
        p.start()
        self.addCleanup(p.stop)
        home = types.SimpleNamespace(guild=types.SimpleNamespace(id=HOME))
        p = mock.patch.object(bc.client, 'get_channel', return_value=home)
        p.start()
        self.addCleanup(p.stop)
        self.told = []

        async def tell(prompt, thread_id, **kw):
            self.told.append((prompt, thread_id))
            return True, ''
        p = mock.patch.object(bc, 'post_to_zipper', tell)
        p.start()
        self.addCleanup(p.stop)

    async def tap_and_submit(self, nonce, value, **kw):
        btn = interaction(discord.InteractionType.component, secretask.BUTTON + nonce, **kw)
        await secretask.on_interaction(btn)
        form = interaction(discord.InteractionType.modal_submit, secretask.FORM + nonce,
                           value=value, **kw)
        await secretask.on_interaction(form)
        return btn, form

    async def test_the_value_reaches_env_and_never_the_conversation(self):
        nonce = secretask.new_ask(555, 'OPENAI_API_KEY', 'OpenAI key', 'env')
        btn, form = await self.tap_and_submit(nonce, '  sk-secret-value  ')
        self.assertIsNotNone(btn.response.modal)
        self.assertEqual(btn.response.modal.custom_id, secretask.FORM + nonce)
        with open(self.env) as fh:
            self.assertIn('OPENAI_API_KEY=sk-secret-value', fh.read())
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.told[0][1], 555)
        self.assertNotIn('sk-secret-value', self.told[0][0])
        self.assertTrue(all(e for _, e in form.response.sent))       # ephemeral only
        self.assertIsNone(form.edits[0]['view'])                     # button gone
        # Once: the same button and form do nothing more.
        btn2, form2 = await self.tap_and_submit(nonce, 'other')
        self.assertIsNone(btn2.response.modal)
        with open(self.env) as fh:
            self.assertNotIn('other', fh.read())

    async def test_only_the_owner_and_only_at_home(self):
        nonce = secretask.new_ask(555, 'KEY', 'k', 'env')
        btn, _ = await self.tap_and_submit(nonce, 'v', user=99)
        self.assertIsNone(btn.response.modal)
        self.assertIn('owner', btn.response.sent[0][0])
        # Another zipper's server: not even an answer -- its own bot answers there.
        btn, form = await self.tap_and_submit(nonce, 'v', guild=OTHER)
        self.assertEqual((btn.response.sent, btn.response.modal, form.response.sent), ([], None, []))
        self.assertFalse(os.path.exists(self.env))
        self.assertIsNotNone(secretask.peek(nonce))                 # still unspent

    async def test_line_breaks_are_refused_and_the_button_still_works(self):
        nonce = secretask.new_ask(555, 'KEY', 'k', 'env')
        _, form = await self.tap_and_submit(nonce, 'abc\nEVIL=1')
        self.assertIn('line break', form.response.sent[0][0])
        self.assertFalse(os.path.exists(self.env))
        await self.tap_and_submit(nonce, 'abc')
        with open(self.env) as fh:
            self.assertEqual(fh.read().count('KEY='), 1)

    async def test_no_character_that_splits_a_line_gets_through(self):
        # Everything str.splitlines() breaks on, plus other invisibles. Each would be a
        # second .env variable the next time the file is rewritten.
        for ch in '\n\r\x00\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029\x7f\t':
            nonce = secretask.new_ask(555, 'KEY', 'k', 'env')
            _, form = await self.tap_and_submit(nonce, 'abc%sINJECTED=1' % ch)
            self.assertIn('line break', form.response.sent[0][0], repr(ch))
        self.assertFalse(os.path.exists(self.env))
        # And the writer itself refuses, whoever calls it.
        from zipper import setup
        with self.assertRaises(ValueError):
            setup.env_set('KEY', 'abc\u2028INJECTED=1', self.env)

    async def test_webcal_and_capitals_become_fetchable_links(self):
        for given, want in (('webcal://cal.example/x.ics', 'https://cal.example/x.ics'),
                            ('WEBCAL://cal.example/x.ics', 'https://cal.example/x.ics'),
                            ('HTTPS://cal.example/x.ics', 'https://cal.example/x.ics')):
            self.assertEqual(secretask.clean('calendar', given), (want, None))

    async def test_a_failed_fetch_never_quotes_the_link(self):
        def ingest(a):
            print('fetch failed: <urlopen error bad path /feed/SECRETTOKEN123>')
            return 1
        with mock.patch('zipper.ics.cmd_ingest_ics', ingest), \
                mock.patch('zipper.scoops.is_enabled', return_value=True):
            said = secretask.store({'kind': 'calendar', 'name': 'canvas', 'label': 'Canvas'},
                                   'https://canvas.example/feed/SECRETTOKEN123')
        self.assertNotIn('SECRETTOKEN', said)
        self.assertIn('could not be fetched', said)

    async def test_a_calendar_link_is_ingested_under_its_label(self):
        nonce = secretask.new_ask(555, 'canvas', 'Canvas feed', 'calendar')
        seen = {}

        def ingest(a):
            seen.update(source=a.source, label=a.label)
            print('  remembered in Inbox/calendars.json')
            print('canvas: 3 event(s), 2 upcoming -> Inbox/calendar-canvas.json')
            return 0
        with mock.patch('zipper.ics.cmd_ingest_ics', ingest), \
                mock.patch('zipper.scoops.is_enabled', return_value=True):
            _, form = await self.tap_and_submit(nonce, 'https://canvas.example/feed/abc.ics')
        self.assertEqual(seen, {'source': 'https://canvas.example/feed/abc.ics', 'label': 'canvas'})
        self.assertIn('2 upcoming', self.told[0][0])
        self.assertNotIn('canvas.example', self.told[0][0])
        nonce = secretask.new_ask(555, 'google', 'Google', 'calendar')
        _, form = await self.tap_and_submit(nonce, 'not a link')
        self.assertIn("isn't a calendar link", form.response.sent[0][0])

    async def test_a_google_sign_in_trades_the_code_and_never_quotes_it(self):
        from zipper import google
        code = '4/0AeanS0aSECRETCODE_' + 'x' * 30
        landed = 'http://localhost/?iss=https://accounts.google.com&code=%s&scope=x' % code
        seen = []
        with mock.patch.object(google, 'exchange', lambda c: seen.append(c) or {}):
            nonce = secretask.new_ask(555, 'google', 'Google sign-in', 'google')
            # A wrong paste is refused before the ask is spent: the button still works.
            _, form = await self.tap_and_submit(nonce, 'https://example.com/nothing')
            self.assertIn('no code', form.response.sent[0][0])
            self.assertEqual((seen, self.told), ([], []))
            await self.tap_and_submit(nonce, landed)
        self.assertEqual(seen, [code])
        self.assertIn('Google is signed in', self.told[0][0])
        self.assertNotIn('SECRETCODE', self.told[0][0])
        self.assertFalse(os.path.exists(self.env))      # the code itself is never stored

    async def test_a_refused_google_code_says_why_without_the_code(self):
        import io, urllib.error
        from zipper import google
        code = '4/0AeanS0aSECRETCODE_' + 'x' * 30

        def refuse(c):
            raise urllib.error.HTTPError('u', 400, 'bad', {}, io.BytesIO(
                b'{"error": "invalid_grant", "error_description": "%s"}' % code.encode()))
        with mock.patch.object(google, 'exchange', refuse):
            said = secretask.store({'kind': 'google', 'name': 'google', 'label': 'G'},
                                   'http://localhost/?code=' + code)
        self.assertIn('expired', said)
        self.assertNotIn('SECRETCODE', said)
        said = google.save_pasted('http://localhost/?error=access_denied')
        self.assertIn('access_denied', said)

    async def test_the_desk_answers_the_same_ask_once(self):
        nonce = secretask.new_ask(555, 'KEY', 'k', 'env')
        secretask.set_message(nonce, 42)
        # From another conversation's page: refused, and still open.
        self.assertEqual(secretask.claim(nonce, 'v', '556')[0], None)
        self.assertIsNotNone(secretask.peek(nonce))
        _, why = secretask.claim(nonce, 'a\nB=1', '555')
        self.assertIn('line break', why)
        self.assertIsNotNone(secretask.peek(nonce))
        edits = []

        async def edit(**kw):
            edits.append(kw)

        async def fetch(mid):
            self.assertEqual(mid, 42)
            return types.SimpleNamespace(edit=edit)

        async def thread(tid):
            return types.SimpleNamespace(fetch_message=fetch)
        ask, why = secretask.claim(nonce, ' desk-value ', '555')
        self.assertIsNone(why)
        with mock.patch.object(bc, 'resolve_thread', thread):
            await secretask.finish(ask, ask.pop('value'))
        with open(self.env) as fh:
            self.assertIn('KEY=desk-value', fh.read())
        self.assertIsNone(edits[0]['view'])                         # Discord's button gone
        self.assertNotIn('desk-value', self.told[0][0])
        # Discord after the desk: told, not saved again.
        btn, _ = await self.tap_and_submit(nonce, 'late')
        self.assertIsNone(btn.response.modal)
        with open(self.env) as fh:
            self.assertNotIn('late', fh.read())

    async def test_a_new_ask_replaces_the_open_one_for_the_same_thing(self):
        from zipper.web import desk_secret
        old = secretask.new_ask(555, 'KEY', 'k', 'env')
        secretask.set_message(old, 41)
        other = secretask.new_ask(555, 'OTHER', 'o', 'env')
        replaced = []
        new = secretask.new_ask(555, 'KEY', 'k', 'env', replaced)
        self.assertEqual(replaced, ['41'])
        self.assertIsNone(secretask.claim(old, 'v', '555')[0])     # the old form takes nothing
        self.assertIsNotNone(secretask.peek(other))                # a different name is untouched
        with mock.patch.object(desk_secret, 'PATH', secretask.PATH):
            got = {a['nonce']: a['state'] for a in desk_secret.asks('555')}
        self.assertEqual(got, {old: 'replaced', other: 'open', new: 'open'})

    async def test_the_desk_lists_asks_without_values(self):
        from zipper.web import desk_secret
        nonce = secretask.new_ask(555, 'KEY', 'Key', 'env')
        secretask.new_ask(556, 'OTHER', 'o', 'env')
        with mock.patch.object(desk_secret, 'PATH', secretask.PATH):
            got = desk_secret.asks('555')
            self.assertEqual([(a['nonce'], a['name'], a['state']) for a in got], [(nonce, 'KEY', 'open')])
            ask, _ = secretask.claim(nonce, 'v', '555')
            self.assertEqual(desk_secret.asks('555')[0]['state'], 'saved')
            self.assertNotIn('v', json.dumps([sorted(a) for a in desk_secret.asks('555')]))

    def test_asks_are_checked(self):
        self.assertIsNone(secretask.check('google', 'google'))
        self.assertIsNotNone(secretask.check('OTHER', 'google'))
        self.assertIsNone(secretask.check('API_KEY', 'env'))
        self.assertIsNotNone(secretask.check('bad name', 'env'))
        self.assertIsNone(secretask.check('canvas', 'calendar'))
        self.assertIsNotNone(secretask.check('../x', 'calendar'))
        self.assertIsNotNone(secretask.check('X', 'shell'))


class RelayInteractionTest(unittest.IsolatedAsyncioTestCase):

    async def test_replies_only_to_clicks_from_the_zippers_own_server(self):
        reg = registry.Registry(os.path.join(tempfile.mkdtemp(), 'r.json'))
        hub = relay.Hub(reg, 'real')
        hub.feed(json.dumps({'op': 0, 't': 'READY', 'd': {
            'user': {'id': '900'}, 'application': {'id': '900', 'flags': 0}, 'guilds': []}}))
        hub.feed(json.dumps({'op': 0, 't': 'INTERACTION_CREATE', 'd': {
            'id': '4000000001', 'token': 'tok.en_A-1', 'guild_id': '111111'}}))
        hub.feed(json.dumps({'op': 0, 't': 'INTERACTION_CREATE', 'd': {
            'id': '4000000002', 'token': 'tok_B', 'guild_id': '222222'}}))
        ok = lambda g, m, path: hub.allowed(g, m, relay.split_path('/api/v10/' + path)[1])  # noqa
        self.assertTrue(await ok('111111', 'POST', 'interactions/4000000001/tok.en_A-1/callback'))
        self.assertFalse(await ok('222222', 'POST', 'interactions/4000000001/tok.en_A-1/callback'))
        self.assertFalse(await ok('111111', 'POST', 'interactions/4000000001/tok_B/callback'))
        self.assertFalse(await ok('111111', 'POST', 'interactions/4000000002/tok_B/callback'))
        self.assertTrue(await ok('111111', 'PATCH', 'webhooks/900/tok.en_A-1/messages/@original'))
        self.assertFalse(await ok('111111', 'PATCH', 'webhooks/900/tok_B/messages/@original'))
        self.assertFalse(await ok('111111', 'GET', 'webhooks/12345/tok.en_A-1'))
        # Dots are allowed inside a token, never as a whole segment.
        self.assertIsNone(relay.split_path('/api/v10/channels/1/../x')[0])
        self.assertIsNone(relay.split_path('/api/v10/interactions/./x/callback')[0])
        # A click with no server (a DM) is never recorded.
        hub.feed(json.dumps({'op': 0, 't': 'INTERACTION_CREATE', 'd': {
            'id': '4000000003', 'token': 'tok_C'}}))
        self.assertNotIn('4000000003', hub.interactions)


class RelayInteractionHttpTest(unittest.IsolatedAsyncioTestCase):
    """Over HTTP, as discord.py sends it: a reply to a click has no Authorization."""

    async def test_a_click_reply_needs_its_token_not_a_zipper_token(self):
        import aiohttp
        from aiohttp import web
        seen = []

        async def fake(request):
            seen.append((request.method, request.path, request.headers.get('Authorization')))
            return web.Response(status=204)
        up = web.Application()
        up.router.add_route('*', '/api/v10/{p:.*}', fake)
        upr = web.AppRunner(up)
        await upr.setup()
        site = web.TCPSite(upr, '127.0.0.1', 0)
        await site.start()
        old = relay.UPSTREAM_API
        relay.UPSTREAM_API = 'http://127.0.0.1:%d/api' % site._server.sockets[0].getsockname()[1]
        reg = registry.Registry(os.path.join(tempfile.mkdtemp(), 'r.json'))
        hub = relay.Hub(reg, 'real')
        hub.feed(json.dumps({'op': 0, 't': 'READY', 'd': {
            'user': {'id': '900'}, 'application': {'id': '900', 'flags': 0}, 'guilds': []}}))
        hub.feed(json.dumps({'op': 0, 't': 'INTERACTION_CREATE', 'd': {
            'id': '4000000001', 'token': 'tok.A', 'guild_id': '111111'}}))
        rr = web.AppRunner(relay.app(hub))
        await rr.setup()
        site = web.TCPSite(rr, '127.0.0.1', 0)
        await site.start()
        url = 'http://127.0.0.1:%d/api/v10/' % site._server.sockets[0].getsockname()[1]
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(url + 'interactions/4000000001/tok.A/callback?with_response=1',
                                  json={'type': 9}) as r:
                    self.assertEqual(r.status, 204)
                async with s.patch(url + 'webhooks/900/tok.A/messages/@original', json={}) as r:
                    self.assertEqual(r.status, 204)
                for bad in ('interactions/4000000001/tok.B/callback',
                            'interactions/4000000002/tok.A/callback',
                            'webhooks/901/tok.A/messages/@original',
                            'channels/111111/messages'):
                    async with s.post(url + bad, json={}) as r:
                        self.assertIn(r.status, (401, 403), bad)
            self.assertEqual(len(seen), 2)
        finally:
            relay.UPSTREAM_API = old
            await rr.cleanup()
            await upr.cleanup()
            if hub.session:
                await hub.session.close()


if __name__ == '__main__':
    unittest.main()
