from .usage import report as report_usage
"""Stateless native inference transports with durable tool and signature history."""
import copy
import json
from urllib.parse import quote
import uuid

import aiohttp
from .reliability import ModelError, model_error

PROTOCOLS = {'anthropic', 'gemini', 'responses'}


def headers(client):
    key = client.config.data.get('api_key', '')
    protocol = client.config.data.get('api_protocol')
    if protocol == 'anthropic':
        return {'anthropic-version': '2023-06-01', **({'x-api-key': key} if key else {})}
    if protocol == 'gemini':
        return {'x-goog-api-key': key} if key else {}
    return {'Authorization': 'Bearer ' + key} if key else {}


def history_content(client, message, model):
    saved = message.get('_provider') or {}
    if all(saved.get(k) == v for k, v in {
            'protocol': client.config.data['api_protocol'], 'endpoint': client.base(), 'model': model}.items()):
        return copy.deepcopy(saved.get('content'))
    return None


def retain(client, result, model, content):
    result['_provider'] = {'protocol': client.config.data['api_protocol'],
                           'endpoint': client.base(), 'model': model, 'content': content}
    return result


def blocks(content):
    if content is None: return []
    if isinstance(content, str): return [{'type': 'text', 'text': content}] if content else []
    if not isinstance(content, list): raise ValueError('Unsupported message content')
    return copy.deepcopy(content)


def image_source(block, remote=True):
    url = block.get('image_url', {}).get('url', '')
    if url.startswith('data:'):
        prefix, sep, data = url.partition(',')
        mime = prefix[5:].removesuffix(';base64')
        if not sep or not prefix.endswith(';base64') or mime not in {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}:
            raise ValueError('Unsupported attached image format')
        return {'type': 'base64', 'media_type': mime, 'data': data}
    if remote and url.startswith('https://'):
        return {'type': 'url', 'url': url}
    raise ValueError('This provider requires an attached image or a supported HTTPS image URL')


def arguments(call):
    value = call['function']['arguments']
    value = json.loads(value) if isinstance(value, str) else value
    if not isinstance(value, dict): raise ValueError('Tool arguments must be an object')
    return value


def tool_call(ident, name, args):
    if not ident or not name: raise ModelError('stream', 'The model returned an incomplete tool call.')
    if isinstance(args, str):
        try: args = json.loads(args)
        except (ValueError, TypeError): raise ModelError('stream', 'The model returned incomplete tool arguments.') from None
    if not isinstance(args, dict): raise ModelError('stream', 'The model returned invalid tool arguments.')
    return {'id': ident, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}


def anthropic_body(client, messages, model, tools):
    converted, system = [], []
    for message in messages:
        role = message['role']
        if role in {'system', 'developer'}:
            system += [b for b in blocks(message.get('content')) if b.get('type') == 'text']
            continue
        content = history_content(client, message, model) if role == 'assistant' else None
        if content is None:
            content = []
            for block in blocks(message.get('content')):
                if block.get('type') == 'text': content.append(block)
                elif block.get('type') == 'image_url': content.append({'type': 'image', 'source': image_source(block)})
                else: raise ValueError('Unsupported message block for Messages API')
            if role == 'tool':
                content = [{'type': 'tool_result', 'tool_use_id': message['tool_call_id'], 'content': content}]
                role = 'user'
            for call in message.get('tool_calls') or []:
                content.append({'type': 'tool_use', 'id': call['id'], 'name': call['function']['name'], 'input': arguments(call)})
        if content:
            if converted and converted[-1]['role'] == role: converted[-1]['content'].extend(content)
            else: converted.append({'role': role, 'content': content})
    body = {'model': model, 'messages': converted, 'stream': True, 'max_tokens': client.config.data['output_tokens']}
    if system: body['system'] = system
    if tools:
        body['tools'] = [{'name': t['function']['name'], 'description': t['function'].get('description', ''),
                          'input_schema': t['function'].get('parameters', {'type': 'object'})} for t in tools]
    return body


def gemini_body(client, messages, model, tools):
    contents, system, names, call_ids = [], [], {}, {}
    for message in messages:
        role = message['role']
        if role in {'system', 'developer'}:
            system += [{'text': b['text']} for b in blocks(message.get('content')) if b.get('type') == 'text']
            continue
        parts = history_content(client, message, model) if role == 'assistant' else None
        for call in message.get('tool_calls') or []:
            names[call['id']] = call['function']['name']
            if parts:
                native_ids = {p['functionCall'].get('id') for p in parts if 'functionCall' in p}
                if call['id'] in native_ids: call_ids[call['id']] = call['id']
        if parts is None:
            parts = []
            if role == 'tool':
                name = names.get(message.get('tool_call_id'))
                if not name: raise ValueError('Tool result is missing its original call')
                value = message.get('content') or ''
                try: value = json.loads(value) if isinstance(value, str) else value
                except ValueError: pass
                result = {'name': name, 'response': value if isinstance(value, dict) else {'output': value}}
                if message['tool_call_id'] in call_ids: result['id'] = call_ids[message['tool_call_id']]
                parts = [{'functionResponse': result}]
            else:
                for block in blocks(message.get('content')):
                    if block.get('type') == 'text': parts.append({'text': block['text']})
                    elif block.get('type') == 'image_url':
                        source = image_source(block, remote=False)
                        parts.append({'inlineData': {'mimeType': source['media_type'], 'data': source['data']}})
                    else: raise ValueError('Unsupported message block for Gemini')
                for call in message.get('tool_calls') or []:
                    parts.append({'functionCall': {'name': call['function']['name'], 'args': arguments(call)}})
        role = 'model' if role == 'assistant' else 'user'
        if parts:
            if contents and contents[-1]['role'] == role: contents[-1]['parts'].extend(parts)
            else: contents.append({'role': role, 'parts': parts})
    body = {'contents': contents, 'generationConfig': {'maxOutputTokens': client.config.data['output_tokens']}}
    if system: body['systemInstruction'] = {'parts': system}
    if tools:
        body['tools'] = [{'functionDeclarations': [{'name': t['function']['name'],
            'description': t['function'].get('description', ''),
            'parametersJsonSchema': t['function'].get('parameters', {'type': 'object'})} for t in tools]}]
    return body


def responses_body(client, messages, model, tools):
    inputs = []
    for message in messages:
        role = message['role']
        native = history_content(client, message, model) if role == 'assistant' else None
        if native is not None:
            inputs.extend(native)
            continue
        if role == 'tool':
            inputs.append({'type': 'function_call_output', 'call_id': message['tool_call_id'], 'output': message.get('content') or ''})
            continue
        content = []
        for block in blocks(message.get('content')):
            if block.get('type') == 'text': content.append({'type': 'output_text' if role == 'assistant' else 'input_text', 'text': block['text']})
            elif block.get('type') == 'image_url':
                image_source(block)
                content.append({'type': 'input_image', 'image_url': block['image_url']['url']})
            else: raise ValueError('Unsupported message block for Responses API')
        if content: inputs.append({'role': role, 'content': content})
        for call in message.get('tool_calls') or []:
            inputs.append({'type': 'function_call', 'call_id': call['id'], 'name': call['function']['name'], 'arguments': json.dumps(arguments(call))})
    body = {'model': model, 'input': inputs, 'stream': True, 'store': False,
            'include': ['reasoning.encrypted_content'], 'max_output_tokens': client.config.data['output_tokens']}
    if tools:
        body['tools'] = [{'type': 'function', **t['function'], 'strict': False} for t in tools]
    return body


async def checked(response):
    if response.status >= 400:
        detail = (await response.content.read(4096)).decode(errors='replace')
        raise model_error(response.status, detail, response.headers.get('Retry-After'))


async def events(response):
    """Decode SSE across arbitrary HTTP chunks, including multi-line data."""
    lines = []
    async for raw in response.content:
        line = raw.decode('utf-8').rstrip('\r\n')
        if not line:
            if lines:
                payload = '\n'.join(lines); lines = []
                if payload == '[DONE]': return
                try: value = json.loads(payload)
                except ValueError: raise ModelError('stream', 'The model stream returned malformed data.') from None
                if not isinstance(value, dict): raise ModelError('stream', 'The model stream returned malformed data.')
                yield value
        elif line.startswith('data:'): lines.append(line[5:].lstrip(' '))
    if lines: raise ModelError('stream', 'The model stream ended before an event completed.')


def emit_text(emit, text, thinking=False):
    if text and emit: emit('assistant.reasoning' if thinking else 'assistant.delta', {'text': text})


async def read_anthropic(response, emit):
    content, partial, stop, done = {}, {}, None, False
    async for event in events(response):
        kind = event.get('type')
        report_usage(emit, event.get('usage') or event.get('message', {}).get('usage'))
        if kind == 'error': raise ModelError('stream', 'The model stream failed. No action was replayed.')
        if kind == 'content_block_start': content[event['index']] = copy.deepcopy(event['content_block'])
        elif kind == 'content_block_delta':
            index, delta = event['index'], event['delta']
            block = content.get(index)
            if block is None: raise ModelError('stream', 'The model stream returned an invalid block sequence.')
            if delta['type'] == 'text_delta':
                block['text'] = block.get('text', '') + delta['text']; emit_text(emit, delta['text'])
            elif delta['type'] == 'thinking_delta':
                block['thinking'] = block.get('thinking', '') + delta['thinking']; emit_text(emit, delta['thinking'], True)
            elif delta['type'] == 'signature_delta': block['signature'] = block.get('signature', '') + delta['signature']
            elif delta['type'] == 'input_json_delta': partial[index] = partial.get(index, '') + delta['partial_json']
        elif kind == 'message_delta': stop = event.get('delta', {}).get('stop_reason') or stop
        elif kind == 'message_stop': done = True; break
    if not done or not stop: raise ModelError('stream', 'The model stream ended before a completion marker; task preserved.')
    if stop == 'max_tokens': raise ModelError('output_limit', 'Model reached its output limit. Raise the output budget or narrow the task.')
    calls = []
    for index, block in content.items():
        if block['type'] not in {'text', 'thinking', 'redacted_thinking', 'tool_use'}:
            raise ModelError('unsupported_tool', 'The provider returned an unsupported server-side tool. Use Companion tools.')
        if block['type'] == 'tool_use':
            call = tool_call(block.get('id'), block.get('name'), partial.get(index, block.get('input')))
            block['input'] = json.loads(call['function']['arguments']); calls.append(call)
    ordered = [content[k] for k in sorted(content)]
    result = {'role': 'assistant', 'content': ''.join(b.get('text', '') for b in ordered if b['type'] == 'text') or None}
    if calls: result['tool_calls'] = calls
    reasoning = ''.join(b.get('thinking', '') for b in ordered if b['type'] == 'thinking')
    if reasoning: result['reasoning_content'] = reasoning
    return result, ordered


async def read_gemini(response, emit):
    parts, finish = [], None
    async for event in events(response):
        report_usage(emit, event.get('usageMetadata'))
        if event.get('error'): raise ModelError('stream', 'The model stream failed. No action was replayed.')
        if event.get('promptFeedback', {}).get('blockReason'): raise ModelError('blocked', 'The model declined this request.')
        for candidate in event.get('candidates', [])[:1]:
            for part in candidate.get('content', {}).get('parts', []):
                parts.append(copy.deepcopy(part)); emit_text(emit, part.get('text', ''), part.get('thought', False))
            finish = candidate.get('finishReason') or finish
    if not finish: raise ModelError('stream', 'The model stream ended before a completion marker; task preserved.')
    if finish == 'MAX_TOKENS': raise ModelError('output_limit', 'Model reached its output limit. Raise the output budget or narrow the task.')
    if finish != 'STOP': raise ModelError('blocked', 'The model could not finish this request (' + str(finish)[:60] + ').')
    calls = [tool_call(p['functionCall'].get('id') or 'gemini_'+uuid.uuid4().hex,
                      p['functionCall'].get('name'), p['functionCall'].get('args', {})) for p in parts if 'functionCall' in p]
    result = {'role': 'assistant', 'content': ''.join(p.get('text', '') for p in parts if not p.get('thought')) or None}
    if calls: result['tool_calls'] = calls
    reasoning = ''.join(p.get('text', '') for p in parts if p.get('thought'))
    if reasoning: result['reasoning_content'] = reasoning
    return result, parts


async def read_responses(response, emit):
    final = None
    async for event in events(response):
        kind = event.get('type')
        if kind in {'error', 'response.failed', 'response.incomplete'}:
            code = 'output_limit' if kind == 'response.incomplete' else 'stream'
            raise ModelError(code, 'The model did not complete its response. Work is saved; no action was replayed.')
        if kind == 'response.output_text.delta': emit_text(emit, event.get('delta', ''))
        elif kind == 'response.reasoning_summary_text.delta': emit_text(emit, event.get('delta', ''), True)
        elif kind == 'response.completed': final = event.get('response'); break
    if not final or final.get('status') != 'completed':
        raise ModelError('stream', 'The model stream ended before a completion marker; task preserved.')
    report_usage(emit, final.get('usage'))
    output = final.get('output', [])
    calls, text, reasoning = [], [], []
    for item in output:
        if item['type'] == 'function_call': calls.append(tool_call(item.get('call_id'), item.get('name'), item.get('arguments')))
        elif item['type'] == 'message':
            text.extend(p.get('text', p.get('refusal', '')) for p in item.get('content', []) if p.get('type') in {'output_text', 'refusal'})
        elif item['type'] == 'reasoning': reasoning.extend(p.get('text', '') for p in item.get('summary', []))
        else: raise ModelError('unsupported_tool', 'The provider returned an unsupported server-side tool. Use Companion tools.')
    result = {'role': 'assistant', 'content': ''.join(text) or None}
    if calls: result['tool_calls'] = calls
    if reasoning: result['reasoning_content'] = ''.join(reasoning)
    return result, output


async def complete(client, messages, model, tools, emit):
    protocol = client.config.data['api_protocol']
    builder, reader, path = {
        'anthropic': (anthropic_body, read_anthropic, '/messages'),
        'gemini': (gemini_body, read_gemini, '/models/'+quote(model.removeprefix('models/'), safe='')+':streamGenerateContent?alt=sse'),
        'responses': (responses_body, read_responses, '/responses'),
    }[protocol]
    body = builder(client, messages, model, tools)
    timeout = aiohttp.ClientTimeout(total=600, sock_read=90)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(client.base()+path, headers=headers(client), json=body, allow_redirects=False) as response:
            await checked(response)
            if 'text/event-stream' not in response.headers.get('Content-Type', ''):
                raise ModelError('protocol', 'The provider did not return the requested streaming format.')
            result, native = await reader(response, emit)
    return retain(client, result, model, native)


async def models(client):
    protocol = client.config.data['api_protocol']
    results, cursor, seen = [], None, set()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        for _ in range(20):
            params = {}
            if protocol == 'gemini':
                params['pageSize'] = '100'
                if cursor: params['pageToken'] = cursor
            elif protocol == 'anthropic':
                params['limit'] = '100'
                if cursor: params['after_id'] = cursor
            async with session.get(client.base()+'/models', headers=headers(client), params=params, allow_redirects=False) as response:
                await checked(response); data = await response.json()
            for item in data.get('models' if protocol == 'gemini' else 'data', []):
                ident = item.get('name', '').removeprefix('models/') if protocol == 'gemini' else item.get('id')
                if not ident or ident in seen: continue
                if protocol == 'gemini' and 'generateContent' not in item.get('supportedGenerationMethods', []): continue
                seen.add(ident); results.append({'id': ident, 'name': item.get('displayName') or item.get('display_name') or ident})
                limit = item.get('inputTokenLimit') or item.get('context_length') or item.get('context_window')
                if isinstance(limit, int) and limit > 0: client.context_limits[ident] = limit
            next_cursor = data.get('nextPageToken') if protocol == 'gemini' else data.get('last_id') if data.get('has_more') else None
            if not next_cursor or next_cursor == cursor: break
            cursor = next_cursor
    return {'data': results}
