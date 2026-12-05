"""Read long replies in one message, with persistent owner-scoped pagination."""
import hashlib


def pages(text, limit=3400):
    from .telegram import utf16_length
    result = []
    while text:
        if utf16_length(text) <= limit:
            result.append(text); break
        raw = text.encode('utf-16-le')[:limit * 2].decode('utf-16-le', errors='ignore')
        boundary = max(raw.rfind('\n\n'), raw.rfind('\n'), raw.rfind(' '))
        cut = boundary if boundary > len(raw) // 2 else len(raw)
        result.append(text[:cut].rstrip()); text = text[cut:].lstrip()
    return result or ['No text returned.']


def controls(tg, token, index, count):
    nav = []
    if index: nav.append({'text':'Previous', 'callback_data':f'page:{token}:{index-1}'})
    nav.append({'text':f'{index+1} / {count}', 'callback_data':f'page:{token}:{index}'})
    if index + 1 < count: nav.append({'text':'Next', 'callback_data':f'page:{token}:{index+1}'})
    return [nav] + tg.footer()


async def deliver_pages(tg, chat, event, text):
    token = hashlib.sha256((tg.intake.route_identity() + ':' + str(chat) + ':' + str(event['seq'])).encode()).hexdigest()[:24]
    content = pages(text)
    tg.put('pages:' + token, {'chat':str(chat), 'room':event['room'], 'route':tg.intake.route_identity(), 'pages':content})
    buttons = controls(tg, token, 0, len(content))
    finalized = await tg.replies.finish(chat, event.get('task'), content[0], buttons)
    return finalized if finalized is not None else await tg.send(chat, content[0], buttons)


async def turn_page(tg, chat, command):
    try:
        _, token, raw = command.split(':'); index = int(raw)
    except (ValueError, TypeError): raise ValueError('This page is unavailable.') from None
    saved = tg.kv('pages:' + token)
    if not saved or saved.get('chat') != chat or saved.get('route') != tg.intake.route_identity() or not tg.owns_room(chat, saved['room']):
        raise ValueError('This reply is unavailable in this chat.')
    if not 0 <= index < len(saved['pages']): raise ValueError('This page is unavailable.')
    return await tg.send(chat, saved['pages'][index], controls(tg, token, index, len(saved['pages'])))
