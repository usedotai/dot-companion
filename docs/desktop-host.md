# Desktop host integration

The optional Desktop host embeds Companion's persistent conversation inside Dot Desktop. Standalone Companion remains available without Desktop.

`python -m companion.desktop_entry` is a private host entry point, not a public network service. It receives a bounded bootstrap through standard input, starts on an ephemeral loopback port, and reports connection details through standard output. Closing the input pipe ends the child. Do not write bootstrap secrets to logs or command-line arguments.

When attached, `harness` sends coding work to Desktop's existing project agent. Desktop remains the approval authority for its own commands and changes. Companion's task approval is still required before handing off work. A task chip links to the real native chat instead of duplicating its progress as a message transcript.

The database migration adds durable host jobs while preserving original history. Continuation IDs belong to one Companion room. Jobs are claimed once, steering is receipted, and interrupted work is never replayed automatically. A review result is distinct from confirmed completion.

The host API requires the application bearer token and `X-Dot-Desktop`. Polling returns bounded job metadata rather than complete results. Output retrieval requires the same authorization and confines reads to owned artifacts. HTML responses use a sandboxed opaque origin, no network access, no forms and no embedded app bridge.

The inherited Desktop API key stays in memory. Persisted configuration omits it. This does not change the documented secret-storage behavior of keys entered directly into standalone Companion.

The Desktop host is packaged separately from standalone Companion. The standalone coding-agent adapters described in [Coding agents](coding-agents.md) remain separate. Desktop-specific live results and private test artifacts are retained by the owning task, not distributed in this repository.

## Collections in the Desktop host

The host can navigate to Scheduled tasks, Artifacts and Projects without creating another Companion conversation. Navigation waits for initialization and ignores stale asynchronous selections.

`GET /api/library` returns a read-only catalog of saved outputs, image metadata and assistant links. It requires the existing API authentication and origin checks. Image thumbnails use the local image endpoint; remote retrieval details and filesystem paths remain private. Items retain their source room, task or message relationship.

Desktop supplies a second catalog for its own saved project chats and artifacts. Opaque native IDs are resolved by Desktop at action time. The web view cannot request an arbitrary filesystem path. Standalone Companion keeps its existing navigation and does not require this native catalog.

Schedules reuse the existing database and scheduler. Editing and running a reminder preserves its reminder type. Local execution still requires the app to be open. No remote scheduler, new credential or public service is introduced by these sections.

The scheduled landing remains accessible when schedules exist. Its examples populate the editable schedule form. Images use a measured masonry layout that observes container and image sizes and disconnects its observers when navigation leaves the collection. Local images reuse the full image viewer. Project rows expand into their saved chats; opening one returns to Desktop's existing conversation rather than creating a duplicate.

## Customize surfaces, 10 December 2026

Desktop can open `connectors` and `skills` in the embedded client. `customizeSelected` keeps the native rail and web navigation in sync. `chooseSkillFolder` uses the native folder picker. `useSkill` resolves an authenticated skill ID and inserts its bounded instructions into the coding draft without sending it.

`GET /api/skills` and `GET /api/skills/{id}` retain API authentication and origin checks. The detail endpoint rejects content changed after the catalog was loaded. The public catalog omits local filesystem paths.

The Telegram pairing endpoint validates `getMe` before issuing a short-lived link. It returns the bot name, link, expiration and fallback command, never the token. Connection state includes a pairing timestamp so an existing channel cannot falsely complete a new pairing screen. Gmail exposes only a configured flag and successful authorization time in addition to its existing public state. Late responses leave closed or replaced setup dialogs alone.

The directory and setup screens use Dot-authored components and original artwork. The installed reference app was inspected for layout, type scale, prompt cards and staged connection patterns. Its proprietary client scripts remain private research evidence, outside this distribution.

## Packaged computer helper

Desktop bundles `native_bin/DotCompanionHelper` with a digest of its matching native sources. The runtime verifies that stamp and executable before using it. An incomplete packaged helper produces a reinstall error instead of invoking a compiler on the user's Mac. Standalone source installations continue to build the helper with the documented Apple toolchain. Desktop retains its signing and update authority.

Subscription credentials inherited from Desktop remain process-local. Only the fixed Dot subscription endpoint receives them. A custom provider configuration never receives the Desktop entitlement.
