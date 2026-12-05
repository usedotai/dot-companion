# Configuration and local data

The default home is `~/.dot-companion`. Use `--home /absolute/path` for a separate installation or test state, and `--port` for another local port. Run `dot-companion --help` for current options. Keep test state separate from your regular companion.

The home contains configuration, credentials, the local control token, SQLite state, workspaces, artifacts and optional browser profiles. These can contain private information. Do not commit the home directory or copy it into bug reports.

Edit provider and connection settings through the UI. Blank secret fields retain saved values unless the workflow explicitly replaces them. Changing the model endpoint or protocol clears the old provider credential; enter the new one deliberately. Finish or cancel pending work before switching providers.

## Diagnostics

```sh
dot-companion doctor
dot-companion doctor --json
```

Doctor reads prerequisites, local configuration and available capabilities. It does not repair permissions, connect accounts, start inference or automatically delete anything. Output is redacted, but still inspect it before sharing.

## Back up and restore

Stop your own Companion server before making a consistent copy of its state directory. Store the copy on trusted encrypted storage. Restore into a separate home and port first. Do not run two servers against the same SQLite database. Schema migration creates a pre-migration backup, which can retain values later forgotten in active memory.

## Optional dependencies

The tested lock includes the browser dependency. For a minimal installation made without that lock, install the browser extra in the same environment when needed:

```sh
python -m pip install '.[browser]'
```

Google Chrome must already be installed. The native macOS helper is built from included source when required and needs Apple's command-line developer tools. The fallback computer extra is experimental and has not received equivalent live acceptance. No consumer installer or automatic update service is included in this alpha. An optional user login service can keep the local server running; see [Install and update](install.md).

## Platform additions

`api_protocol` also accepts `anthropic`, `gemini` and `responses`. Changing the endpoint or protocol clears the old inference key unless a replacement is supplied.

`harness_kind` selects `custom`, `codex` or `claude`; `skills_dirs` contains explicitly trusted absolute paths. `command_sandbox` selects `host` or `docker`, with `sandbox_image` and an opt-in `sandbox_network`. None of these settings installs an external tool.

Voice is off by default. `voice_enabled`, `voice_url`, `voice_api_key`, `transcription_model`, `voice_model` and `voice_name` configure recorded dictation and spoken replies. A separately configured audio endpoint never receives the inference key automatically.

The optional credential migration is a CLI operation, not a settings field. Internal credential revisions are excluded from public settings. See [isolation and credentials](isolation.md).
