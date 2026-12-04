"""Inference configuration shared by setup, diagnostics and transports."""
from urllib.parse import urlparse


def endpoint(value):
    value = value.strip().rstrip('/')
    url = urlparse(value)
    local = url.hostname in {'localhost', '127.0.0.1', '::1'}
    if not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError('Enter an API URL without credentials, query or fragment')
    if url.scheme != 'https' and not (url.scheme == 'http' and local):
        raise ValueError('Use HTTPS for remote inference')
    return value


def model_configured(data):
    try:
        host = urlparse(endpoint(data.get('base_url', ''))).hostname
    except ValueError:
        return False
    return bool(data.get('model', '').strip()) and bool(data.get('api_key') or host in {'localhost', '127.0.0.1', '::1'})
