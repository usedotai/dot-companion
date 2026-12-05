# Coding agents

## Let Companion run an installed agent

Choose **Codex** or **Claude Code** in Advanced, then select an existing project. If the CLI is not on your PATH, set its executable command explicitly. Companion does not install these CLIs, import another app's accounts or copy credentials. External agents use their own configured account, billing and privacy settings.

Try: “Use the configured coding agent to inspect this project and suggest one small improvement.” Starting the external agent requires approval. Commands and file changes are separate, one-time decisions. Review the project before asking it to edit.

Codex uses its app-server stdio protocol. Companion starts or resumes its own session, streams visible progress, supports active-turn steering and interrupts the process when you cancel. It requests read-only sandboxing and the untrusted approval policy, verifies the returned policy and declines unsupported approval requests. File changes require a visible change payload. It never accepts a session-wide permission grant.

Claude Code uses bidirectional stream-json with a PreToolUse approval hook and the host permission callback. Available tools are limited to Read, Write, Edit, Glob, Grep and Bash. Project/user setting sources, external MCP servers and slash commands are disabled for this adapter. Each tool request goes through Companion. The CLI must advertise fail-closed hook support; older versions are rejected before a user task is sent. Live steering is currently Codex-only. For Claude, send a follow-up when the current turn finishes.

These are host processes, not the Docker command sandbox. If you select Docker command isolation, external coding execution is blocked until you explicitly select Host. Approval does not make an arbitrary command safe, and third-party agent behavior still depends on that installed agent.

### Sessions and recovery

A local session belongs to one conversation, project directory and agent kind. `harness_sessions` lists sessions in that conversation. Pass the returned `session_id` in a later `harness` call to continue. Sessions from another conversation cannot be resumed through this tool.

The session registry is saved in `coding-sessions.json` with owner-only permissions. On restart, running sessions become interrupted. No prompt, command or uncertain action is replayed automatically. Start a new explicit request after inspecting the project. Stream input is bounded to 1 MiB per line and 16 MiB per run. A run has a 30-minute default timeout and at most four concurrent sessions. Cancellation terminates the owned process group on POSIX.

### Verification status

Protocol fixtures cover approvals and denials, streams, session ownership, resume, cancellation, timeouts, malformed messages and Codex steering. An isolated local probe of codex-cli 0.173.0-alpha.4.1 completed initialization and thread creation with read-only/untrusted policy, without starting inference. This is not a paid end-to-end coding acceptance test.

Claude Code 2.1.114 accepted the control handshake but did not advertise `hook_on_failure_supported`, so Companion blocks it. A separate task-local copy of 2.1.337 advertised both `hook_on_failure_supported` and `hooks_applied`. That capability check sent no user task and used no inference. Use a compatible CLI and complete a bounded coding acceptance test before relying on this integration. The installed CLI was not replaced.

### Protocol references

The Codex schema was generated locally with `codex app-server generate-json-schema`; no app implementation was copied. The Claude wire format was checked against the [official Python SDK query implementation](https://github.com/anthropics/claude-agent-sdk-python/blob/ffa7c116e4b18aefad5c3683b2222df2b5094277/src/claude_agent_sdk/_internal/query.py), revision `ffa7c116e4b18aefad5c3683b2222df2b5094277`. This adapter is an independent protocol implementation and does not bundle that SDK.

OpenClaw's distinction between [persistent ACP agents](https://docs.openclaw.ai/tools/acp-agents) and plain CLI backends informed session ownership, explicit controls and the documented trust boundary. No OpenClaw implementation or dependency tree was copied into this module.

## Let another agent use Companion tools

Start Companion first. Configure your client with the installed stdio server:

```json
{
  "command": "/absolute/path/to/.venv/bin/dot-companion-tools",
  "args": ["--home", "/absolute/path/to/private-state", "--port", "8734"]
}
```

Use the same home and port as the running server. The bridge reads its local control token directly; do not put that token in client configuration.

The supported interface is newline-delimited JSON-RPC over stdio with the `2024-11-05` tool protocol. It supports initialize, ping, tools/list and tools/call. Notifications receive no reply. Requests are bounded to 1 MiB. Malformed parameters return protocol errors; tool failures return `isError` content. There is no new network listener.

Tools: `companion_state`, `companion_project`, `companion_task`, `companion_history`, `companion_cancel`. Submission returns a durable task ID. Poll state or history for progress. The bridge does not approve actions; use Companion or its paired channel.

Clients that support this stdio protocol can be configured this way. The included protocol tests and subprocess smoke test are the compatibility baseline. No particular third-party client release is certified by this alpha.

The **Custom** coding-agent option retains the original JSON-stdio executable adapter. It is separate from this tool server and the named session adapters. Custom executables receive a bounded JSON request and run with local OS access after approval. They do not inherit Companion's internal tool restrictions automatically. Use only a trusted adapter. Companion child agents retain their existing depth, count and cancellation limits.
