# Files and command sessions

Ask for a small change, review the approval, then inspect the result.

## File changes

Existing text files must be read in the current task before a write. Dot checks the recorded content hash again when applying the approved change. A human edit made while approval was pending stops the write.

`patch_file` replaces one exact, unique text match. `undo_file` restores the previous text version saved by a successful write in the same task. Undo also checks for intervening edits. It is not a project-wide snapshot or Git rollback. New-file creation has no automatic delete-undo.

These tools accept UTF-8 text up to 100 KB. They reject binary documents and media. Checkpoints remain in local state with the task history. File guards reduce accidental overwrites; they are not an adversarial filesystem sandbox.

## Longer commands

`process` starts an approved command and returns a conversation-owned handle. Dot can read bounded output pages, check status, send approved input or stop it. A handle cannot address another conversation's process or adopt an existing PID.

- Four running sessions at most.
- Five-minute default lifetime, configurable up to thirty minutes.
- One MiB output ring buffer, sixteen KB per read. Dropped output is explicit.
- Cancellation stops that task's running command sessions. Shutdown closes owned sessions.
- Handles do not survive restart. Do not daemonize commands or use this as a service manager.

Background sessions run on the host. They are unavailable when Docker isolation is selected; Dot does not silently bypass that choice. Ordinary `run_command` still supports Docker. Host commands have the current OS user's access.

See [task plans](task-plans.md), [isolation](isolation.md) and [security](../SECURITY.md).
