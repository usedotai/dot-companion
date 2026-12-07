<div align="center">

# Dot Companion

### A personal agent. On your computer. In your pocket.

One conversation that remembers, uses your apps and keeps working when you close the tab.

[Get started](#get-started) · [Connect Telegram](docs/telegram.md) · [Choose a model](docs/models.md) · [Read the docs](#go-further)

</div>

Dot Companion is a self-hosted personal agent. Give it a name and a character, tell it what you need, and come back to the same conversation. It can research, work with files, see and use your Mac, browse the web, remember preferences and run scheduled tasks. Pair Telegram to send work, answer questions and approve actions from your phone.

Use a **Dot API key**, connect another provider, or run models locally with **Ollama**. Your model choice is independent of your conversation, tools and memory.

<p align="center"><img src="docs/media/first-success.png" alt="Dot Companion creating and reviewing plant.md from the first-success prompt" width="920"></p>

## What you can do

**Ask once. Keep the context.** Reply to an earlier message, save a preference, change direction mid-task or pick up the conversation from Telegram. Dot can search original messages after working context is compacted.

**Let it use your computer.** The macOS helper returns fresh screenshots and accessibility data, checks the target app before input and supports an approval scoped to one app for one task. Browser work uses a separate Chrome profile, observation-bound element references, owned tabs and a handoff that pauses automation while you sign in.

**Put your coding tools to work.** Connect an installed coding CLI for a supervised session, or expose Companion's task tools to another agent over stdio. Delegated actions still come back through Companion's approvals. See [supported agents and compatibility limits](docs/coding-agents.md).

**Make it useful tomorrow, too.** Save memories with provenance. Set a reminder that needs no model call at delivery. Schedule a daily or weekly task in your timezone. Install the user login service so the conversation remains available with the browser tab closed.

**Keep what works.** Ask Dot to save a useful workflow as a local skill. Review it before saving. Skills load on demand with prerequisites, bounded discovery and resource hashes. Persistent task plans survive working-context compaction.

## Get started

This is a **source alpha**, with macOS as the primary tested platform. There is no signed consumer installer or public automatic-update feed yet.

On a **Mac**, paste this into Terminal. The installer prepares a private Python runtime, verifies the release and opens onboarding. No Git, Homebrew or npm setup is needed:

```sh
curl -fsSL https://raw.githubusercontent.com/usedotai/dot-companion/v0.1.0-alpha.8/install.sh | bash
```

On **Windows x64**, paste this into PowerShell:

```powershell
irm https://raw.githubusercontent.com/usedotai/dot-companion/v0.1.0-alpha.8/install.ps1 | iex
```

Keep the terminal window open while Companion runs. Both installers open the same character and model setup. Windows native computer control is not included. The Mac supports Apple Silicon and Intel; Windows ARM64 is not yet validated. Linux and manual Python instructions are in the [installation guide](docs/install.md).

Choose a name, character, provider and model. Hosted inference can incur provider charges, including the first introduction. With Ollama, select the local server and an installed tool-capable model. No Dot account is required.

Browser control needs an installed Chrome; native Mac control also needs Apple command-line developer tools. Follow [browser setup](docs/browser.md) and [computer access](docs/computer.md) when enabling them.

Your private launch link is saved in `~/.dot-companion/launch-url.txt`. Do not share it. [Installation, updates and rollback →](docs/install.md)

## Try it

Start with a small, visible result:

> Make a tiny care guide for my desk plant, Sproutacus. Save it as plant.md.

Review and approve the file. Open it in the conversation, then reply to refine it.

Then try an image search, a reminder or an app task:

> Show me two pictures of elephants.
>
> In two minutes, remind me to stretch.
>
> Open Calculator and calculate 7 × 8.

Computer control requires macOS permissions and a separate in-app approval. You can stop a task at any time. It does not silently grant itself access to another app.

## Use it from your phone

1. Create your own Telegram bot with **@BotFather**.
2. Enter its token in **Connections → Telegram**.
3. Send the displayed pairing command in a private chat with your bot.

Send tasks, switch models, inspect progress and answer approvals. The navigation menu stays available between replies. Optional voice messages use the audio endpoint you configure. Your computer must remain awake and Companion must remain running. [Telegram setup →](docs/telegram.md)

## Models are your choice

| Connection | Protocol |
| --- | --- |
| Dot, OpenRouter, LM Studio and compatible servers | Chat Completions |
| Ollama | Native Ollama chat |
| Anthropic | Native Messages |
| Gemini | Native streaming content generation |
| Responses-compatible endpoints | Stateless Responses |

Streaming adapters preserve tool calls, results and supported reasoning metadata. They do not silently switch providers after an error. Models differ in vision, tools, context limits and quality. New native adapters have local protocol tests; live provider acceptance is listed separately in the [verification matrix](docs/verification.md).

## Built to keep working

- **Durable execution:** saved task checkpoints, interrupted-action tracking, steering and cascading child cancellation.
- **Memory:** relevant retrieval, source records, revision history and explicit forgetting.
- **Delivery:** per-destination receipts, bounded retries and explicit unknown outcomes instead of blind replay.
- **Approval authority:** exact arguments, expiring requests and task-scoped app grants.
- **Optional isolation:** Docker for shell commands, with a workspace-only mount and network off by default.
- **Optional OS credentials:** verified migration to an approved system credential store, with no silent plaintext fallback.
- **Diagnostics:** `dot-companion doctor` reads local configuration and prerequisites without calling a model or changing permissions.

## Privacy has a boundary

The runtime and history live on your computer. Inference goes to the provider you choose. Local Ollama can keep inference local; web search, Telegram, Gmail and other enabled connections still contact their services. Dot provider policy is separate from the open-source runtime.

Default credentials use owner-only files. OS storage is optional. Approved host commands and computer actions can affect your real files and apps. Docker isolation applies to shell commands only. Do not expose the local server to the internet. [Security model →](SECURITY.md)

## Go further

| Set up | Understand | Build |
| --- | --- | --- |
| [Install and update](docs/install.md) | [Memory](docs/memory.md) | [Architecture](docs/architecture.md) |
| [Models](docs/models.md) | [Schedules](docs/schedules.md) | [Contributing](CONTRIBUTING.md) |
| [Computer access](docs/computer.md) | [Skills](docs/skills.md) | [Verification](docs/verification.md) |
| [Browser](docs/browser.md) | [Coding agents](docs/coding-agents.md) | [Changes](CHANGELOG.md) |
| [Telegram](docs/telegram.md) · [Gmail](docs/gmail.md) | [Voice](docs/voice.md) | [Third-party notices](THIRD_PARTY_NOTICES.md) |
| [Configuration](docs/configuration.md) | [Files and processes](docs/execution.md) | [Troubleshooting](docs/troubleshooting.md) |
| [Task plans](docs/task-plans.md) | [Isolation and credentials](docs/isolation.md) | [Roadmap](ROADMAP.md) |

Built in the open. MIT-licensed. Contributions welcome. Required upstream attribution is retained. The source distribution excludes private state, credentials and reference-app bundles.
