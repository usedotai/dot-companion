# Connect Telegram

1. Create a dedicated bot with Telegram's verified BotFather using `/newbot`.
2. Save its token in Companion → Settings → Connections → Telegram. Never post the token in a conversation or issue.
3. Send the displayed `/start` pairing command in a private chat with your bot before it expires.
4. Run Telegram connection → Test. Keep Companion running on your computer.

Only the paired private chat and user can submit work or resolve its approvals. Use `/help` for current command syntax. `/menu`, `/projects`, `/models`, `/tasks`, `/steer`, `/cancel`, `/answer`, `/compact` and `/memory` expose the existing runtime. A paired channel does not bypass Companion's approval authority.

Approvals show concise action details and inline choices. Resolved controls are retired. Large code replies become Markdown documents; supported saved images and files use native attachments, bounded to 10 MB per upload. Details too large to approve safely require review in Companion.

## If delivery fails

Execution and delivery are separate. A completed task can have a failed Telegram delivery.

Companion writes a per-destination receipt before sending. A confirmed rejection appears as Not delivered and can be retried from Connections. A timeout, disconnect or crash after sending starts is Delivery unconfirmed. Check Telegram before requesting a new message. It is not automatically replayed because Telegram may already have accepted it.

This policy avoids blind duplicate delivery, not all lost messages. Interactive command acknowledgments and pairing replies are not a durable queue. This alpha's delivery and pairing tests use fixtures; test your own bot before relying on remote control.
