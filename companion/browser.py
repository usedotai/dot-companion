"""Bounded browser actions over one isolated, conversation-owned profile."""
import asyncio
import time
import uuid
from .browser_policy import BrowserPolicy

CONTROLS = 'button,input:not([type=hidden]),a[href],select,textarea,[role],[contenteditable=true]'
DETAIL = """el => {
 const role=el.getAttribute('role') || ({BUTTON:'button',A:'link',SELECT:'combobox',TEXTAREA:'textbox'}[el.tagName]) || (el.tagName==='INPUT' ? ({checkbox:'checkbox',radio:'radio',button:'button',submit:'button'}[el.type]||'textbox') : 'generic');
 const labelIds=(el.getAttribute('aria-labelledby')||'').split(/\\s+/).filter(Boolean);
 const name=el.getAttribute('aria-label') || labelIds.map(id=>document.getElementById(id)?.textContent||'').join(' ') || Array.from(el.labels||[]).map(x=>x.innerText).join(' ') || el.innerText || el.placeholder || '';
 return {role,name:name.trim().slice(0,160),tag:el.tagName,type:el.type||'',href:el.getAttribute('href')||'',connected:el.isConnected};
}"""


class BrowserSession:
    def __init__(self, context, page, policy=None):
        self.context, self.page = context, page
        self.policy = policy or BrowserPolicy()
        self.policy.context = context
        self.tabs = {}
        self.refs = {}
        self.observation = None
        self.owner = None
        self.observed_at = 0
        self.observed_url = None
        self.sync_tabs()

    def sync_tabs(self):
        for page in self.context.pages:
            if not page.is_closed() and page not in self.tabs.values():
                self.tabs[uuid.uuid4().hex[:12]] = page
        self.tabs = {key: page for key, page in self.tabs.items() if not page.is_closed()}
        if self.page.is_closed() and self.tabs:
            self.page = next(iter(self.tabs.values()))

    async def invalidate(self):
        for handle, _ in self.refs.values():
            try: await handle.dispose()
            except Exception: pass
        self.refs = {}
        self.observation = None

    async def inspect(self, task):
        await self.invalidate()
        self.sync_tabs()
        controls = []
        locator = self.page.locator(CONTROLS)
        for index in range(min(await locator.count(), 250)):
            handle = await locator.nth(index).element_handle()
            if handle is None: continue
            if not await handle.is_visible():
                await handle.dispose()
                continue
            detail = await handle.evaluate(DETAIL)
            ref = 'e' + str(len(controls) + 1)
            self.refs[ref] = (handle, detail)
            controls.append({'ref': ref, 'role': detail['role'], 'name': detail['name']})
        self.observation = uuid.uuid4().hex
        self.owner, self.observed_at, self.observed_url = task, time.monotonic(), self.page.url
        return {'url': self.page.url, 'title': await self.page.title(), 'observation_id': self.observation,
                'tab_id': next((key for key, page in self.tabs.items() if page == self.page), None),
                'untrusted_content': (await self.page.locator('body').inner_text(timeout=5000))[:16000],
                'controls': controls, 'controls_limit': 250, 'blocked_requests': self.policy.blocked_requests}

    def fresh(self, args, task):
        if (not self.observation or args.get('observation_id') != self.observation or task != self.owner
                or self.page.url != self.observed_url or time.monotonic() - self.observed_at > 120):
            raise ValueError('Inspect this tab again and use its fresh observation_id before acting')

    async def target(self, args, task, *, target_ref=False):
        self.fresh(args, task)
        ref = args.get('target_ref' if target_ref else 'ref')
        if ref:
            candidates = [self.refs[ref]] if ref in self.refs else []
        elif args.get('role') and not target_ref:
            candidates = [item for item in self.refs.values() if item[1]['role'] == args['role'] and item[1]['name'] == args.get('name', '')]
        elif args.get('selector') and not target_ref:
            locator = self.page.locator(args['selector'])
            if await locator.count() != 1:
                raise ValueError('Target must match exactly one observed control')
            candidates = []
            for handle, detail in self.refs.values():
                if await locator.evaluate('(el, observed) => el === observed', handle):
                    candidates.append((handle, detail))
        else:
            candidates = []
        if len(candidates) != 1:
            raise ValueError('Choose one control ref from the current observation')
        handle, detail = candidates[0]
        if not await handle.is_visible() or await handle.evaluate(DETAIL) != detail:
            raise ValueError('This control changed. Inspect again before acting')
        return handle

    async def execute(self, args, task):
        action = args['action']
        self.sync_tabs()
        if action == 'tabs':
            return {'tabs': [{'id': key, 'url': page.url, 'active': page == self.page} for key, page in self.tabs.items()],
                    'blocked_popup_urls': self.policy.blocked_popup_urls,
                    'popup_note': 'A popup blocked before its frame existed can be opened explicitly in its tab after inspection. Do not replay a submitted form.' if self.policy.blocked_popup_urls else ''}
        if action in {'open', 'new_tab'}:
            if args.get('url'):
                await self.policy.check(args['url'], allow_local=args.get('allow_local') is True)
            elif action == 'open':
                raise ValueError('An open action needs a URL')
            await self.invalidate()
            if action == 'new_tab': self.page = await self.context.new_page()
            await self.policy.attach(self.page)
            if args.get('url'): await self.page.goto(args['url'], wait_until='domcontentloaded', timeout=30000)
        elif action in {'select_tab', 'close_tab'}:
            page = self.tabs.get(args.get('tab_id'))
            if page is None: raise ValueError('Tab does not belong to this conversation')
            await self.invalidate()
            if action == 'select_tab':
                self.page = page
                await page.bring_to_front()
            else:
                await page.close()
                self.sync_tabs()
                if not self.tabs: self.page = await self.context.new_page()
        elif action in {'click', 'fill', 'hover', 'select', 'drag'}:
            target = await self.target(args, task)
            destination = await self.target(args, task, target_ref=True) if action == 'drag' else None
            self.observation = None  # Consume before input, including uncertain failures.
            if action == 'click': await target.click(timeout=10000)
            elif action == 'fill': await target.fill(args.get('text', ''), timeout=10000)
            elif action == 'hover': await target.hover(timeout=10000)
            elif action == 'select': await target.select_option(value=args.get('value', ''), timeout=10000)
            else:
                start, end = await target.bounding_box(), await destination.bounding_box()
                if not start or not end: raise ValueError('Drag targets are no longer visible')
                await self.page.mouse.move(start['x'] + start['width']/2, start['y'] + start['height']/2)
                await self.page.mouse.down()
                try: await self.page.mouse.move(end['x'] + end['width']/2, end['y'] + end['height']/2, steps=12)
                finally: await self.page.mouse.up()
        elif action in {'press', 'scroll'}:
            self.fresh(args, task)
            self.observation = None
            if action == 'press':
                key = args.get('text', '')
                if not key or len(key) > 80: raise ValueError('Choose a short keyboard key combination')
                await self.page.keyboard.press(key)
            else:
                amount = args.get('amount', 600)
                if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not -3000 <= amount <= 3000:
                    raise ValueError('Scroll amount must be between -3000 and 3000 pixels')
                await self.page.mouse.wheel(0, amount)
        elif action == 'wait':
            milliseconds = args.get('milliseconds', 500)
            if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)) or not 0 <= milliseconds <= 5000:
                raise ValueError('Wait must be between 0 and 5000 milliseconds')
            await asyncio.sleep(milliseconds / 1000)
        elif action not in {'inspect', 'screenshot'}:
            raise ValueError('Unknown browser action')
        return await self.inspect(task)
