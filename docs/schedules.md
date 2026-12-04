# Set a reminder or schedule work

Try “Remind me to stretch in two minutes.” A simple text reminder delivers without a new model call. Scheduled agent work, such as a recurring research task, requires approval and uses model credits when it runs.

Open the companion profile → Scheduled to edit timing or instructions, pause, resume, run once and inspect history. Companion must be running. It does not install a daemon or wake your computer.

After a restart, overdue occurrences run on the next scheduler pass. Missed repeated ticks coalesce to one occurrence. Claiming an occurrence, recording its run and advancing the due time are transactional. An interrupted running task is paused for review, not blindly restarted.

History separates execution from channel delivery. A task may finish while Telegram delivery fails or remains unconfirmed. Retry only confirmed delivery failures in Connections. This never reruns the original task. Reminder delivery in the local conversation does not wait for another task's approval.
