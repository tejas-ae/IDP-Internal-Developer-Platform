# Reuse connections for fresh writer checks

Resource selection previously launched a separate AWS CLI process for every read. Operator assembly then repeated both resource snapshots three times while the holder's sixty-second authentication clock was running. The [last attempt](FRESH_WRITER_OBSERVATIONS.md#actual-approved-result) reached Pod startup but expired during assembly.

The optional `ConnectedWriterResources` adapter now reuses five original-account SDK clients for reads. Every selection, IAM/ECR snapshot, versioned state read and association collection still calls AWS. No response, timestamp, ownership decision or credential sample is cached. New resource selections own new evidence while sharing only the connection lifetime.

## Measured result

[Actual read-only comparison](../evidence/aws-rebuild/writer-startup/pooled-resource-native-check.json) finds identical native targets apart from genuine observation timestamps:

| Work | Observed time | Requests |
| --- | ---: | ---: |
| Original CLI selection | 20.176 seconds | 33 commands |
| First pooled selection, including client creation | 6.659 seconds | 33 reads |
| Another selection using the same clients | 6.296 seconds | 33 new reads |
| Three subsequent snapshot pairs | 18.460 seconds | 96 reads |

The second selection plus three pairs totals about 24.76 seconds. This excludes Kubernetes attachment, holder-context reads and real remote authentication; it is a sample, not a sixty-second completion guarantee. Twenty-five catalog row sets and the four retained bootstrap files remain unchanged. No job, Secret, policy, holder restart, credential sample, proof or deletion occurs.

## Keep the original boundaries

The adapter inherits the original command allowlist, returned-role/account checks, registered policy-ARN scope and immutable selection checks. Additional fixture reads are limited to the exact service repository, account and digest. State reads are limited to the selected versioned backend key and its lock key; temporary output must be empty, private, owned and bounded, and streaming bodies close on failure.

Clients use the frozen named-profile identity, fixed service endpoints, TLS hostname verification, no proxy discovery and one total request attempt. Connection/read timeouts remain three/five seconds. The caller owns and closes the pool; it cannot be substituted into another catalog action. These are explicit [Botocore configuration settings](https://docs.aws.amazon.com/botocore/latest/reference/config.html), rather than implicit SDK defaults. IAM policy decoding is also checked through a real signed-request/parser test with simulated HTTP responses.

Policy writes keep the existing guarded CLI dispatch, exact selected policies and durable one-shot slots. The SDK read adapter rejects write operations. Neither freshness limits nor startup/session/message clocks are extended.

The read-only preview supports `scripts/writer_sources.py --check --connection-reuse` with the existing executable/hash/preparation arguments. Omitting the new flag preserves the original CLI transport. A bootstrap controller must explicitly own the pool and pass it to every fresh resource selection; a frozen consumed controller is never edited or replayed.

## Verification and current boundary

[Local checks](../evidence/aws-rebuild/writer-startup/pooled-resource-local-check.json) pass 49 new cases, including concrete selection/assembly plus real localhost TLS and purpose-token authentication. External AWS/issuer/Kubernetes responses are simulated in those tests. A slow-read case expires against the same charged startup clock. A broader local run has 140 passes and three stale-observation fixture failures; those are retained as failures, with the later clean hosted result recorded separately. [Hosted run 41756157533](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/41756157533) for exact source `6ac2e8f` passes **4,143 Python / 49 Terraform mock / 28 container checks**, including all 49 new cases. [Original reports, archive and all 421 source inputs verify](../evidence/aws-rebuild/writer-startup/pooled-resource-source-verification.json); counts overlap the local checks. The earlier three local fixture failures remain recorded. The new operator modules are outside the holder's 39-file runtime dependency closure, so they introduce no holder runtime input change. The hosted check rebuilds a disposable test image without registry upload or deployment.

[Actual incomplete-preparation review](../evidence/aws-rebuild/writer-startup/incomplete-preparation-read-check.json) holds both existing locks, verifies all four original hashes, parses the actual action-bound publisher envelope and runner journal, and uses the maintained fence readers for fresh native role/repository/state/association checks. Publisher steps are empty, the runner is only prepared and no unowned native fence exists. It creates or reconstructs no file and returns no recovery capability. A normal reopen is still unsupported.

The running operator source remains unchanged. No new native verification/replacement/cleanup window is prepared or authorized by this work. Next, define a continuation that retains the existing preparation journals and creates only genuinely new missing records after explicit review. It must refuse progressed/unknown files, any issued sample or uncertain write, changed resource identity, or a missing historical file. The failed Pod/Secret and all failed jobs stay retained until a separately reviewed scope permits changes. Final shared teardown remains unapproved.
