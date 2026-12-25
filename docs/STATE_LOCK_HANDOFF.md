# Hand the Terraform lock to one removal run

The [writer check](WRITER_CHECK.md) holds the service's Terraform lock while it proves that both writers are blocked. Terraform needs that same lock object to destroy the service. If the check simply let go, another run could take the lock first. If it never let go, the service could not be removed.

It handed over a real lock for the first time on December 25, 2026, in the [first live removal](SERVICE_REMOVAL.md#the-first-live-removal). The run that had claimed it was killed and started again, and it got the same claim back. The tests use a real PostgreSQL catalog, real processes and a simulated S3 lock.

## Order

1. The lock is held and the catalog has admitted the proof that both writers are blocked.
2. The removal run saves a new random id, then claims the lock with it. The claim is the last entry in the lock's own journal: `prepared`, `intent`, `dispatched`, `held`, `claimed`.
3. From now on the catalog accepts Terraform launches for this service only with that id, only as a destroy, and only for the step that is due.
4. Right before the service's own state is destroyed, the run deletes the reserved lock object. Terraform then locks the state for itself, as it always does.

Between step 4 and Terraform's own lock, the lock object does not exist. Nothing can use that moment: AWS refuses both writers, and the catalog refuses every launch without the id. Native locking is never switched off and no lock is ever forced open.

## Which launch is accepted

| Step that is due | Terraform root |
| --- | --- |
| `route_removed` | `routing` |
| `registry_removed` | `service` |
| `identities_removed` | `publisher`, then `identity` |
| Any other step, or none | None |

## What can go wrong

| Situation | Result |
| --- | --- |
| Two removal runs claim at once | One gets the lock. The other is refused with `STATE_HANDOFF_ALREADY_CLAIMED` |
| The reply to a claim is lost | Asking again with the same id returns the same claim |
| The writers are not proven blocked, or the lock is not held | `STATE_HANDOFF_WRITERS_NOT_BLOCKED`, `STATE_HANDOFF_LOCK_NOT_HELD` |
| The lock object is not exactly the reserved one | `state_handoff_lock_replaced`. It is left alone |
| The reply to the delete is lost | The next read shows whether it arrived. Sending it again is safe, because the request names the exact contents and they hold a random id |
| Terraform fails | The same removal may plan again. Nobody else may |
| The operator's process stops while Terraform runs | See below |

## Continue after an interruption

Terraform keeps running when the operator's process stops. Starting a second one would be wrong, and a process id is not proof that the first has ended, because ids are reused.

So the launcher takes a file lock and Terraform inherits it, together with the provider programs that Terraform starts. The kernel drops the lock when the last of them ends, also after a crash or a restart of the machine. While it is held, the removal refuses to continue with `original_operator_writer_is_still_running`. Once it is free, the launch is closed with its real result if one was saved, and as `abandoned` if not. The next plan then starts from whatever Terraform left in its state.

One case still needs a person. If Terraform itself is killed, its own lock object can stay behind in S3. Every later plan then stops at that lock. Find out which run left it before deciding anything.

## Code

[Migration](../migrations/versions/catalog_state_handoffs.py) · [Claim, release and recovery](../src/platform_core/state_handoff.py) · [Launcher](../src/platform_core/operator_terraform.py) · [Database tests](../tests/test_state_handoff_catalog.py) · [Lock tests](../tests/test_state_handoff.py)
