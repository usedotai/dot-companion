import json
import os
import secrets
from pathlib import Path
from .providers import endpoint, model_configured

DEFAULTS = {
    "avatar": "ember", "name": "Dot", "appearance": "coral", "onboarding_complete": False, "base_url": "https://api.usedot.xyz/agent/v1",
    "model": "dot-kimi-k2-6", "api_key": "", "api_protocol": "chat_completions", "max_steps": 32,
    "context_chars": 60000, "output_tokens": 4096,
    "instructions": "", "search_url": "", "search_key": "",
    "telegram_token": "", "google_client_id": "", "google_client_secret": "",
    "gmail_tokens": {}, "browser_enabled": False, "computer_enabled": False,
    "computer_command": [], "harness_command": [], "voice_url": "",
    "voice_model": "", "transcription_model": "",
}
SECRETS = {"api_key", "search_key", "telegram_token", "google_client_secret", "gmail_tokens", "local_token"}


class Config:
    def __init__(self, home):
        self.home = Path(home).expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.home, 0o700)
        self.path = self.home / "config.json"
        self.data = {**DEFAULTS, **(json.loads(self.path.read_text()) if self.path.exists() else {})}
        self.data.setdefault("local_token", secrets.token_urlsafe(32))
        self.save()

    def save(self):
        path = self.path.with_suffix(".tmp")
        fd = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=2)
        os.replace(path, self.path)

    def public(self):
        return {**{k: v for k, v in self.data.items() if k not in SECRETS},
                "connected": model_configured(self.data), "api_configured": model_configured(self.data),
                "api_key_saved": bool(self.data['api_key']),
                "search_key_saved": bool(self.data['search_key']),
                "telegram_configured": bool(self.data["telegram_token"]),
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
            if k not in DEFAULTS or k == "gmail_tokens":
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
        if proposed['api_protocol'] not in {'chat_completions', 'ollama'}:
            raise ValueError('Choose a supported API protocol')
        if proposed['api_protocol'] == 'ollama' and proposed['base_url'].rstrip('/').endswith('/v1'):
            raise ValueError('Use the Ollama server URL without /v1')
        route_changed = any(proposed[k] != self.data[k] for k in ('base_url', 'api_protocol'))
        if route_changed:
            # A saved credential belongs to its exact endpoint and protocol.
            proposed['api_key'] = values.get('api_key', '').strip()
            if not values.get('model', '').strip():
                raise ValueError('Choose a model for the new provider')
        return proposed

    def update(self, values):
        proposed = self.proposed(values)
        self.data = proposed
        self.save()
