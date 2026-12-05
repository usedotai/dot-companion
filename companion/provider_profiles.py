"""Explicit, local model connections. Never select a fallback automatically."""
import secrets

FIELDS = ('base_url', 'api_protocol', 'api_key', 'model', 'reasoning_effort')
MAX_PROFILES = 12


def summaries(config):
    profiles = config.data.get('provider_profiles', {})
    return [{'id': ident, 'name': profile['name'], 'base_url': profile['base_url'],
             'api_protocol': profile['api_protocol'], 'model': profile['model'],
             'api_key_saved': bool(profile.get('api_key')),
             'active': all(profile.get(key, 'default' if key == 'reasoning_effort' else '') == config.data.get(key, '') for key in FIELDS)}
            for ident, profile in profiles.items()]


def commit(config, data):
    old = config.data
    config.data = data
    try: config.save()
    except Exception:
        config.data = old
        raise


def save_current(config, name):
    if not isinstance(name, str): raise ValueError('Enter a connection name.')
    name = name.strip()
    if not name or len(name) > 40 or any(ord(c) < 32 for c in name):
        raise ValueError('Choose a name between 1 and 40 characters.')
    # Validate the saved route again before retaining its credentials.
    checked = config.proposed({key: config.data[key] for key in FIELDS})
    profiles = dict(config.data.get('provider_profiles', {}))
    ident = next((key for key, value in profiles.items() if value['name'].casefold() == name.casefold()), None)
    if ident is None:
        if len(profiles) >= MAX_PROFILES: raise ValueError('Save up to 12 model connections. Remove one before adding another.')
        ident = secrets.token_hex(8)
    profiles[ident] = {'name': name, **{key: checked[key] for key in FIELDS}}
    commit(config, {**config.data, 'provider_profiles': profiles})
    return ident


def activate(config, ident):
    profile = config.data.get('provider_profiles', {}).get(ident)
    if profile is None: raise ValueError('Saved connection not found.')
    values = {key: profile.get(key, 'default' if key == 'reasoning_effort' else '') for key in FIELDS}
    proposed = config.proposed(values)
    # An empty local-server key must clear the active key even on an identical endpoint.
    proposed['api_key'] = values['api_key']
    commit(config, proposed)


def delete(config, ident):
    profiles = dict(config.data.get('provider_profiles', {}))
    if ident not in profiles: raise ValueError('Saved connection not found.')
    del profiles[ident]
    commit(config, {**config.data, 'provider_profiles': profiles})
