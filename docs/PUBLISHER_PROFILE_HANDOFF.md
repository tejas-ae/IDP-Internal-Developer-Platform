# Private publisher profile handoff proposal

This is a design checkpoint, not an installed workflow or implemented bootstrap fetcher. No GitHub secret, S3 object, real URL or permission has been created. The four-object [mailbox transport](PUBLISHER_MAILBOX.md) and [operator composition](ORIGINAL_WRITER_STARTUP.md) are implemented separately; their live handoff remains unfinished.

## The ordering constraint

The final holder profile includes the actual selected GitHub job/check run and combined holder selection. Those values cannot be invented before the job exists. Repository/organization secrets are read when a workflow queues; changing a repository secret after that point is not a way to deliver that profile to the running job. [GitHub documents secret-read timing](https://docs.github.com/en/actions/reference/security/secrets).

The next implementation should separate a short-lived **fetch capability prepared before dispatch** from the **final profile published after observed job identity**. The job can wait for a private object through outbound HTTPS while its required holding step is running.

## Proposed order

1. Discover the real current original writer action. Prepare the reviewed operator endpoint CA/leaf pin, selected holder image/source and exact S3 bucket/owner scope. A missing action stops here.
2. Select one fresh bootstrap object key under that action and a nonce. Prepare only a short-lived exact GET URL for the job. Place it in a fresh action-specific repository secret before dispatch. Keep its value out of inputs, command arguments, logs, artifacts and commits; dispatch carries only public correlation values and the secret name. Actual secret installation requires its concrete review.
3. Dispatch only the reviewed main-source workflow on the original hosted runner. Its exact `Hold the original writer session` step loads the private fetch URL and polls within a finite deadline. It must neither collect credentials nor accept arbitrary commands while waiting.
4. The Mac observes and validates the actual run/attempt, job, check-run ID, source and running holding step. Independently observe the selected admitted runner Pod. Construct the combined original selection and startup assembly; do not derive job identity from a submitted profile.
5. Build the final bounded private payload containing that original holder profile, public CA certificate and holder-side mailbox manifest. Include no CA private key, AWS signing credentials, catalog dump or journals. Publish through the original operator's reviewed authenticated S3 client to the exact bootstrap key, checking the current action and job again around publication.
6. Use a conditional first write (`If-None-Match: *`) and treat conflicts, lost replies or expiry as uncertainty, without automatic replacement. This condition checks the current object version; it is not an immutable-store guarantee against another authorized writer or deletion. Review all effective writers and version/retention behavior. [S3 conditional-write semantics](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html).
7. The job validates the exact host/key/owner, bounded body/schema, original action, current run/check-run/source and private-file permissions before using the existing holder CLI. It then connects the unchanged pinned TLS runtime over the four mailbox objects. The operator independently authenticates purpose identity before any credential collection. The private GET capability is part of the bootstrap trust boundary; bucket writers and repository-secret administrators must be reviewed explicitly.
8. Stop at the shorter capability/job/action deadline. Preserve original local uncertainty and bounded public status only. Secret/object retirement needs explicit exact scope; it cannot become state-prefix deletion or shared teardown. No authority transfers merely because fetching succeeded.

## Additional scope to implement and test

This proposal adds **one separate bootstrap object and one job GET capability** beyond the existing four mutable transport objects/eight transport URLs. It leaves the transport framing unchanged. It is not implemented by `prepare_mailboxes`, and the current holder command does not fetch this payload. The trusted operator would write the bootstrap object using its existing authenticated client; the job receives no PUT URL for it and no signing credentials.

Prepare the fetcher, strict payload validator, source-pinned workflow and original operator orchestration before installing any secret or object. Test delayed/missing profiles, wrong run/attempt/check run, source changes, expired capabilities, malformed/oversized bodies, altered TLS pins, conflicts and response loss. A job must never substitute cached metadata, a new catalog or an invented action to keep going. Existing purpose-token verification remains independent of this fetch.

Review exact existing S3 read/write/listing permissions and the 403-versus-404 behavior before a live test; grant nothing automatically. Add the extra object/polling requests to the request/storage budget. A conditional PUT alone does not make data append-only or guarantee low cost. Real access, signature acceptance and latency remain unverified.

Final owner screenshots/video stay deferred. This proposal authorizes no service removal, policy installation or final shared teardown.
