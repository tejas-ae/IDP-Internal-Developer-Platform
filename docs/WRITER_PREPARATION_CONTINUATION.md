# Continue after an incomplete writer preparation

Design for local implementation and review. This is not an executable recovery capability, native plan or approval. The [connection optimization](WRITER_READ_CONNECTIONS.md) is verified; the original four-file bootstrap and failed Pod/Secret remain retained.

## Preserve the parent, initialize a new coordinator

The old directory contains both locks and both prepared fence journals. Its publisher has no steps, its runner has no policy dispatch, and its acquisition coordinator never completed. Keep every original byte and filename. Do not complete missing history in place or present a new process as the old authenticated session.

Use at most one canonical child directory for the original action:

```text
.local/cloud/writer-action-continuations/<original-binding-checksum>/
```

The location derives only from the original binding. Another review hash, nonce, source commit or clock cannot mint another location. A consumed/nonempty child cannot be reused for another create. A missing child history cannot be regenerated during reopen.

The new child must retain a creation-time preparation receipt binding the original action, four parent hashes and original parent location. New empty acquisition/message/probe records describe a genuinely new coordinator and actual new holder selection. They do not reconstruct credentials, rewrite old fence targets or infer a previous session from fingerprints.

## Required implementation boundaries

1. A concrete continuation object must hold both original parent locks throughout its use and recheck the exact parent inventory, hashes, catalog binding and directory/file identities. The existing read-only report is an observation, not this capability.
2. Initial child creation requires native confirmation of the original role/repository/state/association targets and absent writer fences, plus the frozen source proof that the parent stopped before a complete acquisition coordinator. Any added/progressed/unknown file, issued sample, uncertain write or changed target refuses.
3. `OriginalWriterOperator` must accept only that concrete object for the derived child path. Its usual path and default refusal behavior remain strict. Child initialization uses genuinely fresh selections, new holder pins and ordinary guarded constructors. The receipt becomes part of the child's exact inventory. Reopen validates original complete child history and never restores held credentials.
4. The holder-replacement and recovered-delivery gates currently require an empty original operator directory. They may accept this reviewed parent only through the same concrete continuation object. Creation gates require an absent/empty child; ongoing read/ownership guards must continue to work after legitimate child progress. Existing callers receive no exception by default.
5. Reopening an acknowledged continuation must distinguish validation of existing child-owned policy history from permission to create another coordinator, holder or job. A read path must not become a create fallback or a way to evade a consumed child.

Test busy/replaced locks, changed parent hashes and authority, foreign/missing/extra child receipt fields, changed scope, nonempty/unknown child history, partial writes, process failure and repeated creation. Exercise complete pooled selection/assembly/authentication against the original clocks. Verify the parent bytes stay identical through success and every failure.

## Native execution remains separate

Another real attempt also needs fresh native captures of the current Failed Pod and immutable Secret, exact conditional helper replacement, a separately observed same-image successor, retained failed grants/jobs, verified source adoption, two new cache request tokens and a fresh publisher delivery. Keep the same original SQL action and admit no proof automatically. Prepare those exact effects only after the continuation implementation and full hosted checks pass; request approval for that concrete scope then.

No parent file, resource or Secret may be removed under this design alone. No helper replacement, additional job, cache rollout, deny policy, proof admission, application removal or shared teardown is approved here.
