# Manage memory and context

Ask Dot to remember a preference, review its approval, or edit memories in Memory settings. Saved entries retain their source and revision. Retrieval ranks relevant entries before filling the model context; a small recent-memory fallback handles prompts without matches.

Forget removes an entry from active memory and its search index. A tombstone prevents old tasks from silently recreating the same key. Restore it explicitly in Memory settings if wanted. Audit rows retain provenance metadata, not the forgotten value.

Forgetting a memory does not delete the original conversation, backups or provider records. Old messages can still contain that information. This is not a promise of account-wide erasure.

Compaction creates a summary and advances the working context boundary. It retains original history, reply relationships and valid tool-call/result pairs. Pending work stays visible in the working context. Context limits use model metadata where available and a conservative fallback otherwise. Summaries can be wrong; original history remains available for review.
