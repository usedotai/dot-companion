"""Request policy for Companion-owned browser profiles, not an OS sandbox."""
import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit


class BrowserPolicy:
    def __init__(self):
        self.local_origins = set()
        self.blocked_requests = 0
        self.blocked_popup_urls = []

    @staticmethod
    def parse(url):
        if not isinstance(url, str) or any(ord(c) < 33 for c in url) or '\\' in url:
            raise ValueError('Expected an unambiguous HTTP URL')
        parsed = urlsplit(url)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Expected an HTTP URL without embedded credentials')
        host = parsed.hostname.lower().rstrip('.')
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        return parsed, host, (parsed.scheme, host, port)

    async def check(self, url, *, allow_local=False):
        parsed, host, origin = self.parse(url)
        if host in {'metadata.google.internal', 'metadata.goog', 'instance-data.ec2.internal'}:
            raise ValueError('Cloud metadata endpoints are blocked')
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                rows = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, origin[2], type=socket.SOCK_STREAM), 5)
            except (OSError, asyncio.TimeoutError) as error:
                raise ValueError('Browser destination could not be resolved') from error
            addresses = [ipaddress.ip_address(row[4][0].split('%')[0]) for row in rows]
        if not addresses:
            raise ValueError('Browser destination could not be resolved')
        if any(ip.is_link_local or ip.is_unspecified or ip.is_multicast or str(ip) == '100.100.100.200' for ip in addresses):
            raise ValueError('Metadata and special network addresses are blocked')
        if all(ip.is_loopback for ip in addresses):
            # Local development is an explicit approved navigation, scoped to one origin.
            if allow_local:
                self.local_origins.add(origin)
            if origin not in self.local_origins:
                raise ValueError('Local sites require an approved open action with allow_local=true')
        elif any(not ip.is_global for ip in addresses):
            raise ValueError('Private network destinations are blocked')
        return url

    async def attach(self, page):
        if not hasattr(self, '_sessions'): self._sessions = {}
        if page in self._sessions:
            return await asyncio.shield(self._sessions[page])
        async def create():
            cdp = await page.context.new_cdp_session(page)
            async def paused(event):
                try:
                    await self.check(event['request']['url'])
                except ValueError:
                    self.blocked_requests += 1
                    command, extra = 'Fetch.failRequest', {'errorReason':'BlockedByClient'}
                else:
                    command, extra = 'Fetch.continueRequest', {}
                try:
                    await cdp.send(command, {'requestId':event['requestId'], **extra})
                except Exception:
                    pass  # The tab may have closed while its request was being checked.
            cdp.on('Fetch.requestPaused', paused)
            page.on('close', lambda: self._sessions.pop(page, None))
            await cdp.send('Fetch.enable', {'patterns':[{'urlPattern':'*','requestStage':'Request'}]})
            return cdp
        task = asyncio.create_task(create())
        self._sessions[page] = task
        def finished(done):
            if done.cancelled() or done.exception() is not None:
                if self._sessions.get(page) is done: self._sessions.pop(page, None)
        task.add_done_callback(finished)
        return await asyncio.shield(task)

    async def route(self, route):
        try:
            await self.check(route.request.url)
            # CDP sees each redirect, including hops Playwright's route does not revisit.
            try:
                page = route.request.frame.page
            except Exception:
                # A popup's first request may precede its frame. Do not release it unguarded.
                self.blocked_requests += 1
                self.blocked_popup_urls = (self.blocked_popup_urls + [route.request.url])[-5:]
                await route.abort('blockedbyclient')
                return
            await self.attach(page)
        except Exception:
            self.blocked_requests += 1
            await route.abort('blockedbyclient')
        else:
            await route.continue_()

    async def websocket(self, route):
        # WebSocket APIs need their own hook; HTTP routing does not cover them.
        try:
            url = route.url.replace('wss://', 'https://', 1).replace('ws://', 'http://', 1)
            await self.check(url)
        except ValueError:
            self.blocked_requests += 1
            await route.close()
        else:
            route.connect_to_server()
