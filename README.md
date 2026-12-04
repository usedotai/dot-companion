# Dot Companion

**One conversation. An agent that can act.**

Dot Companion is a self-hosted personal agent with persistent context, visual computer control, browser tools and scheduled work. Give it a name, choose a character and start a conversation. Research an idea, make a file, work in an app or pick up a task from your phone.

The interface feels like messaging. Underneath it is an asynchronous tool runtime with durable checkpoints, scoped approvals, context compaction and bounded delegation. Your companion keeps the conversation. You keep control of the actions.

Use a **Dot API key** for integrated inference and retrieval, **Ollama** for local inference, or **LM Studio, OpenRouter and compatible endpoints**. Dot is the default, not a requirement. [Provider compatibility](docs/models.md) explains the protocols and limits.

> Private source alpha. macOS is the primary tested platform. This repository is a development distribution, not a signed desktop installer or a hosted service.

## Start locally

Use Python 3.13 for the tested dependency lock. Source requires Python 3.11 or newer. Node is needed only for frontend tests. Optional visual computer control requires macOS 14 or newer and Apple's command-line developer tools. Browser control requires Google Chrome and the optional browser dependency.

From this repository or an extracted source package:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps .
.venv/bin/dot-companion --open
```

Choose a name and character, then select your provider and model. Local Ollama needs no Dot key or account. The introduction uses your model, so hosted providers may charge for it. If the browser does not open, use the private URL in `~/.dot-companion/launch-url.txt`. Do not share that URL.

## First success

This small workflow was exercised in the local acceptance run:

> Make a tiny care guide for my desk plant, Sproutacus. Save it as plant.md.

Review the proposed file and allow it. Open the finished Markdown document directly in the conversation. Reply to its message to refine the advice without starting a separate chat.

Then try:

> Show me two pictures of elephants.

> In two minutes, remind me here to relax my shoulders. Just once.

Image results appear inline. A simple reminder delivers locally without another model call at delivery. Companion must stay running.

## Built for more than replies

| Capability | What it does |
| --- | --- |
| Persistent conversation | Reply threads, reactions, original characters and durable history. |
| Memory and compaction | Relevant memory retrieval, revision tracking, explicit forgetting and summaries that retain original history. |
| Visual computer use | Fresh screenshots and app-scoped approvals through the native macOS helper. |
| Isolated browser | A separate Chrome profile with navigation, page inspection, interaction and human handoff. |
| Files and commands | Workspace file tools, readable output previews and approval before consequential execution. |
| Delegation and steering | Bounded child tasks, inherited tool restrictions, cascading cancellation and direction changes between eligible actions. |
| Schedules and channels | Local reminders, scheduled agent tasks, Telegram pairing and Gmail integration. |
| Coding-agent bridge | A local JSON-RPC stdio interface. Companion remains the approval authority. |
| Diagnostics | Explicit connection checks and a read-only `doctor` command. |

## Guides

- [Setup and everyday use](docs/getting-started.md)
- [Models and providers](docs/models.md)
- [Computer permissions](docs/computer.md) and [browser access](docs/browser.md)
- [Telegram](docs/telegram.md) and [Gmail](docs/gmail.md)
- [Memory](docs/memory.md) and [schedules](docs/schedules.md)
- [Coding-agent integration](docs/coding-agents.md)
- [Configuration and local data](docs/configuration.md)
- [Architecture](docs/architecture.md), [verification status](docs/verification.md) and [troubleshooting](docs/troubleshooting.md)

## Boundaries that matter

Companion runs as your OS user. Approved commands and native apps are not sandboxed. Model mistakes remain possible. It must remain running for polling and reminders, and it does not wake a sleeping Mac.

Credentials currently live in owner-only local files, not an encrypted Keychain store. Inference goes to the endpoint you choose. Local model inference does not make enabled web or messaging integrations offline. Do not expose the loopback server publicly. Read [Security](SECURITY.md) before connecting sensitive accounts.

Telegram, Gmail and local-model adapters have protocol tests; live account and local-model acceptance remain incomplete. Other platforms have not received macOS-level testing. See the [verification matrix](docs/verification.md) rather than assuming every integration has been exercised live.

## Build with us

Read [Contributing](CONTRIBUTING.md), [Changes](CHANGELOG.md) and [Third-party notices](THIRD_PARTY_NOTICES.md). Dot's code is MIT-licensed. Required upstream attribution stays with adapted work. The distribution excludes reference-app bundles, private runtime state and credentials.
