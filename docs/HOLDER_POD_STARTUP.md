# Prepare the holder before opening the operator

The subsequent [admission and access review](HOLDER_ADMISSION.md) prepares the scoped existing-policy revision and tests it against the isolated local API. It applies no production policy or access grant. Original installed-policy readback and live startup remain separate.

The later [shared startup window](HOLDER_STARTUP_WINDOW.md) implements optional timing coordination across observation, operator opening and marker writing. It supersedes the earlier timing gap described below; durable resource creation and the live installer remain separate work.

`writer_pod.RunnerHolderPod` prepares an original-action Pod and, after reviewed scheduling observations, its private immutable Secret. It makes no Kubernetes requests, writes no files, opens no transport and creates no catalog action. The current retained service has no deletion action; constructing this proposal against that catalog must refuse. Test identities are simulated and never enter the retained catalog.

## Resolve the identity dependency

The runner profile includes the real Pod UID, ServiceAccount UID and the hash of both selected holders. Its Pod definition pin includes `nodeName`, so scheduling must happen before that hash is final. A dummy profile, guessed UID, shell waiting loop or replacement process would break the existing contracts.

Use a required, action-specific Secret as the startup dependency. Kubernetes keeps containers stopped until required Secrets and their named keys are available. Individual `subPath` mounts provide the regular files required by the existing CLI. The Secret is created once with `immutable: true`; it is not updated under a running process. Kubernetes documents both the startup dependency and the fact that subPath mounts do not receive Secret updates: [Secrets](https://kubernetes.io/docs/concepts/configuration/secret/).

The original operator cannot solve this by opening early. `WriterAcquisitions` checks the running holder during initialization. Configuration preparation therefore uses the trusted in-memory `WriterBootstrapSources`, without opening the operator, initializing its journals or collecting holder credentials. It computes the same holder-selection hash that the later operator computes. The integration test checks equality after simulated status progresses to Running. Running-process and token checks remain unchanged.

## Reviewed startup order

1. Discover the real current `writers_fenced` action in the original catalog. Retain the original role/state/association selections and histories. Missing activation stops here; this is not permission to create an action.
2. Review the dedicated registry manifest digest, exact proposed Pod/Secret names, admission change, existing namespace/ServiceAccount pins and operator permissions. A local Docker configuration ID is insufficient. Confirm both exact new names are absent through authenticated reads before consuming any creation slot.
3. Prepare the publisher's private grant and dispatch its existing holding job through the original durable delivery path. Observe its actual run/job/check-run identities while the fetch step waits. No profile has to contain a guessed job identity.
4. Create the exact holder Pod referencing its still-absent required Secret. Do not create the Secret yet. Retain the create request/result durably; an uncertain reply requires readback, never blind recreation or a fresh action.
5. Observe it scheduled and Pending, with no container ever started. Review the entire admitted definition, including EKS injection and API defaults, then supply its independent pin to `select`. Preserve the actual namespace/ServiceAccount/Pod UIDs. Pending status alone does not prove Secret absence; a separate exact-name read is required.
6. Build the original readers/dependencies using those identities. `configuration` checks the current catalog, original runner selection, publisher metadata and pinned loopback TLS endpoint. It returns sensitive immutable Secret bytes in memory. It copies neither catalog nor journals; the operator private key stays on the Mac.
7. Re-read the original objects, still-Pending container and absent Secret immediately before the reviewed one-shot Secret creation. Start the same selected `HolderStartupBudget` before dispatch, and carry it through authenticated runner startup. A foreign/pre-existing Secret, changed pin or uncertain write stops the sequence. An immutable Secret can still be deleted and recreated by another authorized writer, so immutability is not a substitute for admission/access review.
8. Observe the same Pod become Running through the unchanged `PodStdioHoldingReader`. Only now open `OriginalWriterOperator` and its original journals/lock. Require its selection hash to match the prepared profile. Attach/authenticate the runner stream immediately, before publishing the job-bound publisher payload and connecting its mailbox transport. The runner waits only 60 seconds for the binary startup marker after its process starts: enforce one overall startup budget across observation, operator opening and attachment, rather than giving each read a fresh budget. A local marker write leaves that budget active until the runner passes TLS/purpose-token authentication and the ready-frame send. Missing that window stops for reviewed reconciliation; it does not authorize reconnect or replacement.
9. Authenticate actual purpose tokens before acquiring or exercising any writer session. Continue the independent denial, reconciliation, native-handoff and removal/recovery checks. Starting a process does not complete these proofs.

This is the required order for future installation, not an implemented installer. The trusted live source factory, exact-name absence/readback routes, durable Pod/Secret creation records and reviewed installation remain open. The shared deadline component exists, but the future installer must wire it into that whole sequence. No automatic cleanup/restart or new VPN is introduced.

## Pod and profile contracts

The proposed Pod has one non-root holder container, the exact reviewed command/arguments, binary stdin once, no TTY, no automatic restart, a read-only root, dropped capabilities, fixed resources and 32 MiB temporary memory storage. It uses the original `terraform` ServiceAccount with ordinary API-token automount disabled. The separate purpose projection requests 600 seconds and the original action audience, with mode `0440`.

EKS adds a distinct Pod Identity credential projection. The expected shape follows [AWS's documented injection](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-how-it-works.html): agent URI/token-file environment, dedicated path, 86,400-second requested projection and default mode `0644`. The 600-second application-purpose token remains separate. Region/STS environment values are explicit in the proposal. Actual admitted bytes are not observed by these tests; unrecognized defaults/injection refuse review rather than being accepted automatically.

The Secret selects only `profile.json` and the public CA, mode `0440`, through two read-only file binds; the Pod's `fsGroup` permits the non-root process to read them. Its owner reference uses the actual Pod UID. The profile is bound to the original role incarnation and both real holder selections. Base64 in `data` is encoding, not encryption: keep returned bodies private, exclude them from Git, artifacts and logs, and review cluster access/encryption separately. Actual kubelet file modes and mounts remain unverified.

## Preserve the existing admission boundary

The runner's existing `admission_objects` source policies bind the controlled original namespace. Their Pod CREATE rules require the selected Job controller/owner, container `runner`, Terraform entrypoint, non-interactive stdin and the approved runner's input/work volumes. This dedicated holder intentionally differs on all those fields and would fail those rules. Actual installed policy readback remains separate. An additional permissive policy cannot override an existing Deny.

No existing policy is changed here. Before installation, prepare and validate an action-specific revision of the existing deny policy that preserves all ordinary runner rules and admits only the reviewed holder creator, exact name, original ServiceAccount, immutable image, full main-process/mount/resource contract and selected Secret. Include negative tests against changed images, extra identities/containers/mounts and ordinary runner regressions. Validate CEL/type checking and actual admission separately; an in-memory manifest comparison is not a server admission result. Do not remove namespace labels, move the holder to a new identity or bypass admission.

Existing operator TokenReview access permits neither Pod/Secret creation nor attachment by implication. Review the exact namespaced reads, Pod/Secret CREATE and Pod attach permissions and the required policy installation separately. The Terraform ServiceAccount receives no Kubernetes API grant from this proposal.

## Verification boundaries

Thirty new focused cases initially pass after separating preparation from running-operator assembly. A further regression checks selection changes during publisher readback, bringing the final focused set to 31. They exercise actual original Python components, TLS-context construction, private fixture files and HTTPX request serialization with simulated external data. They verify a final profile accepted by the real CLI factory, equality with the later operator scope, unchanged running-reader checks, action loss, wrong identities/process/mounts, unsafe routing and original guard refusal. They create no Pod, Secret, real purpose token or AWS session.

The first focused command fails collection because the CLI test import precedes its test-path setup. The next run exposes the premature operator-start dependency alongside an outdated fixture Pod route (3 failures / 27 passes). Those original reports are retained privately; separate complete input snapshots for those intermediate states were not captured. The production running checks are not relaxed to fix the test.

Local/hosted results and source identities are recorded in the [evidence index](../evidence/service-deletions/README.md). Owner screenshots/video remain deferred until implementation is ready, with an explicit capture reminder then. VoiceOver remains pending by owner choice. Final shared teardown still requires fresh explicit approval.

Final local units pass **2,793**, including all **31** new startup cases; 523 integration cases are excluded. Lint/format pass 290 files. The [local receipt](../evidence/service-deletions/holder-pod-check.json) retains original report hashes and the final 371-file input archive. Counts overlap; hosted verification remains a separate observation.

## Exact-source verification

[Hosted run #101](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40223612667) verifies source `520a4655058ff0f2f8341cf2901e3f391ba08afa`: **3,316 Python cases**, including all 31 new startup cases and 523 disposable PostgreSQL cases, plus **49 Terraform mocks, six application-container checks and 22 holder-image checks**. All reported check-job steps pass; publishing identity is skipped. The [source receipt](../evidence/service-deletions/holder-pod-source-run.json) verifies the original four-report artifact digest, all 371 archived Git blobs, all local final input hashes, all three report input maps and ten critical source hashes. Counts overlap the local suite.

The [actual original catalog check](../evidence/service-deletions/holder-pod-retained-check.json) still observes generation two present and zero deletion actions/executions. The new proposal refuses the missing original action before image selection or manifest rendering. It makes no catalog writes or cloud requests and does not recheck current workload health, credit balance or the earlier full-table digests. Later evidence/documentation-only publication changes no runtime inputs. The documented 60-second ordering remains an installation requirement. The shared startup-window component is implemented separately; a live installer that dispatches Secret creation and wires every stage remains unimplemented.

The [durable creation seam](HOLDER_CREATION.md) now supplies the separate original-action journal and exact Pod/Secret request routes. It does not activate the original catalog or provide a runnable live installer.
