# Architecture

Companion is one Python asyncio runtime with a vanilla JavaScript frontend. It does not import a separate agent framework. SQLite is the durable state owner; the browser is a client, not the source of truth.

```text
Browser UI       Telegram worker       Coding-agent stdio bridge
    |                   |                         |
    +-------------------+-------------------------+
                        |
             Authenticated local server
                        |
             Task runtime and approvals
                  /     |      \
          Model adapter |       Built-in tools
                        |       Files, shell, browser,
                      SQLite    native input, email
```

## A task, end to end

1. A client submits a message and its conversation, reply and workspace context.
2. The runtime persists the task and its allowed tool set.
3. Context assembly retrieves relevant memories, retained conversation and any applicable summary. Model adapters normalize streaming responses and tool calls.
4. Tools validate arguments. Actions that require approval create a decision tied to the proposed effect; the runtime suspends that action until a decision arrives. Read-only tools can proceed within their existing scope.
5. Execution records tool results and checkpoints. Results feed the next model step; conversation events stream to clients.
6. Completion, cancellation or failure persists independently of channel delivery.

The implementation is split across `server.py` (HTTP and events), `runtime.py` (task lifecycle), `store.py` (SQLite), `providers.py` (provider configuration), `tools.py` (tool dispatch), `native.py` (computer helper), `telegram.py` and `gmail.py` (channels), and `bridge.py` (stdio). Read the current source for exact interfaces.

## Context and execution

Compaction creates a working summary without deleting the original conversation. Reply relationships and tool-call/result pairs survive context assembly. Memory retrieval ranks relevant entries and preserves provenance; forgetting removes active values and records a tombstone.

Steering is accepted at eligible action boundaries. Unstarted tool calls receive skipped results, maintaining protocol pairing. Already committed effects stay committed. Repeated identical calls are bounded, with exemptions for legitimate waiting and observation. Delegation intersects parent restrictions with the child's tool set, limits depth and child count, and cascades cancellation.

Each conversation accepts up to 20 queued tasks and each active task up to 20 unconsumed steering messages. The runtime caps total queued, running and waiting tasks at 256. At most 12 execution slots run concurrently; parents waiting for children release their slot so a full set of delegating parents cannot starve the child queue. Root admission remains bounded while parents wait. A full queue defers an automatic schedule occurrence rather than losing it. Direct reminders do not consume model execution slots.

Every model round budgets the system prompt, complete tool schemas and projected message history. When necessary, active compaction replaces only the working checkpoint with a bounded summary, exact task and steering anchors, and the latest complete call/result group. Original messages remain in SQLite. An oversized latest result fails explicitly rather than dropping its tool identity or replaying effects. The estimate uses conservative UTF-8 bytes and reserved image space, not an exact provider tokenizer.

## Tools and trust

Search normalizes supported provider results, bounds response size and runtime, and caches briefly by configuration fingerprint. Browser sessions have isolated profiles. Native input requires a current observation bound to the task and verified app process. Optional task-scoped app approvals expire with the task; they do not grant another app or task access.

The local control token protects API and artifact routes. Origin and Host validation complement loopback binding. These controls are not an OS sandbox. See [Security](../SECURITY.md).

## Persistence and delivery

SQLite stores original messages, tasks, checkpoints, action decisions, schedules, memories and delivery receipts. Additive migrations back up existing state before upgrading it. Configuration writes use a temporary owner-only file and atomic replacement.

Schedules track execution separately from delivery. Delivery receipts distinguish pending, sending, sent, failed, unknown and user-confirmed per destination. Recovery marks abandoned sends unknown rather than assuming failure and sending again. User confirmation clears an uncertain delivery warning without contacting Telegram. This is conservative recovery, not distributed exactly-once delivery.

The Telegram text buffer seals batch membership before submitting a task. Stable source identities recover a crash between task submission and receipt persistence. Sender, bot configuration and project ownership are checked again at dispatch. Pending intake text is stored in the same local state database as conversation history. Photo albums and general attachment ingestion are not implemented by this text buffer.

## Extension boundaries

The provider adapters accept compatible Chat Completions, native Ollama, Messages, Gemini and stateless Responses protocols. The optional JSON-stdio coding adapter and the separate stdio tool server are documented in [Coding agents](coding-agents.md). Neither can approve its own actions through the bridge.

Selected upstream patterns are recorded in [Third-party notices](../THIRD_PARTY_NOTICES.md), with revision, path, license and purpose. Reference application bundles and assets are not dependencies.

## Platform services

`harness.py` owns bounded external coding sessions and conversation ownership; approval requests return to the ordinary runtime action table. `skills.py` loads explicitly selected local text references with hashes and size limits. Neither grants new tool authority.

`voice.py` provides optional bounded recorded-audio transport for the browser and Telegram. Voice credentials are tied to the configured endpoint. `service.py` creates user login definitions; `credentials.py` supports explicit OS-store migration. `sandbox.py` isolates shell commands in an existing Docker image without a host fallback. The source installer retains versioned Python runtimes and an explicit rollback target. These remain separate boundaries, not one universal sandbox.
