# Troubleshooting

Start with read-only diagnostics:

```sh
.venv/bin/dot-companion doctor
.venv/bin/dot-companion doctor --home /path/to/private-state --json
```

Doctor does not call a model, request permissions, repair files or create missing state. It reports configuration presence, file permissions, database checkpoint readability and prerequisites. It cannot prove live connectivity or screen access. Test those intentionally in the app.

| Symptom | Next step |
| --- | --- |
| Unauthorized local page | Open the private launch URL for this home and port. |
| Key saved but no response | Run Connections → Model → Test. Check the specific error. |
| Browser unavailable | Install the browser extra and Google Chrome, then Test. |
| Screen access appears enabled but fails | Return to This computer; refresh the check. Follow macOS's restart request. |
| Repeated tool call stopped | Review Activity and send a new instruction. Repeated observation is exempt. |
| Telegram delivery unconfirmed | Check the chat before requesting a new message. |
| Scheduled task did not run | Keep the local server awake and running; inspect Scheduled history. |
| Task paused after restart | Review any uncertain effects before resuming. |

Migration creates a private SQLite backup before upgrading an existing schema. Keep the entire private state directory safe before changing versions. Do not restore an older database while a server is running. A database with a newer schema is refused instead of being silently downgraded.

When reporting a problem, include OS, Python and Companion versions, a redacted doctor report, the steps and the exact visible error. Do not upload config.json, launch-url.txt, browser profiles, database files or unreviewed logs.
