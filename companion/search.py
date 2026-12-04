"""Normalized, bounded retrieval with configuration-isolated caching."""
import asyncio
import copy
import hashlib
import json
import time
from urllib.parse import urlparse
import aiohttp


def public_url(value):
    if not isinstance(value, str): return None
    try: parsed = urlparse(value)
    except ValueError: return None
    return value if parsed.scheme in {'http', 'https'} and parsed.hostname and not parsed.username and not parsed.password else None


class Search:
    def __init__(self, runtime):
        self.runtime = runtime
        self.cache = {}

    async def query(self, query, model):
        try:
            async with asyncio.timeout(20):
                return await self._query(query, model)
        except asyncio.TimeoutError:
            raise ValueError("Search took too long. Try again.") from None

    async def _query(self, query, model):
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise ValueError('Enter a search query up to 2,000 characters')
        c = self.runtime.config.data
        identity = [c.get(k) for k in ('search_url', 'search_key', 'base_url', 'api_key')]
        key = hashlib.sha256(json.dumps([identity, model, query.strip()]).encode()).hexdigest()
        saved = self.cache.get(key)
        if saved and saved[0] > time.monotonic():
            return {**copy.deepcopy(saved[1]), 'cached': True}
        if not c['search_key'] and not c['search_url']:
            result = await self.runtime.model.search(query, model)
        else:
            url = c['search_url'].rstrip('/')
            if not c['search_key']:
                parsed = urlparse(url)
                if parsed.username or parsed.password or not parsed.hostname or (parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in {'localhost', '127.0.0.1', '::1'})):
                    raise ValueError('Use HTTPS for SearXNG, or HTTP on localhost')
            headers = {'X-Subscription-Token': c['search_key']} if c['search_key'] else {}
            endpoint = 'https://api.search.brave.com/res/v1/web/search' if c['search_key'] else url + '/search'
            params = {'q': query, 'count': 6} if c['search_key'] else {'q': query, 'format': 'json'}
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
                async with session.get(endpoint, params=params, headers=headers, allow_redirects=False) as response:
                    if response.status != 200: raise ValueError('Search provider is unavailable. Test it in Connections.')
                    raw = bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        raw.extend(chunk)
                        if len(raw) > 1000000: raise ValueError('Search response exceeded its size limit')
                    try: data = json.loads(raw)
                    except (ValueError, TypeError): raise ValueError('Search provider must return JSON') from None
            if not isinstance(data, dict): raise ValueError('Search provider returned an invalid response')
            container = data.get('web', {}) if c['search_key'] else data
            if not isinstance(container, dict): raise ValueError('Search provider returned invalid results')
            rows = container.get('results', [])
            if not isinstance(rows, list): raise ValueError('Search provider returned invalid results')
            result = {'untrusted_results': rows}
        if not isinstance(result, dict) or not isinstance(result.get('untrusted_results', []), list): raise ValueError('Search returned invalid results')
        normalized = []
        for row in result.get('untrusted_results', [])[:20]:
            if not isinstance(row, dict) or not public_url(row.get('url')): continue
            normalized.append({'title': str(row.get('title') or urlparse(row['url']).hostname)[:300],
                               'url': row['url'], 'snippet': str(row.get('snippet') or row.get('description') or row.get('content') or '')[:1500]})
            if len(normalized) == 6: break
        result = {**result, 'untrusted_results': normalized, 'cached': False}
        if len(self.cache) >= 64: self.cache.pop(next(iter(self.cache)))
        self.cache[key] = (time.monotonic() + 300, copy.deepcopy(result))
        return result
