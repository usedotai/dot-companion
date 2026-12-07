# Verification

The first public source alpha targets macOS. Automated checks and live acceptance are separate: a passing protocol fixture does not establish provider quality or production reliability.

## One-command setup, 7 December 2026

An isolated Apple Silicon Mac install downloaded and verified uv, provisioned its own Python 3.13 and installed the locked Companion runtime. The installed server returned fresh onboarding with no credentials or model calls. Chrome checks exercised the welcome, all twenty characters, naming, provider form and narrow layout. The automated Windows x64 runner installed through Windows PowerShell, started the installed app and verified fresh onboarding. This is native Windows installation/runtime coverage, not Windows desktop-control acceptance or a physical Windows UI test.

The Python suite ran 460 tests successfully with 10 native-helper skips. All eleven frontend fixtures and JavaScript syntax checks passed. Focused checks cover corrupt bootstrap downloads, failed upgrades preserving the previous launcher, repeated release installation, rollback identity, concurrent installer rejection and same-instance proof before reopening. The owner's new Mac remains the next real-user acceptance step.

## Interface polish, 6 December 2026

Compared the local reference profile, customization, menus and replies with Companion. Checked the updated profile at 1200 × 850 and 390 × 844, nested customization cancel, browser settings navigation, keyboard focus, Escape and backdrop dismissal. Closing the narrow profile preserves an open reply. The eleven frontend fixture files and JavaScript syntax checks passed. This UI update does not claim new live model, voice, Telegram or computer-control acceptance.

## Release candidate, 5 December 2026

| Check | Result |
| --- | --- |
| Python | 452 tests passed on macOS with the compiled native rejection fixture enabled. |
| Frontend | All 11 Node fixture files passed. All shipped JavaScript passed syntax checks. |
| Browser | Real Chrome fixtures exercised element references, redirects, tabs, human handoff and cancellation. |
| Live model | Dot/Kimi created a weekday reminder with the correct timezone and saved a reusable workflow after its instructions were reviewed and approved. |
| UI | Provider form, saved connections, reported usage and calendar editing inspected. Calendar, Usage, Connections and Advanced fit a verified 390 × 844 viewport without horizontal overflow. |
| Installation | A clean versioned install from the source archive installed locked dependencies and passed its read-only diagnostics. Fresh naming, character selection, model discovery and a live introduction completed. The README plant.md task was approved, saved and inspected in the output panel. |
| Packaging | Wheel and source archive scans passed, including credential patterns, personal paths, required native source, notices and twenty original character assets. |

Earlier dated acceptance remains in [verification history](verification-history.md).

## Scope and limits

- Dot/Kimi has bounded live acceptance. Anthropic, Gemini, Responses-compatible endpoints and Ollama have local protocol tests; fresh paid-provider or local-model quality acceptance is not claimed for those adapters.
- Telegram media, albums, edited messages, paginated replies, approval retirement and ambiguous delivery are covered by fixtures. This release has no fresh phone-to-bot acceptance run for every new path.
- Browser tests use real Chrome against local fixtures, including redirects, stale observations, tabs, cancellation and human handoff. Upload/download management, dialog controls and iframe targeting are not included.
- Native computer control is macOS-first. Fresh screenshot and target guards have native fixtures. Prior Calculator acceptance is dated in the history; it is not a new live run for every release.
- Gmail, live microphone and speech playback, external coding projects, Windows and Linux remain separately qualified. No independent penetration test has been performed.
- Daily and weekly schedules are supported while Companion is running and the computer is awake. There is no cloud scheduler or wake-from-sleep service.
- Process sessions do not survive restart. Do not daemonize children. Reported token counters are diagnostics, not billing estimates.

See the [roadmap](../ROADMAP.md) for the next work and [security model](../SECURITY.md) for trust boundaries. Run the commands in [Contributing](../CONTRIBUTING.md) to reproduce checks. Keep private test state and credentials out of issues and pull requests.
