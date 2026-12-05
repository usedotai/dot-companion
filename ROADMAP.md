# Where Dot Companion goes next

The first release establishes the foundation: one persistent conversation, local tools, provider choice and control from Telegram. The longer-term goal is an assistant that can carry useful work across your apps, devices and existing agents while keeping permissions and memory understandable.

This is a direction, not a shipping-date promise.

## In the first public alpha

- Persistent conversations, replies, original-history search and context compaction.
- Screenshots and app-scoped native input on macOS, with task approvals.
- An isolated browser with fresh element references, owned tabs, local-origin grants and human handoff.
- Telegram streaming replies, inline approvals, photos, bounded text documents, albums and message edits.
- Timezone-aware daily and weekly schedules, overdue policies and per-job failure cooldowns.
- Approved reusable skills, readiness checks, resource manifests and persistent task plans.
- Read-before-write guards, exact text patches, single-version task undo and bounded command sessions.
- Saved provider connections, native Ollama metadata caching, advertised reasoning choices and reported usage.

## Next reliability milestones

**Browser completion.** File upload/download, dialog handling, iframe targets and richer console/network inspection. Current local-origin and DNS checks remain defense in depth, not a network sandbox.

**Deeper personal knowledge.** Evaluate semantic retrieval against the existing lexical memory search before adding embeddings. Add explicitly selected notes folders with incremental indexing and traceable file/chunk provenance. External memory providers remain optional future work.

**Broader schedules.** Monthly/calendar expressions and provider-wide backoff. Current recurrence supports daily and weekly rules; cooldowns are per job.

**Voice.** Streaming synthesis, interruption and additional native speech protocols. Current recording/transcription and speech playback are buffered, not realtime conversation.

**Agent interoperability.** Richer child progress and resumable batch delegation, more tested coding clients and a separately designed MCP client. The current stdio bridge exports Companion tools; it does not install arbitrary external servers.

**Distribution.** Signed consumer builds and platform acceptance beyond macOS. Source installation is available now. Other operating systems do not yet have equivalent native-control acceptance.

## Extensions we will evaluate

Additional messaging channels, remote execution nodes, connector catalogs, media generation, project code intelligence and migration tools should earn their place through working user scenarios. They are not included merely because another project has a directory for them.

Contribute a concrete workflow, a reproducible failure or a small tested improvement. See [Contributing](CONTRIBUTING.md) and [verification](docs/verification.md) for what has actually been exercised.
