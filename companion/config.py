import json
import os
import secrets
from pathlib import Path
from .providers import endpoint, model_configured

DEFAULTS = {
    "avatar": "ember", "name": "Dot", "appearance": "coral", "onboarding_complete": False, "base_url": "https://api.usedot.xyz/agent/v1",
    "model": "dot-kimi-k2-6", "api_key": "", "api_protocol": "chat_completions", "max_steps": 32,
    "context_chars": 60000, "output_tokens": 4096, "reasoning_effort": "default",
    "instructions": "", "search_url": "", "search_key": "",
    "telegram_token": "", "google_client_id": "", "google_client_secret": "",
    "gmail_tokens": {}, "browser_enabled": False, "computer_enabled": False,
    "computer_command": [], "harness_command": [], "voice_url": "",
    "voice_model": "", "transcription_model": "",
    "voice_enabled": False, "voice_api_key": "", "voice_name": "alloy",
    "skills_dirs": [], "harness_kind": "custom",
    "provider_profiles": {}, "command_sandbox": "host", "sandbox_image": "alpine:3.21", "sandbox_network": False,
}
SECRETS = {"api_key", "search_key", "telegram_token", "google_client_secret", "gmail_tokens", "local_token", "voice_api_key", "provider_profiles"}


class Config:
    def __init__(self, home):
        self.home = Path(home).expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.home, 0o700)
        self.path = self.home / "config.json"
        self.data = {**DEFAULTS, **(json.loads(self.path.read_text()) if self.path.exists() else {})}
        self._secret_snapshot = None
        if self.data.get('_credential_revision'):
            from .credentials import read
            loaded = read(self.home, self.data['_credential_revision'])
            loaded.setdefault('provider_profiles', {})
            if not SECRETS.issubset(loaded) or not isinstance(loaded.get('local_token'), str) or not loaded['local_token']:
                raise ValueError('Stored credentials are incomplete. Restore the credential snapshot before continuing.')
            self.data.update({k:v for k,v in loaded.items() if k in SECRETS})
            self._secret_snapshot = {k:self.data.get(k) for k in SECRETS}
        self.data.setdefault("local_token", secrets.token_urlsafe(32))
        self.save()

    def save(self):
        saved = self.data.copy()
        if saved.get('_credential_revision'):
            from .credentials import write
            values = {k:self.data.get(k) for k in SECRETS}
            if values != self._secret_snapshot:
                revision = secrets.token_hex(16)
                write(self.home, revision, values)
                saved['_credential_revision'] = revision
            saved = {k:v for k,v in saved.items() if k not in SECRETS}
        path = self.path.with_suffix(".tmp")
        fd = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(saved, f, indent=2)
        os.replace(path, self.path)
        if saved.get('_credential_revision'):
            self.data['_credential_revision'] = saved['_credential_revision']
            self._secret_snapshot = {k:self.data.get(k) for k in SECRETS}

    def public(self):
        from .provider_profiles import summaries
        from .model import Model
        subscription_connected = bool(Model(self).subscription())
        return {**{k: v for k, v in self.data.items() if k not in SECRETS and not k.startswith('_')},
                "model_profiles": summaries(self),
                "credential_store": "os" if self.data.get('_credential_revision') else "file",
                "voice_api_key_saved": bool(self.data.get('voice_api_key')),
                "connected": model_configured(self.data) or subscription_connected, "api_configured": model_configured(self.data) or subscription_connected,
                "api_key_saved": bool(self.data['api_key']),
                "search_key_saved": bool(self.data['search_key']),
                "telegram_configured": bool(self.data["telegram_token"]),
                "google_oauth_configured": bool(self.data["google_client_id"] and self.data["google_client_secret"]),
                "gmail_connected_at": self.data.get("_gmail_connected_at", 0),
                "gmail_connected": bool(self.data["gmail_tokens"])}

    def proposed(self, values):
        proposed = self.data.copy()
        clear_search_key = values.get('clear_search_key', False)
        if type(clear_search_key) is not bool:
            raise ValueError('Invalid clear search key operation')
        if clear_search_key and values.get('search_key'):
            raise ValueError('Remove the saved search key or replace it, not both')
        for k, v in values.items():
            if k == 'clear_search_key':
                continue
            if k not in DEFAULTS or k in {"gmail_tokens", "provider_profiles"}:
                raise ValueError("Unknown setting")
            if k in SECRETS and v == "":
                continue
            if not isinstance(v, type(DEFAULTS[k])):
                raise ValueError("Invalid setting type: " + k)
            if k in {"max_steps", "output_tokens", "context_chars"} and not 1 <= v <= 200000:
                raise ValueError("Setting outside supported range")
            if k == "name":
                v = v.strip()
                if not v or len(v) > 40 or any(ord(c) < 32 for c in v):
                    raise ValueError("Choose a name between 1 and 40 characters")
            if k == "appearance" and v not in {"coral", "amber", "sage", "slate", "lilac"}:
                raise ValueError("Choose an available appearance")
            if k == "avatar" and v not in {x["id"] for x in json.loads((Path(__file__).parent / "static/avatars/catalog.json").read_text())}:
                raise ValueError("Choose an available character")
            proposed[k] = v
        if clear_search_key:
            proposed['search_key'] = ''
        if 'base_url' in values:
            proposed['base_url'] = endpoint(proposed['base_url'])
        if proposed['api_protocol'] not in {'chat_completions', 'ollama', 'anthropic', 'gemini', 'responses'}:
            raise ValueError('Choose a supported API protocol')
        if proposed['command_sandbox'] not in {'host','docker'}: raise ValueError('Choose Host or Docker')
        if proposed['harness_kind'] not in {'custom','codex','claude'}: raise ValueError('Choose a supported coding agent')
        if len(proposed['skills_dirs']) > 8 or any(not isinstance(p,str) or not p.strip() or not Path(p).expanduser().is_absolute() for p in proposed['skills_dirs']):
            raise ValueError('Choose up to eight absolute skill directories')
        if proposed.get('voice_url'): proposed['voice_url'] = endpoint(proposed['voice_url'])
        if proposed.get('voice_url') != self.data.get('voice_url'):
            proposed['voice_api_key'] = values.get('voice_api_key', '').strip()
        if proposed['api_protocol'] == 'ollama' and proposed['base_url'].rstrip('/').endswith('/v1'):
            raise ValueError('Use the Ollama server URL without /v1')
        from .reasoning import EFFORTS
        if proposed['reasoning_effort'] not in ('default', *EFFORTS):
            raise ValueError('Choose an available reasoning level')
        if any(proposed[k] != self.data[k] for k in ('base_url', 'api_protocol', 'model')) and 'reasoning_effort' not in values:
            proposed['reasoning_effort'] = 'default'
        if proposed['api_protocol'] != 'chat_completions' and proposed['reasoning_effort'] != 'default':
            raise ValueError('Reasoning controls need an explicit Chat Completions model capability. Use Default for this API format.')
        route_changed = any(proposed[k] != self.data[k] for k in ('base_url', 'api_protocol'))
        if route_changed:
            # A saved credential belongs to its exact endpoint and protocol.
            proposed['api_key'] = values.get('api_key', '').strip()
            if not values.get('model', '').strip():
                raise ValueError('Choose a model for the new provider')
        return proposed

    def update(self, values):
        proposed = self.proposed(values)
        old = self.data
        self.data = proposed
        try: self.save()
        except Exception:
            self.data = old
            raise

    def secure_credentials(self):
        if self.data.get('_credential_revision'): return
        self.data['_credential_revision'] = 'pending'
        try: self.save()
        except Exception:
            self.data.pop('_credential_revision', None)
            raise
