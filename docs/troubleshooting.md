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

Private-state diagnostics inspect metadata for the state directory, configuration, database, backups, captures and isolated browser profile. The scan is bounded to 2,000 entries and does not follow symbolic links. JSON output reports categories and counts without exposing private filenames or file contents. Group/other permission bits are a warning to inspect, not proof another person can reach the files: restrictive parent directories also matter. Windows ACLs and adversarial filesystem races are not certified by this check.

If a file replacement reports that the file changed, read it again before proposing the next edit. Existing text files require a read in the same task. The write guard checks the current content against that read, preserves file mode, and replaces the file atomically. New files are published without overwriting a concurrent creation. This protects ordinary concurrent edits; it is not a filesystem sandbox or a guarantee against a malicious writer racing the final check. Use format-aware tools for binary documents and databases.
