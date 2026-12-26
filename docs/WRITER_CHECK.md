# Check that both writers are blocked

Before a service is removed, nothing else may still write to it. Two identities can: the runner that applies its Terraform state and the GitHub publisher that pushes its images. Reading a deny policy back shows the document, not its effect, and IAM changes reach AWS services gradually. So each writer tests its own block, with its own session.

It ran against AWS for the first time on December 25, 2026, and [both writers were refused](#the-first-live-check). The tests simulate a complete run.

## One check, in order

1. The operator holds the service's native Terraform lock object.
2. A runner Job opens one session with the service's own identity and shows that its write requests are allowed.
3. The `writer-check.yml` run opens one publisher session and completes a small push.
4. The operator installs three deny policies: publisher role, repository and runner role.
5. The same two sessions repeat their requests until AWS refuses every one, three rounds in a row.
6. Each writer opens a new session, which must be refused from its first request.
7. The operator compares the registry with the admitted builds, reads the lock again, and reads the publication runs, runner Jobs, Git branch, Argo CD Application and all three policies once more.

Keeping one session across the change matters. A session opened before the block stays valid for up to an hour, so refusing only new sessions would leave the old ones able to write.

## The first live check

`test-service`, December 25, 2026, times in UTC.

| Writer | Could write | Running session refused | New session refused |
| --- | --- | --- | --- |
| Runner, two requests | 19:30:19 | 19:32:21 | 19:33:00 |
| Publisher, four requests | 19:30:48 | 19:31:36 | 19:31:53 |

Every request was allowed before the block and refused after it, three rounds in a row. So AWS does check the permission before it looks for the collision, which the check relies on. [Report](../evidence/aws-install/portal-deletion-check.json)

## Requests that change nothing

| Writer | Request | Why it is harmless | Answer while still allowed |
| --- | --- | --- | --- |
| Runner | Write the Terraform lock object | The operator already holds it, and the request requires that it does not exist | `PreconditionFailed` |
| Runner | Create the service's repository | It already exists | `RepositoryAlreadyExistsException` |
| Publisher | Start, fill and finish an upload, then name an image | One real push adds an unused 5 MiB layer and one `writer-check-<run>` tag. Waiting only repeats the finished request | `ImageAlreadyExistsException` |

These answers rely on AWS checking permission before it looks for the collision. If that ever changes, the check never sees a refusal and stops without a proof. The extra tag and layer stay until the repository is removed, and the final comparison expects that tag.

## When it stops

Every stop keeps the lock, the policies, the Jobs and the saved records. Running the check again continues from them. After a complete check, [one removal run takes over the lock](STATE_LOCK_HANDOFF.md). The operator starts both with [`service_removal.py block`](SERVICE_REMOVAL.md).

| Reason | Meaning |
| --- | --- |
| `sessions_are_too_old_to_block` | Too little of the sessions' time is left. No policy was installed. Use a new attempt number |
| `not_refused_in_time`, `new_session_is_still_allowed` | A block does not work. Do not remove anything |
| `state_lock_is_unresolved`, `dispatch_is_unresolved`, `block_is_unresolved` | A write may or may not have arrived. It is never sent twice. Look again later |
| `delete_guard_stale_observation` | An observation took longer than 30 seconds. While the blocks are installed, the check reads again on its own for four minutes. Anywhere else nothing is lost either. Run it again when the machine and the line are less busy |
| `images_do_not_match_the_admitted_builds`, `job_inventory_changed` | Something wrote outside the catalog. Find out what first |

Once a block exists, no session can show the allowed side again. If the first evidence is lost after that point, the check cannot finish and the owner has to decide. For that reason it installs the blocks only while both sessions still have several minutes left.

## Code

[Shared rules](../src/platform_core/writer_samples.py) decide how an answer is read. The [runner image](../deploy/runner/entry.py) and the [publisher script](../scripts/publisher_writer_check.py) both use them. The [operator controller](../src/platform_core/writer_check.py) runs the order above. The [simulated run](../tests/test_writer_check.py) stops the operator at each of its 46 outside calls, both before the call and after a lost reply, and starts again. No write is ever repeated.

The earlier design with [separate probe Jobs](WRITER_PROBES.md) and a helper Pod stays in the repository as history. This check does not use it.
