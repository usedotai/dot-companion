# Connect Telegram

1. Create a dedicated bot with Telegram's verified BotFather using `/newbot`.
2. Save its token in Companion → Settings → Connections → Telegram. Never post the token in a conversation or issue.
3. Send the displayed `/start` pairing command in a private chat with your bot before it expires.
4. Choose Telegram → Test. Keep Companion running on your computer.

Only the paired private chat and user can submit work or resolve its approvals. Tap Menu on a reply to browse projects, models, tasks and connections. The panel updates in place. Model choices are paged; project creation asks for a name. Commands remain available through `/help`, but ordinary use does not require memorizing them. A paired channel does not bypass Companion's approval authority.

## Have a conversation

Send your task normally. While the model writes, one reply updates in place, then becomes the final answer. Telegram edits are paced to avoid rate limits. Short answers may finish before a preview appears. Providers that buffer their output still return a single completed reply; Companion does not simulate token streaming.

Before a task starts, short text messages sent together become one turn. Companion waits for a 0.7-second pause, up to three seconds, and saves accepted messages before acknowledging their updates. A restart preserves the batch and its original project and model. Commands, quoted replies, answers to questions and corrections to active work bypass collection. Each chat can hold 20 buffered messages; a full queue rejects new input explicitly.

Reply normally to answer a pending question. Send a correction while a task runs to steer it at the next safe action boundary. Tool steps do not create a stream of command messages. Approvals still show the action you are authorizing, and the typing indicator stops while approval is needed.

Approvals show concise action details and inline choices. Resolved controls are retired. Short code stays formatted in the reply. Long prose uses Previous and Next buttons in the same message; long code stays in a Markdown attachment. Supported saved images and files use native attachments, bounded to 10 MB per upload. Details too large to approve safely require review in Companion.

Send `stop` as a standalone message to cancel active and queued work in the current project. Quoted replies retain their original message context; replying to an older answer does not answer an unrelated pending question.

Supported reactions on a known Companion answer sync back to the local conversation. Companion can acknowledge a message with a native reaction when its Telegram message identity is known. Unsupported reactions use a short emoji reply. An uncertain reaction request is not repeated as another message.

Send PNG, JPEG or WebP images, or UTF-8 text documents such as Markdown, CSV, JSON and source files. Each attachment is limited to 10 MB; text documents are limited to 100 KB. Albums collect up to 10 attachments and 20 MB into one task, with a 1.2-second quiet window and a five-second maximum hold. Accepted albums keep their original project and model across restarts. Downloads use Telegram's authenticated file endpoint, reject redirects and unsafe paths, and are saved privately on your computer. Image understanding requires a vision-capable model. Telegram and your selected model provider receive the content you send through this channel.

PDF and Office documents, videos, stickers, locations and contacts are not supported by this intake path yet. Unsupported content produces a clear error. Voice messages use the separate transcription path described below.

Editing a text message during collection updates that pending turn. A queued task receives the correction when it starts; an active task receives it at the next safe boundary. Completed actions are never automatically rerun because a message was edited. Send a new message for another run. Edits cannot execute slash commands, change another user's work or move a task to another project. Attachment replacements and caption edits should be sent as new messages. These intake, edit and pagination additions have fixture coverage; test them with your own bot before relying on them.

## If delivery fails

Execution and delivery are separate. A completed task can have a failed Telegram delivery.

Companion writes a per-destination receipt before sending. A confirmed rejection appears as Not delivered and can be retried from Connections. A timeout, disconnect or crash after sending starts is Delivery unconfirmed. Check Telegram before requesting a new message. It is not automatically replayed because Telegram may already have accepted it.

Choose Review in Connections to see the message excerpt and time. If it arrived, select It arrived to resolve the warning without sending again. This records your confirmation, not a delivery acknowledgment from Telegram. Keep unconfirmed leaves the receipt unchanged.

This policy avoids blind duplicate delivery, not all lost messages. The first streamed message also has a durable identity: an uncertain initial send is not replayed, while an edit to a known message can be retried safely. Interactive navigation and pairing replies are not a durable queue. Screenshot delivery and incremental reply edits have been checked against the real Telegram Bot API on macOS. Pairing edge cases, transport failures and voice delivery also have fixture tests. Test your own bot before relying on remote control.

## Use your computer

Choose Computer in the menu or send `/computer`. If macOS access is ready, choose Connect computer. Otherwise, finish Screen Recording and Accessibility setup on the Mac and check again. Pairing Telegram alone does not enable computer access.

Then ask for a task, for example: “Show me the Calculator window.” Companion uses the same computer tool as the local conversation. When disconnected, it should explain setup instead of claiming screen capture is unsupported.

Computer actions offer Allow once or Decline. Eligible app actions also offer Allow for this task, which applies only to the named app and expires when that task ends. Screenshot sharing requires a separate approval because it sends an image to this Telegram chat. Routine visual observations are not automatically sent to Telegram. App-targeted captures remain restricted to that app's window, including one-time approvals.

The built-in computer executor currently requires macOS and local permission grants. Companion must stay running and the Mac must be available. A connection does not bypass a locked screen or system authentication. Telegram groups, forum topics and arbitrary remote devices are not supported by this private-chat integration.

## Voice messages

Configure a compatible speech provider in Companion's Voice connection. Send a voice message in your paired private chat to submit a spoken task. Messages must be shorter than two minutes and 20 MB. Only the paired user can trigger a download or transcription. Replayed updates reuse accepted work rather than submitting it twice.

Choose Voice in the menu to hear short replies as MP3 audio or return to text. `/voice on` and `/voice off` remain available. Spoken replies wait for the final text. Code stays in documents; long text uses message pages. Normal text replies include a Menu button so you can switch tasks or models without sending `/menu` again.

Voice is optional and may use provider credits. See [Voice](voice.md) for supported endpoint formats, privacy boundaries and current limitations.

## Change bots

Changing the bot token disconnects the old pairing and resets transport cursors and controls. Pair your account again with the new bot. Conversations remain, and old delivery records are archived locally; old message IDs cannot approve actions on the replacement bot. Changes wait until current message handling finishes.
