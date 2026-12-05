# Connect Telegram

1. Create a dedicated bot with Telegram's verified BotFather using `/newbot`.
2. Save its token in Companion → Settings → Connections → Telegram. Never post the token in a conversation or issue.
3. Send the displayed `/start` pairing command in a private chat with your bot before it expires.
4. Run Telegram connection → Test. Keep Companion running on your computer.

Only the paired private chat and user can submit work or resolve its approvals. Tap Menu on a reply to browse projects, models, tasks and connections. The panel updates in place. Model choices are paged; project creation asks for a name. Commands remain available through `/help`, but ordinary use does not require memorizing them. A paired channel does not bypass Companion's approval authority.

## Have a conversation

Send your task normally. While the model writes, one reply updates in place, then becomes the final answer. Telegram edits are paced to avoid rate limits. Short answers may finish before a preview appears. Providers that buffer their output still return a single completed reply; Companion does not simulate token streaming.

Reply normally to answer a pending question. Send a correction while a task runs to steer it at the next safe action boundary. Tool steps do not create a stream of command messages. Approvals still show the action you are authorizing, and the typing indicator stops while approval is needed.

Approvals show concise action details and inline choices. Resolved controls are retired. Short code stays formatted in the reply; long code and large replies become Markdown documents. Supported saved images and files use native attachments, bounded to 10 MB per upload. Details too large to approve safely require review in Companion.

## If delivery fails

Execution and delivery are separate. A completed task can have a failed Telegram delivery.

Companion writes a per-destination receipt before sending. A confirmed rejection appears as Not delivered and can be retried from Connections. A timeout, disconnect or crash after sending starts is Delivery unconfirmed. Check Telegram before requesting a new message. It is not automatically replayed because Telegram may already have accepted it.

This policy avoids blind duplicate delivery, not all lost messages. The first streamed message also has a durable identity: an uncertain initial send is not replayed, while an edit to a known message can be retried safely. Interactive navigation and pairing replies are not a durable queue. Screenshot delivery and incremental reply edits have been checked against the real Telegram Bot API on macOS. Pairing edge cases, transport failures and voice delivery also have fixture tests. Test your own bot before relying on remote control.

## Use your computer

Choose Computer in the menu or send `/computer`. If macOS access is ready, choose Connect computer. Otherwise, finish Screen Recording and Accessibility setup on the Mac and check again. Pairing Telegram alone does not enable computer access.

Then ask for a task, for example: “Show me the Calculator window.” Companion uses the same computer tool as the local conversation. When disconnected, it should explain setup instead of claiming screen capture is unsupported.

Computer actions offer Allow once or Decline. Eligible app actions also offer Allow for this task, which applies only to the named app and expires when that task ends. Screenshot sharing requires a separate approval because it sends an image to this Telegram chat. Routine visual observations are not automatically sent to Telegram. App-targeted captures remain restricted to that app's window, including one-time approvals.

The built-in computer executor currently requires macOS and local permission grants. Companion must stay running and the Mac must be available. A connection does not bypass a locked screen or system authentication. Telegram groups, forum topics and arbitrary remote devices are not supported by this private-chat integration.

## Voice messages

Configure a compatible speech provider in Companion's Voice connection. Send a voice message in your paired private chat to submit a spoken task. Messages must be shorter than two minutes and 20 MB. Only the paired user can trigger a download or transcription. Replayed updates reuse accepted work rather than submitting it twice.

Choose Voice in the menu to hear short replies as MP3 audio or return to text. `/voice on` and `/voice off` remain available. Spoken replies wait for the final text. Code and long replies stay documents. Normal text replies include a Menu button so you can switch tasks or models without sending `/menu` again.

Voice is optional and may use provider credits. See [Voice](voice.md) for supported endpoint formats, privacy boundaries and current limitations.
