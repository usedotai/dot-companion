# Set a reminder or schedule work

Try “Remind me to stretch in two minutes.” A simple text reminder delivers without a new model call. Scheduled agent work, such as a recurring research task, requires approval and uses model credits when it runs.

Open the companion profile → Scheduled to edit timing or instructions, pause, resume, run once and inspect history. Companion must be running. Creating a schedule does not install a background service or wake your computer. You can explicitly enable the optional [user login service](install.md#keep-it-running).

After a restart, overdue occurrences run on the next scheduler pass. Missed repeated ticks coalesce to one occurrence. Claiming an occurrence, recording its run and advancing the due time are transactional. An interrupted running task is paused for review, not blindly restarted.

Calendar schedules support daily or weekly local times with an IANA timezone, such as `Europe/Warsaw`. Ask “Every Monday at 09:00 Warsaw time, remind me to review my week.” Fixed-second intervals remain available. Full cron syntax and monthly rules are not supported.

For daylight-saving changes, a nonexistent local time is skipped. A repeated local time runs once, at its first occurrence. Weekly rules use Monday as weekday 0 and Sunday as 6. The chosen timezone is stored with the schedule.

Catch-up is explicit. `run_once` coalesces missed occurrences into one run, preserving the existing default. `skip` drops an occurrence outside its grace window and advances to the next future occurrence. The default grace is five minutes and can be set from zero to one day. A skipped one-time schedule is disabled.

A schedule will not start another occurrence while its previous run is queued, active, awaiting approval or paused. Consecutive failed runs add a cooldown of one minute, doubling up to one hour. This delays later occurrences; it does not replay the failed action. The cooldown belongs to the individual schedule, not the whole model provider.

History separates execution from channel delivery. A task may finish while Telegram delivery fails or remains unconfirmed. Retry only confirmed delivery failures in Connections. This never reruns the original task. Reminder delivery in the local conversation does not wait for another task's approval.
