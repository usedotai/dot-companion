"""Reserve the loopback port before opening state or a browser window."""
import json
import hashlib
import hmac
import secrets
import socket
import urllib.request


def reserve(config, port, reopen=False):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(('127.0.0.1', port))
        listener.listen(128)
        listener.setblocking(False)
        return listener
    except OSError:
        listener.close()
        if reopen:
            try:
                nonce = secrets.token_hex(32)
                request = urllib.request.Request(f'http://127.0.0.1:{port}/instance?nonce={nonce}')
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=2) as response:
                    state = json.loads(response.read(4096))
                expected = hmac.new(config.data['local_token'].encode(), nonce.encode(), hashlib.sha256).hexdigest()
                if isinstance(state, dict) and secrets.compare_digest(str(state.get('proof', '')), expected):
                    return None
            except Exception:
                pass
        raise ValueError(f'Port {port} is already in use. Close the other Companion instance, or choose another port with --port. No existing process was stopped.') from None
