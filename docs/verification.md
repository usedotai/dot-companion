# Verification

## December 5 platform candidate

Verified locally on an Apple Silicon Mac with Python 3.13.2. This candidate is separate from the retained earlier preview.

| Area | Evidence and result |
| --- | --- |
| Automated suite | 285 Python tests passed, including compiled native scope guards, provider streams, approvals, cancellation, skills, voice and delivery fixtures. No skips in the final run. |
| Frontend | JavaScript syntax checks and the repository's Node regression tests passed. |
| Live model | Dot/Kimi completed onboarding and a skill-list/read task. Stored tool results confirm both skill operations completed. |
| UI | Onboarding, named coding-agent selection, skills setup, voice form and conversation inspected visually. The voice form and conversation were also inspected at 390 px width. |
| Installation | The source installer created an isolated runtime, a second installation switched versions, and rollback restored the prior launcher. |
| Background service | A task-owned macOS LaunchAgent started a fresh local server, returned HTTP 200 and was removed. Its private test state was preserved. |
| Command isolation | A real Docker invocation wrote a bounded result in the selected workspace with network disabled. It used an existing image; no image was downloaded. |
| Coding CLI | Independent no-inference Codex handshake verified read-only sandbox and untrusted approval policy. Claude 2.1.114 lacked fail-closed hooks and stays blocked. A task-local 2.1.337 handshake advertised both required hook capabilities; no inference was started. |
| Credentials | Mock OS-store tests cover verified migration, reload, secret redaction and failed-write preservation. No live Keychain migration was performed on the user's existing state. |
| Voice and Telegram | Authenticated audio routes, format/size bounds, private-chat ownership, native attachments and recovery have local fixtures. No live bot or microphone round trip in this run. |

Native Anthropic, Gemini and Responses adapters are protocol-tested against local HTTP fixtures, not paid live-provider acceptance. Ollama and LM Studio still need a real local-model quality run. Windows service XML and Linux units are fixture-tested, not OS acceptance tests. No automatic public update feed, consumer installer or public release was activated.

The full external coding workflow needs acceptance with a compatible installed CLI and its account. A successful handshake is not evidence that a coding project completed. Recorded dictation and buffered speech are not realtime voice chat.

## Earlier local alpha acceptance

The following records describe the earlier run, not new checks performed for every platform addition.


This is a private source alpha, not a claim that every model, operating system or integration is production-ready.

### Local acceptance, 4 December 2026

| Area | Evidence and scope |
| --- | --- |
| Core runtime | 211 Python tests passed on macOS with the compiled native-helper rejection checks enabled. |
| Frontend checks | Markdown tables, character gaze boundaries, approval targets, dialog lifecycle and schedule-state regression checks. |
| Onboarding | Fresh isolated state, naming, character selection, live model introduction and entry into the persistent conversation. |
| Model | Bounded live Kimi K2.6 requests through Dot and an explicit connection test. |
| Files | Generated plant.md, inspected and approved the write, opened formatted Markdown and toggled source view. |
| Conversation | Threaded follow-up sent with Enter, reply displayed with its parent, reaction persisted after reload. |
| Images | Two live Commons results, inline display and next-image navigation. |
| Memory | Added and edited a test memory; inspected and cancelled the forget confirmation. Deletion and provenance are covered by fixtures. |
| Reminders | A real two-minute reminder delivered, then rescheduling, pause and resume were exercised. The final test reminder was left paused. |
| Browser | An isolated Chrome connection check and approved navigation to example.org returned the expected page title. |
| Native input | Cleared Calculator to zero, then completed 7 × 8 with four tool-driven clicks and screenshot results. Independently checked the actual display at 56. |
| Distribution | Built wheel and source archives, scanned both, installed the source package into a clean environment and started fresh unauthenticated onboarding with no API key configured. |
| Permissions | Native capability check reported screen capture and Accessibility available. No OS permission reset was performed. |
| Settings | General, Connections, Advanced, invalid command JSON, required connection fields and desktop/narrow layouts inspected. |

Regression checks distinguish a paused rescheduled reminder from an old completed occurrence. Delayed permission results cannot reopen a closed dialog or replace a newer one. A successful compilation alone is not counted as UI acceptance.

### Earlier limitations

- Telegram and Gmail: protocol, pairing, approvals and delivery recovery fixtures. Live account acceptance is still required.
- Ollama and LM Studio: adapter/protocol coverage, without a live local-model quality run on this Mac.
- Other compatible endpoints: no claim that every provider or model supports the same tools, images or context limits.
- Native computer use: macOS is primary. Other platforms, multi-display input and detached app popovers remain limited.
- Voice: no microphone, transcription or speech round-trip acceptance in this run.
- Adversarial security: no independent penetration test or complete prompt-injection defense.

Run the commands in [Contributing](../CONTRIBUTING.md) to reproduce automated checks. Integration tests require intentional authorization and suitable credentials. Keep screenshots, logs and private test state outside the repository unless sanitized specifically for sharing.
