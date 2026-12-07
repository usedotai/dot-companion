# Changelog

## 0.1.0a8 · One-command setup

- One-command Mac and Windows x64 setup with managed Python, verified release downloads and four clear progress steps.
- Private installation logs, repeat-install reuse, concurrent installer protection and rollback release tracking.
- Onboarding opens after the local listener is reserved; opening an already running instance reuses it without starting a second runtime.
- Existing conversations, provider settings and computer permissions remain separate from installation.

## 0.1.0a7 · Interface polish

- Show the profile as a focused sheet in narrow windows, with a dimmed backdrop and keyboard navigation.
- Keep an open reply intact when dismissing the profile.
- Use consistent microphone, computer and browser icons.
- Show more of activity titles and open browser settings directly from the profile.

## 0.1.0a6 · First public alpha

- Added incoming Telegram photos, text documents, albums, message edits and paged long replies.
- Added browser element references, owned tabs, more actions, human handoff locks and explicit local-origin grants.
- Added daily and weekly timezone schedules, catch-up policies and per-job cooldowns.
- Added approved skill creation, prerequisite checks, resource manifests and persistent task plans.
- Added guarded text patches, task-local undo and bounded background command sessions.
- Added saved provider profiles, Ollama metadata caching, advertised reasoning choices and reported model usage.
- Added original-history recall, safer concurrent file writes and expanded local diagnostics.
- Isolated authentication cookies by state directory so test previews do not sign each other out.
- Published source and wheel packages with documented boundaries and a public contribution workflow.


## 0.1.0a5 · local candidate

- Native Messages, Gemini and Responses model protocols alongside compatible endpoints and Ollama.
- Supervised coding sessions and explicitly trusted local skills.
- Telegram voice messages, optional spoken replies and browser dictation.
- Versioned source installation, rollback and user login service definitions.
- Optional OS credential storage and Docker command isolation.
- Expanded diagnostics, setup controls and product documentation.
- Progressive Telegram replies in one message, quieter tool turns and menus that update in place.
- Button-based model/project/task navigation and ordinary-message answers and steering.
- Dot agent streaming with tools enabled, without changing models or providers.

This was a local candidate before the first public alpha. See the verification matrix for live versus fixture coverage.

## Earlier alpha development

These changes are included in the first public alpha.

- Collect short Telegram text bursts durably and preserve their project and model across restart.
- Bridge supported Telegram reactions to known messages without replaying uncertain sends.
- Review uncertain deliveries with their message and time, then confirm receipt without resending.
- Bound pending tasks and steering, and prevent waiting parents from starving delegated work.
- Compact active tool loops before context overflow while retaining original history and valid tool pairs.
- Cancel Telegram work with a standalone stop message and preserve quoted reply context.
- Reject unsupported incoming Telegram attachments explicitly and restrict error replies to the paired sender.
- Redact configured secrets before shortening error messages.
- Preserve drafts during steering and replacement dialogs during delayed settings saves.
- Show memory and reminder approvals in plain language and distinguish declined actions from expired approvals.
- Consolidate connection controls and show Docker fields only for Docker execution.

- Keep images and file outputs visible in reply threads.
- Refresh completed tasks when returning from settings without resetting open forms.
- Preserve newly typed drafts while a previous message is being submitted.
- Resume overdue reminders after choosing their next time.
- Preserve open dialogs when earlier connection or settings requests finish.
- Keep unsaved search settings when removing a stored search key.
- Fit animated characters in the narrow customization layout and validate blank names inline.
- Support horizontal keyboard navigation in mobile settings.

## 0.1.0a4 - 2026-12-04

Private source alpha. No public release or desktop installer.

- Split character customization into choices and a persistent preview with visible save controls.
- Add editable memory cards, confirmation before forgetting, and inline form errors.
- Render Markdown outputs with an optional source view.
- Improve dialog labeling, focus restoration, utility pages and narrow layouts.
- Prevent delayed permission checks from reopening closed dialogs.
- Distinguish paused rescheduled reminders from previous completed runs.
- Make browser approvals readable and retain reaction controls during conversation refresh.
- Expand setup, configuration, architecture and verification documentation.

## 0.1.0a3, local provider-choice alpha

- Provider selection in onboarding and settings, with Dot as the optional default.
- Native Ollama streaming, tool-result and screenshot handling, model discovery and capability checks.
- Keyless local configuration for Ollama and compatible servers; LM Studio and OpenRouter setup presets.
- Endpoint-scoped credential replacement and protection against switching providers during pending work.
- Explicit protocol, privacy and live-verification limits in the model guide.


## 0.1.0a2 - 2026-12-04

Local source alpha. Not publicly released.

- Separate saved connection settings from explicit verification.
- Add read-only doctor diagnostics, versioned migrations and memory provenance.
- Normalize and cache search results with bounded requests.
- Classify model failures and restrict automatic retries to safe pre-stream rate limits.
- Preserve steering boundaries and inherited child-task restrictions.
- Verify native capability instead of relying only on saved permission state.
- Track Telegram delivery per destination, preserve uncertain outcomes and retire resolved controls.
- Align Connections and Advanced controls and expose delivery failures.
- Document installation, integrations, limitations and source provenance.
- Replace the reference-derived onboarding motion calculation with an original animation.

## 0.1.0a1

Preserved local development baseline: persistent conversation, original characters, replies, files, images, scheduling, memory, browser and native tools.

### Unreleased: reference-audit preservation improvements

- Search original earlier messages after compaction, with bounded neighboring replies and conversation isolation.
- Refuse stale or unread existing-file replacements and binary document overwrites through the text tool.
- Report private-state metadata concerns through read-only diagnostics.
- Back up existing databases before adding the version 2 conversation index.
