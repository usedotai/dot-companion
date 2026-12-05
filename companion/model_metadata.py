"""Short-lived metadata only. Never caches prompts, generated text or credentials."""
import asyncio
import copy
import hashlib
import time
import weakref
from collections import OrderedDict


class MetadataCache:
    def __init__(self, *, ttl=60, capacity=32, clock=time.monotonic):
        self.ttl, self.capacity, self.clock = ttl, capacity, clock
        self.entries = OrderedDict()
        self.pending = {}
        self.generation = 0

    @staticmethod
    def key(base, protocol, credential, model):
        route = hashlib.sha256((base.rstrip('/') + '\0' + protocol + '\0' + credential).encode()).hexdigest()
        return route, model

    def invalidate(self, route):
        self.generation += 1
        for key in list(self.entries):
            if key[0] == route: self.entries.pop(key, None)

    async def get(self, key, loader):
        now = self.clock()
        for old_key, (expires, _) in list(self.entries.items()):
            if expires <= now: self.entries.pop(old_key, None)
        if key in self.entries:
            self.entries.move_to_end(key)
            return copy.deepcopy(self.entries[key][1])
        token = key, self.generation
        if token not in self.pending:
            if len(self.pending) >= self.capacity:
                raise ValueError('Model metadata checks are busy. Try again shortly.')
            generation = self.generation
            async def fetch():
                try:
                    value = await loader()
                    if generation == self.generation:
                        self.entries[key] = (self.clock() + self.ttl, copy.deepcopy(value))
                        while len(self.entries) > self.capacity: self.entries.popitem(last=False)
                    return value
                finally:
                    self.pending.pop(token, None)
            self.pending[token] = asyncio.create_task(fetch())
            # A canceled waiter does not cancel a shared read. Consume unobserved errors.
            self.pending[token].add_done_callback(lambda task: None if task.cancelled() else task.exception())
        return copy.deepcopy(await asyncio.shield(self.pending[token]))


_CACHES = weakref.WeakKeyDictionary()


def current_cache():
    loop = asyncio.get_running_loop()
    if loop not in _CACHES: _CACHES[loop] = MetadataCache()
    return _CACHES[loop]
