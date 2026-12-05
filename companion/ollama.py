"""Native Ollama transport. No dependency on a hosted inference account."""
import json
import uuid
import aiohttp
from .reliability import ModelError, model_error


def messages_for_ollama(messages):
    result, names = [], {}
    for source in messages:
        message = {'role': source['role'], 'content': source.get('content') or ''}
        if message['role'] == 'developer': message['role'] = 'system'
        if isinstance(message['content'], list):
            text, images = [], []
            for block in message['content']:
                if block.get('type') == 'text': text.append(block['text'])
                elif block.get('type') == 'image_url':
                    url = block.get('image_url', {}).get('url', '')
                    if not url.startswith(('data:image/png;base64,', 'data:image/jpeg;base64,', 'data:image/webp;base64,')):
                        raise ValueError('Ollama requires an attached image, not a remote image URL')
                    images.append(url.split(',', 1)[1])
                else: raise ValueError('This message format is not supported by Ollama')
            message['content'] = '\n'.join(text)
            if images: message['images'] = images
        if source.get('reasoning_content'): message['thinking'] = source['reasoning_content']
        if source.get('tool_calls'):
            message['tool_calls'] = []
            for call in source['tool_calls']:
                fn = call['function']
                args = fn['arguments']
                if isinstance(args, str): args = json.loads(args)
                if not isinstance(args, dict): raise ValueError('Invalid tool arguments')
                names[call['id']] = fn['name']
                message['tool_calls'].append({'type': 'function', 'function': {'name': fn['name'], 'arguments': args}})
        if message['role'] == 'tool':
            name = names.get(source.get('tool_call_id'))
            if not name: raise ValueError('Tool result is missing its original call')
            message['tool_name'] = name
        result.append(message)
    return result


async def checked_json(response):
    if response.status >= 400:
        detail = (await response.content.read(4096)).decode(errors='replace')
        raise model_error(response.status, detail, response.headers.get('Retry-After'))
    return await response.json()


async def metadata(client, model):
    from .model_metadata import current_cache
    cache = current_cache()
    base, headers = client.base(), dict(client.headers())
    key = cache.key(base, 'ollama', headers.get('Authorization', ''), model)
    async def load():
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
            async with session.post(base+'/api/show', headers=headers, json={'model':model}, allow_redirects=False) as response:
                if response.status >= 400: await checked_json(response)
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw) > 1000000: raise ValueError('Ollama model metadata exceeds the read limit')
                source = json.loads(raw)
        if not isinstance(source, dict): raise ValueError('Ollama returned invalid model metadata')
        result = {'model_info': {}}
        capabilities = source.get('capabilities')
        if isinstance(capabilities, list):
            result['capabilities'] = [item for item in capabilities[:64] if isinstance(item, str) and len(item) < 80]
        info = source.get('model_info')
        if isinstance(info, dict):
            result['model_info'] = {key:value for key,value in info.items() if key.endswith('.context_length') and type(value) is int and 0 < value <= 10000000}
        return result
    return await cache.get(key, load)


async def models(client):
    from .model_metadata import current_cache
    cache = current_cache()
    cache.invalidate(cache.key(client.base(), 'ollama', client.headers().get('Authorization', ''), '')[0])
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        async with session.get(client.base()+'/api/tags', headers=client.headers(), allow_redirects=False) as response:
            data = await checked_json(response)
    return {'data': [{'id': m['name'], 'name': m['name']} for m in data.get('models', []) if isinstance(m.get('name'), str)]}


async def complete(client, messages, model, tools, emit):
    converted = messages_for_ollama(messages)
    body = {'model': model, 'messages': converted, 'stream': True,
            'options': {'num_predict': client.config.data['output_tokens']}}
    if tools: body['tools'] = tools
    timeout = aiohttp.ClientTimeout(total=600, sock_read=180)
    content, thinking, calls, done = '', '', {}, False
    async with aiohttp.ClientSession(timeout=timeout) as session:
        # Inspect the selected installed model, without pulling or changing it.
        model_metadata = await metadata(client, model)
        capabilities = model_metadata.get('capabilities')
        if isinstance(capabilities, list):
            if tools and 'tools' not in capabilities: raise ValueError('This Ollama model cannot use tools. Choose a tool-capable model.')
            if any(m.get('images') for m in converted) and 'vision' not in capabilities:
                raise ValueError('This Ollama model cannot see images. Choose a vision-capable model for computer use.')
        limits = [v for k, v in model_metadata.get('model_info', {}).items() if k.endswith('.context_length') and isinstance(v, int) and v > 0]
        if limits:
            # Request the context budget explicitly instead of assuming the server default.
            budget = min(min(limits), max(2048, client.config.data['context_chars']//4 + client.config.data['output_tokens']))
            client.context_limits[model] = budget
            body['options']['num_ctx'] = budget
        async with session.post(client.base()+'/api/chat', headers=client.headers(), json=body, allow_redirects=False) as response:
            if response.status >= 400:
                await checked_json(response)
            async for raw in response.content:
                if not raw.strip(): continue
                data = json.loads(raw)
                if 'error' in data: raise ModelError('stream', 'Ollama returned a stream error. No action was replayed.')
                message = data.get('message') or {}
                for key, event in [('content', 'assistant.delta'), ('thinking', 'assistant.reasoning')]:
                    value = message.get(key) or ''
                    if value:
                        if key == 'content': content += value
                        else: thinking += value
                        if emit: emit(event, {'text': value})
                for item in message.get('tool_calls') or []:
                    fn = item.get('function') or {}
                    name, arguments = fn.get('name'), fn.get('arguments')
                    if not isinstance(name, str) or not name or not isinstance(arguments, dict):
                        raise ValueError('Ollama returned an incomplete tool call')
                    index = fn.get('index', len(calls))
                    if index in calls:
                        old = calls[index]['function']
                        if old != {'name': name, 'arguments': json.dumps(arguments)}:
                            raise ValueError('Ollama returned conflicting tool calls')
                        continue
                    calls[index] = {'id': 'local_'+uuid.uuid4().hex, 'type': 'function',
                                    'function': {'name': name, 'arguments': json.dumps(arguments)}}
                if data.get('done'):
                    from .usage import report
                    report(emit, data)
                    if data.get('done_reason') == 'length': raise ValueError('Model reached its output limit')
                    done = True
                    break
    if not done: raise ValueError('Ollama stream ended before a completion marker; task preserved')
    result = {'role': 'assistant', 'content': content or None}
    if calls: result['tool_calls'] = list(calls.values())
    if thinking: result['reasoning_content'] = thinking
    return result
