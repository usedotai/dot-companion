import asyncio
import ipaddress
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from aiohttp import web
from companion.browser import BrowserSession
from companion.browser_policy import BrowserPolicy

HTML = '''<html><title>Browser fixture</title><body><label>Title<input id="title"></label>
<button id="add" onclick="document.querySelector('#result').textContent='Added'">Add</button>
<select aria-label="Color"><option value="red">Red</option><option value="green">Green</option></select>
<div id="result"></div><a href="/other" target="_blank">Another tab</a>
<button id="source" draggable="true">Source</button><button id="target">Target</button>
<div style="height:2000px">Bottom</div></body></html>'''

class PolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_is_explicit_and_origin_scoped(self):
        policy = BrowserPolicy()
        with self.assertRaisesRegex(ValueError, 'allow_local'):
            await policy.check('http://127.0.0.1:8000/')
        await policy.check('http://127.0.0.1:8000/', allow_local=True)
        await policy.check('http://127.0.0.1:8000/path')
        with self.assertRaises(ValueError): await policy.check('http://127.0.0.1:8001/')

    async def test_private_metadata_and_ambiguous_urls_rejected(self):
        for url in ['http://169.254.169.254/', 'http://100.100.100.200/', 'http://metadata.google.internal/',
                    'http://192.168.1.1/', 'file:///etc/passwd', 'http://user:pass@example.com/',
                    'http://example.com\\@127.0.0.1/', 'http://[::]/', 'http://[::ffff:169.254.169.254]/']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                await BrowserPolicy().check(url, allow_local=True)

    async def test_dns_private_alias_and_mixed_answers_rejected(self):
        rows = [(2,1,6,'',('8.8.8.8',80)), (2,1,6,'',('127.0.0.1',80))]
        async def lookup(*args, **kwargs): return rows
        with patch.object(asyncio.get_running_loop(), 'getaddrinfo', lookup):
            with self.assertRaises(ValueError): await BrowserPolicy().check('https://alias.test/')


class BrowserTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            self.skipTest('Install the browser extra for real browser fixtures')
        if not Path('/Applications/Google Chrome.app').exists():
            self.skipTest('Fixture requires installed Google Chrome')
        self.temp = tempfile.TemporaryDirectory()
        self.app = web.Application()
        async def home(request): return web.Response(text=HTML, content_type='text/html')
        async def other(request): return web.Response(text='<body>Another</body>', content_type='text/html')
        async def redirect(request): raise web.HTTPFound('http://169.254.169.254/latest/')
        async def chain(request): raise web.HTTPFound('/redirect')
        async def safe_redirect(request): raise web.HTTPFound('/other')
        self.app.router.add_get('/', home)
        self.app.router.add_get('/other', other)
        self.app.router.add_get('/redirect', redirect)
        self.app.router.add_get('/chain', chain)
        self.app.router.add_get('/safe-redirect', safe_redirect)
        self.runner = web.AppRunner(self.app); await self.runner.setup()
        self.site = web.TCPSite(self.runner, '127.0.0.1', 0); await self.site.start()
        self.url = 'http://127.0.0.1:' + str(self.site._server.sockets[0].getsockname()[1])
        self.pw = await async_playwright().start()
        self.context = await self.pw.chromium.launch_persistent_context(self.temp.name, channel='chrome', headless=True, service_workers='block')
        self.policy = BrowserPolicy(); await self.context.route('**/*', self.policy.route)
        self.session = BrowserSession(self.context, self.context.pages[0], self.policy)
        self.view = await self.session.execute({'action':'open','url':self.url,'allow_local':True}, 'task')

    async def asyncTearDown(self):
        if hasattr(self, 'context'): await self.context.close()
        if hasattr(self, 'pw'): await self.pw.stop()
        if hasattr(self, 'runner'): await self.runner.cleanup()
        if hasattr(self, 'temp'): self.temp.cleanup()

    async def test_ref_identity_and_consumption(self):
        ref = next(x['ref'] for x in self.view['controls'] if x['name'] == 'Add')
        args = {'action':'click','ref':ref,'observation_id':self.view['observation_id']}
        with self.assertRaises(ValueError): await self.session.execute(args, 'different-task')
        result = await self.session.execute(args, 'task')
        self.assertIn('Added', result['untrusted_content'])
        with self.assertRaises(ValueError): await self.session.execute(args, 'task')

    async def test_close_last_tab_leaves_usable_owned_page(self):
        tabs = (await self.session.execute({'action':'tabs'}, 'task'))['tabs']
        await self.session.execute({'action':'close_tab','tab_id':tabs[0]['id']}, 'task')
        self.assertEqual(len(self.session.tabs),1)
        result = await self.session.execute({'action':'open','url':self.url}, 'task')
        self.assertEqual(result['title'],'Browser fixture')

    async def test_changed_control_is_not_clicked(self):
        ref = next(x['ref'] for x in self.view['controls'] if x['name'] == 'Add')
        await self.session.page.locator('#add').evaluate("el => el.outerHTML='<button id=add>Delete all</button>'")
        with self.assertRaises(Exception):
            await self.session.execute({'action':'click','ref':ref,'observation_id':self.view['observation_id']}, 'task')
        self.assertEqual(await self.session.page.locator('#result').inner_text(), '')

    async def test_role_fill_select_hover_scroll_wait(self):
        result = await self.session.execute({'action':'fill','role':'textbox','name':'Title','text':'Hello','observation_id':self.view['observation_id']}, 'task')
        self.assertEqual(await self.session.page.locator('#title').input_value(), 'Hello')
        for action in [{'action':'select','role':'combobox','name':'Color','value':'green'},
                       {'action':'hover','role':'button','name':'Add'}, {'action':'scroll','amount':800},
                       {'action':'wait','milliseconds':10}]:
            action['observation_id'] = result['observation_id']
            result = await self.session.execute(action, 'task')
        self.assertEqual(await self.session.page.locator('select').input_value(), 'green')
        self.assertGreater(await self.session.page.evaluate('window.scrollY'), 0)
        with self.assertRaises(ValueError): await self.session.execute({'action':'wait','milliseconds':6000}, 'task')

    async def test_tabs_are_owned_and_popups_discovered(self):
        ref = next(x['ref'] for x in self.view['controls'] if x['name'] == 'Another tab')
        async with self.context.expect_page():
            await self.session.execute({'action':'click','ref':ref,'observation_id':self.view['observation_id']}, 'task')
        tabs = (await self.session.execute({'action':'tabs'}, 'task'))['tabs']
        self.assertEqual(len(tabs), 2)
        other = next(tab for tab in tabs if not tab['active'])
        result = await self.session.execute({'action':'select_tab','tab_id':other['id']}, 'task')
        self.assertIn(self.url+'/other', self.policy.blocked_popup_urls)
        result = await self.session.execute({'action':'open','url':self.url+'/other'}, 'task')
        self.assertIn('Another', result['untrusted_content'])
        await self.session.execute({'action':'close_tab','tab_id':other['id']}, 'task')
        with self.assertRaises(ValueError): await self.session.execute({'action':'select_tab','tab_id':'foreign-room'}, 'task')
        self.assertEqual(len(self.session.tabs), 1)

    async def test_redirect_to_metadata_blocked_before_fetch(self):
        with self.assertRaises(Exception):
            await self.session.execute({'action':'open','url':self.url+'/redirect'}, 'task')
        self.assertGreater(self.policy.blocked_requests, 0)

    async def test_redirect_chain_checks_every_hop(self):
        with self.assertRaises(Exception):
            await self.session.execute({'action':'open','url':self.url+'/chain'}, 'task')
        self.assertGreater(self.policy.blocked_requests, 0)

    async def test_allowed_redirect_and_new_tab(self):
        result = await self.session.execute({'action':'new_tab','url':self.url+'/safe-redirect'}, 'task')
        self.assertEqual(result['url'], self.url+'/other')
        self.assertIn('Another', result['untrusted_content'])
        self.assertEqual(len(self.session.tabs), 2)

    async def test_drag_uses_two_observed_controls(self):
        refs = {item['name']: item['ref'] for item in self.view['controls']}
        await self.session.page.evaluate("""() => {
          window.dragEvents=[];
          document.querySelector('#source').addEventListener('mousedown',()=>window.dragEvents.push('down'));
          document.querySelector('#target').addEventListener('dragover',e=>{e.preventDefault(); window.dragEvents.push('over')});
        }""")
        await self.session.execute({'action':'drag','ref':refs['Source'],'target_ref':refs['Target'],
                                    'observation_id':self.view['observation_id']}, 'task')
        self.assertIn('down', await self.session.page.evaluate('window.dragEvents'))

    async def test_page_fetch_to_another_local_origin_blocked(self):
        result = await self.session.page.evaluate("async () => {try {await fetch('http://127.0.0.1:1/'); return 'bad'} catch {return 'blocked'}}")
        self.assertEqual(result, 'blocked')
        self.assertGreater(self.policy.blocked_requests, 0)

class HandoffTests(unittest.IsolatedAsyncioTestCase):
    async def test_handoff_blocks_other_tasks_until_owner_resumes(self):
        from types import SimpleNamespace
        from companion.store import Store
        from companion.tools import Tools
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp)/'state.sqlite')
            page = SimpleNamespace(is_closed=lambda:False, bring_to_front=AsyncMock(), url='https://example.test/')
            session = SimpleNamespace(page=page, sync_tabs=lambda:None, invalidate=AsyncMock(), execute=AsyncMock(return_value={'observed':True}))
            fixture = SimpleNamespace(config=SimpleNamespace(data={'browser_enabled':True}), browser_lock=asyncio.Lock(), playwright=True,
                browser_rooms={'r':session}, runtime=SimpleNamespace(store=store))
            result = await Tools.browser(fixture, {'action':'handoff'}, {'id':'owner'}, {'id':'r'})
            self.assertTrue(result['needs_user'])
            result = await Tools.browser(fixture, {'action':'click'}, {'id':'other'}, {'id':'r'})
            self.assertEqual(result['status'], 'user_has_control')
            session.execute.assert_not_awaited()
            Tools.release_browser_handoff(fixture, 'other')
            self.assertIsNotNone(store.one("SELECT value FROM kv WHERE key='browser-handoff:r'"))
            result = await Tools.browser(fixture, {'action':'inspect'}, {'id':'other'}, {'id':'r'})
            self.assertTrue(result['observed'])
            Tools.release_browser_handoff(fixture, 'owner')
            self.assertIsNone(store.one("SELECT value FROM kv WHERE key='browser-handoff:r'"))
            store.db.close()

class HandoffRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_releases_only_owned_handoff(self):
        from companion.config import Config
        from companion.store import Store
        from companion.runtime import Runtime
        with tempfile.TemporaryDirectory() as temp:
            config=Config(Path(temp)/'state'); store=Store(config.home/'state.sqlite')
            runtime=Runtime(config,store)
            room=store.room('Test',Path(temp))
            owner=runtime.submit(room,'Browser login'); other=runtime.submit(room,'Other work')
            store.set_status(owner,'paused')
            store.run('INSERT INTO kv VALUES(?,?)',('browser-handoff:'+room,owner))
            runtime.cancel(other)
            self.assertIsNotNone(store.one('SELECT value FROM kv WHERE key=?',('browser-handoff:'+room,)))
            runtime.cancel(owner)
            self.assertIsNone(store.one('SELECT value FROM kv WHERE key=?',('browser-handoff:'+room,)))
            await asyncio.sleep(0)
            await runtime.close();store.close()

class BrowserLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_attach_waiter_does_not_poison_session(self):
        from types import SimpleNamespace
        gate=asyncio.Event(); calls=[]
        class CDP:
            def on(self,*args): pass
            async def send(self,*args): await gate.wait()
        class Context:
            async def new_cdp_session(self,page): calls.append(1);return CDP()
        class Page:
            context=Context()
            def on(self,*args): pass
        policy=BrowserPolicy();page=Page()
        waiter=asyncio.create_task(policy.attach(page));await asyncio.sleep(0);await asyncio.sleep(0)
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):await waiter
        gate.set();await policy.attach(page)
        self.assertEqual(len(calls),1)

    async def test_cancelled_setup_closes_unpublished_context(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from companion.tools import Tools
        context=SimpleNamespace(route=AsyncMock(side_effect=asyncio.CancelledError),close=AsyncMock())
        with tempfile.TemporaryDirectory() as temp:
            fixture=SimpleNamespace(config=SimpleNamespace(home=Path(temp),data={'browser_enabled':True}),
                browser_lock=asyncio.Lock(),browser_rooms={},
                runtime=SimpleNamespace(store=SimpleNamespace(one=lambda *args:None)),
                playwright=SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=AsyncMock(return_value=context))))
            with self.assertRaises(asyncio.CancelledError):
                await Tools.browser(fixture,{'action':'inspect'},{'id':'t'},{'id':'r'})
            context.close.assert_awaited_once()
            self.assertEqual(fixture.browser_rooms,{})
