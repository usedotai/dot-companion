"""Record provider-reported counters without estimating money or account balance."""
import json
import time


def report(emit, data, protocol='chat_completions'):
    if not emit or not isinstance(data, dict): return
    names = {
        'input_tokens': ('input_tokens', 'prompt_tokens', 'promptTokenCount', 'prompt_eval_count'),
        'output_tokens': ('output_tokens', 'completion_tokens', 'candidatesTokenCount', 'eval_count'),
        'total_tokens': ('total_tokens', 'totalTokenCount'),
        'cache_read_tokens': ('cache_read_input_tokens',),
        'cache_write_tokens': ('cache_creation_input_tokens',),
    }
    result = {}
    for key, candidates in names.items():
        for name in candidates:
            value = data.get(name)
            if type(value) is int and 0 <= value <= 10**12:
                result[key] = value; break
    if result: emit('model.usage', result)


def save(store, ident, task, model, protocol, started, values, status):
    record = {'task': task, 'model': model, 'protocol': protocol, 'created': time.time(),
              'seconds': round(time.monotonic()-started, 3), 'status': status,
              'reported': bool(values), **values}
    store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', ('usage:'+ident, json.dumps(record)))


def recent(store, limit=100):
    rows = store.rows("SELECT value FROM kv WHERE key LIKE 'usage:%' ORDER BY rowid DESC LIMIT ?", (min(100,max(1,limit)),))
    return [json.loads(row['value']) for row in rows]
