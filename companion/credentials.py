"""Explicit OS credential storage. Never silently fall back to plaintext."""
import hashlib
import json


def service(home):
    return 'dot-companion.' + hashlib.sha256(str(home).encode()).hexdigest()[:24]


def backend():
    try:
        import keyring
        name = type(keyring.get_keyring()).__module__
        if not name.startswith(('keyring.backends.macOS', 'keyring.backends.Windows', 'keyring.backends.SecretService')):
            raise RuntimeError('No supported OS credential store')
        return keyring
    except Exception:
        raise ValueError('OS credential storage is unavailable. Install the secure extra and unlock your OS credential store.') from None


def read(home, revision):
    try:
        value = backend().get_password(service(home), revision)
        if value is None: raise ValueError('Missing credentials')
        result = json.loads(value)
        if not isinstance(result, dict): raise ValueError('Invalid credentials')
        return result
    except Exception:
        raise ValueError('Could not unlock Companion credentials. Unlock your OS credential store and retry.') from None


def write(home, revision, values):
    try:
        backend().set_password(service(home), revision, json.dumps(values))
        if read(home, revision) != values: raise ValueError('Credential verification failed')
    except Exception:
        raise ValueError('Could not save Companion credentials. Existing configuration was preserved.') from None
