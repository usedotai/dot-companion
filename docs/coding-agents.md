# Connect a coding agent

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

Advanced → Coding agent is a separate, optional JSON-stdio command adapter for delegating work. It is not this tool server, and does not import an external agent's accounts. Approved commands execute with your local OS access. Child tasks inherit the parent's tool restrictions and cancellation; depth and child-count limits still apply.
