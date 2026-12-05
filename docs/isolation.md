# Command isolation and credentials

## Choose where commands run

Advanced → Command isolation controls `run_command` only.

**Host** runs approved shell commands as your user, inside the chosen project directory. A working directory is not a security sandbox.

**Docker** runs approved commands in an already installed Docker image. The container gets only the selected workspace mount, a read-only root filesystem, a temporary directory, bounded memory/CPU/processes, no extra capabilities and no network by default. Pull and review an image yourself before selecting it. Companion never installs Docker, pulls an image or falls back to host execution automatically.

The workspace is writable, including its private files. Review commands before approval. This setting does not isolate native apps, browser sessions, coding-agent processes, connectors or Python file tools. It is not a claim that the entire agent is sandboxed. Docker execution requires a working local Docker daemon and has fixture coverage in this alpha.

## Store secrets in the OS

The default source setup uses owner-only local configuration files. For an OS credential store, install the optional extra into the same environment:

```sh
python -m pip install '.[secure]'
dot-companion credentials secure
```

Use the Python belonging to your installation. The command writes and verifies credentials before atomically replacing their plaintext values with a revision reference. macOS Keychain, Windows Credential Locker and Linux Secret Service backends are supported; unrecognized or plaintext fallback backends are rejected. An unavailable or locked store fails closed.

OS prompts must be approved locally. Do not share your password with the agent. Older backups can still contain file-based credentials. Credential snapshots are versioned to preserve recovery if an atomic save fails; older snapshots may remain in the OS store. Revoke a compromised provider key at the provider, not only in local settings.

The data folder still contains conversation and tool history. OS credential storage does not encrypt that history or make an external model provider private. Inference goes to the endpoint you select; Telegram, Gmail and web requests go to those services when enabled.
