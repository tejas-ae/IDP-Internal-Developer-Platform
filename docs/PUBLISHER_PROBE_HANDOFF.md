# Run publisher checks inside the holding job

`OperatorPublisherProbes` carries the existing fixed ECR checks over the authenticated publisher connection. The actual old/later `WriterSession` objects, five-MiB tar layers, open uploads and accepted manifests stay in the holding job. The Mac retains original command/request records and bounded reports. No credential object is reconstructed from metadata.

```text
Original operator             Authenticated holding job              ECR
save command intent
                              build fixed request and verify session
verify purpose token
save request intent
acknowledge exact request  →   execute once with the held session  → request
save bounded result       ←   report outcome and accepted identifiers
verify fresh purpose token ←  verify the same session again
check original context
save checked result       →   advance the local fixture only after acknowledgement
```

## Fixed commands and limits

| Command | Job-local behavior |
| --- | --- |
| `prepare_layer` | Build a genuine unique tar, initiate an upload and optionally stage or complete it |
| `prepare_manifest` | Read an accepted digest and check one generated tag is unused |
| `publish_baseline_manifest` | Publish one separately prepared baseline tag |
| `deny` | Exercise exactly one of the four existing write operations with the selected old/later session |

The operator checks the complete expected per-command operation order, labels, sample, mode and exact original repository before acknowledging each request. Preparation requires untouched publisher/runner barriers; denial requires the observed identity barrier. The holder requires its original confirmed sample and real in-memory object. Unknown commands, changed scope/session, unresolved requests and replay refuse.

Publisher connections permit at most 64 top-level commands; runner connections retain their original 16-command ceiling. Each command shares the existing 30-second operation deadline, including all nested AWS calls. No shell/program string, arbitrary endpoint or credential field is accepted by this protocol. The existing CLI performs the job-local fixed ECR operations.

The unchanged four-object mailbox now permits **512 bounded blocks per direction**, retaining its 20,000-request ceiling, fixed regional object capabilities, no-resend behavior and existing lifetime. The earlier 128-block limit could not accommodate the complete command exchange. Only small control/result frames cross TLS; tar bytes and raw manifests remain local to the job. Local mocked HTTP and real TLS check this transport; actual S3 latency and live session lifetime remain unverified.

## Original records and uncertain replies

The existing `publisher-probes.json` can contain a bounded `commands` map alongside its original request rows. Each command is recorded before delivery, and each AWS request is recorded before the job receives acknowledgement to execute it. Both records retain the original action; no replacement parent journal or uploaded-history importer is introduced. Earlier files without the optional map remain readable. No actual original directory is initialized or upgraded by this source work.

Returned results are filtered to the explicit outcome/error set, validated public identifiers and hashes **before persistence**. An unexpected response field is rejected without writing its value. A valid returned result is saved before later token, session, catalog or time checks. Unexpected success therefore preserves accepted upload identifiers; a lost acknowledgement blocks replay. A response that cannot be received within its bound can still leave only the dispatched intent, requiring reconciliation.

The hash of a raw AWS response is reported by the holder; it is not an independently observed cloud response. Completed commands preserve `permission_denial_verified: false`. Actual independent observations and SQL proof admission remain separate. Local lock files serialize cooperating processes; they do not exclude another administrator or revoke already issued capabilities.

## Verification and remaining live work

[Local reports and exact inputs](../evidence/service-deletions/publisher-probe-check.json) distinguish the complete simulated baseline/denial matrix, scope/failure cases and the broader suite. Real TLS, original private journals and genuine tar bytes use simulated AWS, GitHub, catalog and issuer responses. The malformed-result regression, initial mailbox stop, fixture shutdown failure and initial broad-suite failure remain retained; complete intermediate input archives were not captured for every early attempt. Later traced results include bounded failure codes and mailbox counts.

The earlier runner runtime source from the retained image also passes a separate local acquisition/identity-observation compatibility check against the updated operator. This is source-level protocol evidence with simulated services, not a live container or state-denial check. The immutable running-image publication and original scheduled Pod are untouched. Current packaging has a larger source closure; it is tested separately and is not uploaded automatically.

Actual TLS material, profile delivery, startup orchestration, runner state-denial commands, accepted-work reconciliation and continuous native handoff still need completion before live activation. No real workflow, Secret, AWS write, permission change, holder startup, proof or removal occurs in this implementation's tests. Final screenshots/video stay deferred; final shared teardown requires explicit owner approval.


## Exact committed-source verification

[Run #112](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41020517188) passes **3,673 Python tests**, including the 32 new handoff cases and 523 disposable PostgreSQL cases, plus **49 Terraform mock, six application and 22 holder-image checks**. The [receipt](../evidence/service-deletions/publisher-probe-source-run.json) verifies the original artifact digest, all 395 archived Git inputs, six local critical hashes and every report input map. All reported check-job steps succeed; publishing identity is skipped. The complete hosted mailbox matrix also passes its 35-command/42-request and bounded frame/journal assertions. These groups overlap local checks.

The current offline container packages 36 modules/37 runtime files with 47 checked inputs. It is not uploaded or substituted for the retained immutable image. The earlier unclassified local stop remains unresolved history; these passing runs do not establish repeated live reliability. No holding workflow dispatch, Secret, writer session, policy write, proof or service removal occurs in this verification.
