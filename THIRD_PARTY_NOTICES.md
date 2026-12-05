# Third-party notices

Dot Companion uses selected design patterns from OpenClaw, pinned at commit `266b38ceb7dd555a7a94226cc3d0a33032da04e9` in https://github.com/openclaw/openclaw. Upstream is MIT-licensed, Copyright (c) 2026 OpenClaw Foundation. The full notice is retained in `licenses/OpenClaw-MIT.txt` and in built distributions.

These are Python implementations adapted to Companion's existing runtime, not a vendored copy of OpenClaw's TypeScript framework. No OpenClaw dependency tree or plugin marketplace is included.

| Upstream path at the pinned revision | Companion implementation | Purpose and reuse boundary |
| --- | --- | --- |
| `src/infra/retry-policy.ts` | `companion/reliability.py`, `model.py` | Bounded retry and failure classification pattern; Python logic written for this runtime. |
| `docs/tools/loop-detection.md` | `companion/reliability.py`, `runtime.py` | Detect repeated calls while exempting observation. |
| `src/cron/service/delivery-attempt-fence.ts`, `docs/automation/cron-jobs/delivery.md` | `companion/telegram.py`, `migrations.py` | Separate execution and delivery, persist attempts before sending, preserve uncertain outcomes. Existing scheduler retained. |
| `docs/concepts/queue-steering.md` | `companion/runtime.py` | Steering at action boundaries; committed actions remain committed. |
| `docs/concepts/compaction.md`, `docs/concepts/memory-provenance.md` | `companion/runtime.py`, `store.py` | Context budgets and provenance; original history retained. |
| `docs/platforms/mac/permissions.md`, `apps/macos/Sources/OpenClaw/PermissionManager.swift`, `apps/macos/Sources/OpenClaw/PermissionManager+Resolution.swift` | `companion/native_source/ComputerHelper.swift`, `tools.py` | Permission lifecycle and fresh capability checks. No identity copying or automatic reset. |
| `extensions/searxng/src/searxng-search-provider.ts`, `extensions/searxng/src/searxng-client.ts` | `companion/search.py` | Provider validation, normalized results and configuration-isolated caching. |
| `docs/concepts/agent-runtimes.md`, `docs/tools/subagents/nesting.md`, `docs/tools/subagents/tool-policy.md` | `companion/runtime.py`, `bridge.py` | Parent restrictions, cancellation and explicit protocol boundaries. |
| `ui/docs/design-system/settings-design.md`, `README.md`, `docs/start/getting-started.md` | Settings and documentation | Task-oriented rows, first-success documentation and explicit limitations. No upstream visual assets copied. |
| `extensions/telegram/src/outbound-media.ts`, `extensions/telegram/src/bot/delivery.resolve-media.ts`, `extensions/telegram/src/approval-callback-data.ts`, `docs/channels/telegram/media.md`, `docs/nodes/computer-use.md` | `companion/telegram.py`, `tools.py`, `runtime.py` | Reviewed typed native media delivery, scoped callbacks and capability availability. Independent Python implementation; no upstream code copied for this change. |
| `extensions/telegram/src/draft-stream.ts`, `extensions/telegram/src/draft-stream-message.ts`, `extensions/telegram/src/preview-streaming.ts`, `docs/channels/telegram/messaging.md` | `companion/telegram_replies.py`, `telegram.py`, `runtime.py` | Same-message reply previews, paced edits, quiet tool rounds and uncertain initial-send handling. Independent Python implementation using Companion's event store; no upstream code copied. |

## Dependencies

The dependency lock records versions used in validation. Packages retain their own licenses and notices, supplied by their distributions. Runtime dependencies are aiohttp and its dependencies; Playwright and its dependencies are optional browser tooling. Build tools are separate in `requirements-dev.lock`. Google Chrome and Apple developer tools are user-installed prerequisites, not bundled products.

## Artwork and UI

See `docs/assets.md` and `docs/asset-manifest.json`. No extracted reference-app bundle, character renderer, font, logo or account state is included. Layout observations informed earlier development; the alpha retains Dot-authored HTML/CSS and its own character illustrations. A source-derived onboarding motion calculation was replaced with an original three-keyframe animation. This is a technical provenance review, not a legal opinion about visual similarity or exclusive rights in generated artwork.

## December 2026 platform work

Background operation, bounded local skills and persistent external-agent sessions were independently implemented after reviewing OpenClaw's [skills](https://docs.openclaw.ai/tools/skills), [ACP agents](https://docs.openclaw.ai/tools/acp-agents) and [sandboxing](https://docs.openclaw.ai/gateway/sandboxing) documentation. These additions do not vendor OpenClaw code or require its runtime. The earlier pinned adaptations and their license remain listed above. Provider wire formats and coding-agent protocol references are documented in the corresponding guides.
