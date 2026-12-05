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

## Telegram intake review, 5 December 2026

The stop-phrase policy in `companion/telegram_intake.py` is adapted from
`src/auto-reply/reply/abort-trigger-text.ts` at OpenClaw revision
`9e1d7e627d849dcd2bf8bee8a20c83d3b12dc1ee`. It retains whole-message matching,
whitespace normalization and multilingual stop words. Companion restricts
cancellation to the paired sender and current project. Copyright (c) 2026
OpenClaw Foundation, MIT; see `licenses/OpenClaw-MIT.txt`.

Quoted-message routing and unsupported-attachment feedback are independent Python
implementations using Companion's existing delivery receipts and conversation IDs.
Attachment feedback is not inbound media support.

## Runtime and Telegram continuation, 5 December 2026

The following implementation paths were inspected at OpenClaw revision
`9e1d7e627d849dcd2bf8bee8a20c83d3b12dc1ee`, under the MIT notice retained above.
Companion uses independent Python code and its existing SQLite runtime. No
upstream framework, assets or credentials were copied.

| Upstream source | Companion source | Purpose and difference |
| --- | --- | --- |
| `extensions/telegram/src/bot-handlers.inbound-buffer.ts` | `companion/telegram_buffer.py` | Bounded text collection and stop bypass. Companion persists sealed membership and stable submission identities; this does not add upstream media hydration or albums. |
| `extensions/telegram/src/send-actions.ts`, `extensions/telegram/src/bot-handlers.event-bindings.ts` | `companion/telegram_reactions.py`, `telegram.py` | Native reactions with private sender and known-message checks. Unknown sends are not blindly retried. |
| `src/auto-reply/reply/queue/settings.ts`, `src/auto-reply/reply/queue/enqueue.ts` | `companion/runtime.py` | Explicit pending-work bounds. Companion rejects overflow instead of silently dropping accepted work. |
| `src/agents/context-window-guard.ts` | `companion/context_budget.py` | Per-round request budgeting. Companion retains exact task anchors and complete latest tool exchanges in checkpoint-only compaction. |

The parent/child scheduling repair and delivery reconciliation UI were designed
for Companion's own runtime and receipts. Source comparison identified the gaps;
fixture tests establish the behavior implemented here.

## December 5 reference comparison

Original Python implementations of conversation recall, stale text-write detection and private-state diagnostics were informed by behavior inspected in Hermes Agent (`75e05d827aea2375bfd967401c054c7fe394e9d8`, `tools/session_search_tool.py`, `tools/file_tools_write_guards.py`) and OpenClaw (`2794be9d12f0813650e31173e472c81a99c51598`, `src/security/audit-fs.ts`). These additions do not include verbatim upstream implementation code or add their framework dependencies. Existing upstream license notices remain intact.


## Telegram media and revisions, 5 December 2026

Original Python code in `telegram_media.py`, `telegram_edits.py` and `telegram_pages.py` was informed by OpenClaw's bounded album collection and delivery behavior at revision `2794be9d12f0813650e31173e472c81a99c51598` (`extensions/telegram/src/bot-handlers.inbound-media.ts`, `extensions/telegram/src/draft-stream-message.ts`) and Hermes Agent's authenticated edited-message events at revision `75e05d827aea2375bfd967401c054c7fe394e9d8` (`plugins/platforms/telegram/adapter.py`). No upstream implementation code was copied. The existing MIT notices remain intact. Companion's edit-as-steer policy is an independent design, not a claim that upstream uses the same policy.

### Browser controls and model metadata, 5 December 2026

The original Python implementations in `browser.py` and `browser_policy.py` were informed by OpenClaw's observation-reference and operator-takeover contracts at revision `2794be9d12f0813650e31173e472c81a99c51598` (`extensions/browser/src/browser/pw-role-snapshot.ts`, `extensions/browser/src/browser-tool.operator-control.ts`, `extensions/browser/src/browser-tool.schema.ts`) and Hermes Agent's network-policy ordering at revision `75e05d827aea2375bfd967401c054c7fe394e9d8` (`tools/browser_url_policy.py`). Companion uses its own element-handle lifecycle, task-owned handoff storage and browser request checks. It does not vendor either browser framework.

`model_metadata.py` is an original bounded in-memory cache, informed by Hermes Agent's separation and invalidation of model metadata (`agent/model_metadata_cache.py`, the same pinned revision). Companion does not copy its persistent-cache implementation or model-name overrides. Reasoning options come only from the connected provider's explicit catalog declarations. These additions contain no copied upstream implementation code.
