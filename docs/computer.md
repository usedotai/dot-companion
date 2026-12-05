# Let Dot use your Mac

1. Install Apple's command-line developer tools if needed: `xcode-select --install`.
2. Open the companion profile → This computer.
3. Check Screen Recording and Accessibility. Use Allow to open the corresponding macOS settings.
4. Return to Companion. If macOS requests it, quit and reopen the permission-owning process.
5. Choose Connect after the capability check succeeds.

The source install compiles Dot's own Swift helper into its private state directory. There is no dependency on another assistant's installed app. Keep this directory stable. Rebuilding an ad-hoc-signed helper can require new OS approval.

The check distinguishes access not requested, denied, stale and restart required where macOS exposes enough information. It attempts a tiny screen capture and checks input permission, rather than trusting a saved checkbox. macOS does not expose a complete historical denial reason, so ambiguous cases remain Needs attention. Returning from Settings refreshes an open setup dialog. No permission is reset automatically.

For a bounded first task, ask: “Open Calculator and calculate 7 × 8.” Review the app approval. Allow once authorizes that action; Allow for this task authorizes this task inside that app's verified running process. It expires on completion, cancellation, disconnect or server restart. Another app needs another approval.

Screenshots enter model context. Each native input requires a fresh, single-use observation for the task and app. Capture failure never substitutes an older image. A failed capture after input does not justify repeating that input.

App-scoped input runs through a persistent helper over private anonymous pipes. Capture selects the app's focused or main window and records its identity and geometry. Dot renders a separate coral pointer and sends window-targeted events to the approved process. It does not move your normal pointer for these scoped mouse actions. A changed window or intervening keyboard, click or scroll requires a new observation. Cancellation closes the helper without replaying an uncertain action.

Limits: macOS 14 or newer, main display, one captured app window at a time, foreground activation and no OS sandbox. Separate popovers may require a new observation. This is not a guarantee of background control for every app. App-window mouse coordinates use an optional macOS WindowServer entry point; if unavailable, input fails rather than falling back to global clicks. Explicit unscoped actions and the other-platform adapter still use the system pointer. Move the pointer to a screen corner to stop input. No permission bypass or permanent-grant guarantee is provided.

Other platforms have an optional basic adapter, but it is not equivalent to the tested macOS helper. See [Troubleshooting](troubleshooting.md).
