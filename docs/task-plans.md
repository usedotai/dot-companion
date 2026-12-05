# Keep track of longer tasks

Companion can keep a small checklist with `plan_read` and `plan_write`. The plan belongs to one task. It survives conversation compaction and process restart without becoming another chat or granting extra access.

A plan contains up to 30 items. Each has a unique ID, a short description and a status: `pending`, `in_progress`, `done` or `cancelled`. Writes include the current revision, so stale updates are rejected. Unchanged writes preserve the revision.

Pending and in-progress items are included in the active task's context. Completed items remain available through `plan_read`, but are not injected as unfinished work. A child task has its own checklist and does not inherit authority from a parent's plan.

Plans track intent and progress. Marking an item done is not proof that its outcome was verified. Tool approvals and result checks still apply.
