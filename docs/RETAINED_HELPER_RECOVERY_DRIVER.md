# Offline driver for the retained helper recovery

The approved `913bfb9` attempt stopped with a Pending helper and a claimed configuration send that received no acknowledgment. The publisher job failed and the previous controller restored default caching. The original claim stays consumed. The timing fix and its offline evidence are tracked separately. [Stopped attempt](FROZEN_ENTRY_OBSERVED_RESULT.md) · [Timing fix](RETAINED_STARTUP_PREPARATION.md).

Run the driver from the fix worktree with the private manifest and its independently recorded digest:

```sh
PYTHONPATH=src python -m platform_core.writer_recovery_driver \
  --manifest /absolute/path/to/manifest.json \
  --manifest-sha256 REVIEWED_SHA256
```

The driver takes the custody locks, verifies the retained history and derives the same three prospective recovery locations from the original records. It reads the original helper definition and its required configuration volume, the failed job and workflow identity, and the restored cache generation. The receipt contains only digests and review status. A second custody check catches drift during preparation. All three prospective paths must remain absent.

The optional `--rehearsal /absolute/path/to/fixture.json` reads a private local fixture. The tests model the original namespace, service account and scheduled Pending Pod, a Kubernetes 404 Status for the exact configuration name and namespace, the original failed job on the pinned workflow/source, and the expected ready cache at default settings. A nearby name, an authorization failure, a successful or rerun job, or cache drift refuses the rehearsal. File fixtures can exercise these comparisons without establishing current account facts.

The review command remains read-only. The separate execution module wires the stage order against trusted adapters. The scope binds the retained helper, the parent record digests, the three successor paths and the reviewed source. Explicit approval must match that scope. An exclusive entry at a location derived from the parent records prevents a second entry, including after a stopped preflight.

1. Read the pinned objects, the exact configuration absence, the original failed run and the restored cache.
2. Prepare the separate coordinator and delivery records. The delivery receipt must point to a new first-attempt run on the scoped source.
3. Bind the new configuration reservation to the retained helper, original creation record and both new journal digests.
4. Repeat the account observations and recheck the journal digests. Record entry into the send stage before invoking it once. Require a distinct acknowledgment record for the exact same target.

The tests exercise these stages with simulated adapters and temporary journals. A lost send response leaves the entry consumed and the partial records available for review. The execution module finishes at configuration acknowledgment and records writer verification as incomplete.

## Working-account observation and reservation

The account adapter binds the checked source archive to the retained manifest and the original AWS, Kubernetes and GitHub readers. The authenticated Kubernetes observation client allows only five fixed GET routes for this review. It reads the original namespace, service account, exact helper, exact configuration name and credential-agent DaemonSet. AWS rechecks the caller and reads the single existing add-on. GitHub reads the original failed run and job. The add-on ARN/version, DaemonSet identity/spec, restored generation and readiness must all match the original review.

The configuration stage consumes an in-memory lease bound to its scope, preceding receipts and executing thread. It checks the original creation pin and the distinct new delivery's journal, account, bucket, run and nonce. It renders the configuration from the verified successor publisher context and saves only its digest to the separate reservation. The original publisher clock is checked around reservation and before and after the final account read, so an expired preparation stops before the sender is invoked. The old configuration claim and original files stay intact.

The account adapter is verified with simulated AWS, GitHub and Kubernetes replies. The retained manifest independently passes the file-only input checks.

## Native delivery and prepared sender

The stopped coordinator and creation journal open as existing-only owners after checking the exact reviewed claim, directory and configuration digest. The new coordinator owns a separate preparation record and operator child. It borrows the original root locks through the retained creation. The old files remain intact.

The delivery stage uses the original publisher journal with a new nonce, one private fetch secret and one checked first-attempt holding run. The reviewed endpoint, CA, cloud account and bucket are carried forward. The new coordinator checks the run and the retained holder before accepting the sources. The reservation is in a different directory from the old claim.

The existing prepared-release code builds the empty operator and binds its resources before the Kubernetes sender can run. The final pre-send check requires the same helper, delivery, configuration and original bootstrap clock. The sender records acknowledgment only after the existing Kubernetes client validates the exact returned configuration. A lost response leaves the durable claim and dispatch records for review.

The configuration-only scope stops at acknowledgment. The full verification scope below has its own digest and approval.

## Full writer observations

Use `prepare_scope(..., verify_writers=True)` to review the extended scope. It binds the frozen service image-manifest fixture and adds one runner authentication, one publisher authentication, one private S3 bootstrap object, four mailbox object keys, four credential samples, two role deny policies and one repository deny policy. The original one-use execution record still covers the whole attempt.

After configuration acknowledgment, the operator opens the prepared runner stream and verifies the pod-bound token over TLS. The attachment retains its read-only catalog reader. The token verifier uses the assembled operator's guarded reader, with both reader identities tied to the released operator and the same Pod selection. The original publisher deadline still covers this work and is rechecked at the actual S3 request boundary.

The S3 bootstrap sends the reviewed holder profile and private mailbox to the exact first-attempt publishing job. The two authenticated holders collect their old credentials and run the service-only baselines before policy installation. The publisher then makes sixteen denial probes across the two barriers and old/later samples. The runner makes two read-only state denial probes after its service policy is installed. The verifier requires both holders to return final observations. It records the current delivery checksum together with the earlier configuration acknowledgment.

The default full-writer scope includes zero shared credential-cache updates. The runner collector refuses a later sample that reuses the old fingerprint.

The stopped creation can be reopened after its predecessor Secret was retired. The existing-only reader validates the retained terminal Pod and the original acknowledgment against the approved predecessor review held by the stopped manifest. This carries forward the verified Secret identity and body digest through the acknowledgment. It requires the same original parent, coordinator and creation record before constructing the new reservation.

### Cache-aware verification

Use `prepare_scope(..., verify_writers=True, cache_aware=True)` to review a separate scope. It binds the original default generation, the add-on identity and version, the DaemonSet UID and specification, and two requests with distinct deterministic tokens. The request bound is one temporary apply and one conditional restoration. Enable the same mode on the account reader and approved execution entry. A default-mode approval cannot open this window.

The controller waits for the owned EKS update and the reviewed DaemonSet to become Ready with `--max-cache-size=0` before starting the publisher's bootstrap clock. It checks the exact applied generation and specification before configuration delivery, around both runner acquisitions and before accepting the observations. Runner fingerprints must still differ across the service barrier. The samples establish distinct sessions at those observations. [DescribeUpdate](https://docs.aws.amazon.com/eks/latest/APIReference/API_DescribeUpdate.html).

The controller attempts restoration once after verification or a stop, provided the verified apply receipt remains intact and the agent still exactly matches it. The result is complete after writer verification and default readiness both pass. A lost apply response leaves the request journal for read-only reconciliation and stops before delivery. A lost restore response preserves the restore claim and any completed writer evidence. Any service denies already installed stay in place. The next live review must confirm current agent readiness, retained custody and add-on update history. EKS updates lack a generation precondition, so the two fresh checks immediately before a send still require coordination with other operators. Both rollouts may briefly interrupt new credential requests. [UpdateAddon](https://docs.aws.amazon.com/eks/latest/APIReference/API_UpdateAddon.html).

The separate apply and restore request journals distinguish a claim, an acknowledged update ID and a verified rollout. The tests simulate AWS and Kubernetes responses. Live execution, proof admission, resource removal and teardown each follow their reviewed approval scope.

### Startup within the publisher deadline

The approved attempt at `1729481` initialized its runner journal 116 seconds after the holding step began. The publisher expired before the configuration send. Independent readback found the same Pending Pod, the configuration Secret absent, default caching Ready at generation 29 and no writer-deny policies. The attempted reservation and incomplete operator records remain consumed evidence. [Holding job](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/45097844984).

The recovery now polls to identify the first-attempt job and performs the full workflow, run, attempt and job comparison when rendering the configuration. The handoff still verifies the rendered configuration independently. The deadline uses the original holding-step start and is checked before taking the local claim. Local custody checks share duplicate reads only within each fresh validation walk. Each walk still hashes the held files and checks both descriptor and named identities. Cloud reads, policy changes and durable writes keep their own checks.

The timed regression models slow GitHub reads and local initialization while exercising the real journals, reservation and send boundary. It requires the original deadline to retain more than 20 seconds at the end of the simulated startup. This covers the simulated conditions. A future live attempt needs a separate reviewed continuation that preserves the consumed claim and partial operator records.

### Continue after the latest pre-send stop

The window at `1729481` consumed its local configuration claim but stopped before entering the Kubernetes send stage. The continuation seals that entry, its reservation, the four partial operator records, the two cache journals, the failed holding job, and the independent readback. It checks the observed failure mode and default cache restoration before deriving new paths. [Failed holding job](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/45097844984).

Use `freeze_continuation(original_manifest, original_sha256, attempt_evidence_directory)` to obtain a new private manifest. Save it separately and pass its hash to `prepare_recovery` or to `prepare_scope(..., verify_writers=True, cache_aware=True)`. The new paths derive from the original and newest records. A changed retained file, an entered configuration send, an uncertain restoration, or a progressed operator stops review.

The account reader uses the latest failed run and restored default generation 29 as the next comparison targets. The delivery and reservation reject both earlier runs, nonces and configuration bodies. The original helper remains the only candidate for reuse. The manifest records historical evidence. Fresh live observations and explicit owner approval for the new scope remain required before execution.

Delivery reads the exact current `main` commit before setting the private fetch secret or dispatching the holding job. A future main publication must match the verified source commit. A merge that produces a different commit needs source verification for that commit before the account review is refreshed.

The real retained manifest passed the read-only driver check. The execution wiring passed **140 focused local tests**. The subsequent account changes passed **157 focused tests** and **122 Kubernetes and recovery regressions** with simulated external responses.

The original timing-fix run failed in the acknowledged-controller integration fixture after 4,606 unit tests passed. The updated fixture's hosted run for `7e5a087` passed **4,639 unit and 528 PostgreSQL tests**. The overall job was canceled during Terraform around the workflow's 60-minute job limit, and the image steps were skipped. The verification job now has a 90-minute limit, including the same Terraform, application image and holder image checks. [Original run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44947081049) · [Updated run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44953915299).

The native wiring passed **112 focused tests**, **263 existing bootstrap, delivery and Kubernetes regressions**, and both native integration scenarios. The integration fixtures use real local journals, simulate provider responses and compare the retained files byte for byte. The two scenarios cover one acknowledged configuration send and a lost response with replay refused.

The complete hosted run for `b57e3e1` passed **4,664 unit tests, 528 PostgreSQL integration tests, 49 Terraform mocks and 28 image checks** in **49 minutes 40 seconds**. The downloaded artifact matched GitHub's SHA-256, contained all four reports and included both native integration cases. The publishing-identity job is reserved for the main branch. [Hosted verification](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/44960891510) · [Verification receipt](../evidence/aws-rebuild/writer-startup/retained-native-source-verification.json).

The next preparation uses the previous continuation manifest as its parent. Each stop is validated against the scope, paths, and cache generation that applied to that attempt. The c133503dc518 attempt reached the empty acquisitions lock before stopping. Its exact operator directory is pinned along with the consumed configuration and dispatch records. All earlier run IDs, delivery nonces, and configuration hashes stay excluded. Preparing the new manifest uses local records and opens no execution entry.

### November 26 configuration timing

Scope `597d5021c34f` stopped in configuration reservation after 132.787 seconds. The controller never entered the send. Independent readback found the same Pending helper, an absent Secret, default caching ready at generation 33, and all three service denies absent.

Local file creation times place the reservation record at 08:15:34.519 UTC, the operator claim at 08:15:51.703, the acquisition lock at 08:16:17.248 and the empty acquisition journal at 08:16:40.544. The last interval spans 23.296 seconds. These timestamps delimit the work but cannot attribute individual seconds to AWS, filesystem or catalog reads.

The acquisition constructor called its per-writer check twice. During pre-release preparation each call read both fences, including runner state and association reads. Initialization now checks both fences once under the same lock. Subsequent operations use the ordinary current-policy and holder-context checks.

The offline regression runs the real operator constructor against local fixtures and a simulated deadline. It assigns equal read costs within the observed journal interval. The previous implementation expires on its fourth read. The new implementation creates the empty journal after two reads. A live startup time and writer-denial result remain unverified.

### Comparing the two configuration stops

Both attempts stopped at `reserve_configuration` with `publisher_bootstrap_preparation_expired`. Times below are seconds between durable records. The final interval ends at the cache restoration request, slightly after the configuration stage returned.

| Interval | 597d5021c34f | 38b6ef1e75e4 |
| --- | ---: | ---: |
| Last delivery journal update to acquisition lock creation | 106.43 | 109.25 |
| Acquisition lock creation to empty acquisition journal | 23.296 | 11.568 |
| Empty acquisition journal to restoration request | 4.82 | 14.61 |
| Configuration stage duration from controller clock | 132.787 | 133.553 |

The second attempt completed journal setup earlier, then spent longer before recording the stop. The publisher checks its existing 120-second freshness deadline at checkpoints. The controller measures the entire stage on a separate clock. The records identify where the stage stopped but contain no per-call timings for that 133.553-second interval.

An offline trace of operator construction and resource binding identified repeated reads of the original creation record. Each successor check read the original plan directly and again when validating the successor reservation. Two paths also checked the same operator twice before inspecting its empty journals. The release guard now uses the plan selection already verified by the successor read. The final pre-send check still validates the operator and its journals.

The same local fixture went from 232 original-plan reads to 97. Reads before the empty acquisition journal existed fell from 165 to 69. Reads after it existed fell from 67 to 28. The regression checks that each successive guard reads the original plan afresh. The count measures work removed, not seconds saved on the working account. The live startup time remains unverified.

### Renewed TLS must be checked before a cache rollout

Scope `1b5ffd11bca2` stopped before delivery. The renewed local trust material passed the earlier assembly check, but the delivery constructor compared its certificate fingerprint and CA with the expired pair in the retained delivery. No fetch secret, holding job or helper configuration was created. The controller restored default caching, and the independent readback verified generation 37.

The recovery scope can now bind the exact renewed leaf fingerprint and CA SHA-256 through `delivery_tls`. The scope builder, account observer and execution driver must receive the same pins. Any change to either pin changes the scope digest and requires separate approval. The original route, account and bucket must still match. Historical scopes without an explicit renewal retain their original equality check.

Native assembly checks the delivery binding before the launcher can enter a live window. The cache-apply callback checks it again before requesting the rollout. For an explicit renewal, both checks exercise the actual server context using an in-memory TLS handshake with the holder's hostname, trust, protocol and fingerprint checks. The delivery constructor repeats the binding check before preparing a grant. The restoration path remains available after an acknowledged cache change.

The consumed execution entry, partial coordinator, and both sets of certificate files remain separate evidence. Preparing another attempt still requires reviewing that pre-delivery stop and deriving unused paths under a fresh scope.

### Recovering a stop before delivery

The earlier continuation reader expects a recorded delivery and a consumed configuration reservation from each stop. The stop under `1b5ffd11bca2` occurred before those records existed. The new reader accepts that specific stop only when the approved entry, empty operator, coordinator, cache receipts, and independent restoration readback all match. It also checks that both the delivery and configuration paths remain absent.

This continuation keeps the last real failed holding job and all previously consumed configuration hashes. The new plan derives separate paths from the stopped entry and cache restoration record, uses restored cache generation 37, and can pin the reviewed renewed leaf and CA. The older continuation formats still validate their original records. Local intake and scope derivation grant no execution authority.

### Configuration reached the send stage

Scope `5308ffa82101` completed private delivery and returned the configuration reservation in 125.712 seconds. The controller then entered the send stage and reported `publisher_bootstrap_preparation_expired` after 8.599 seconds. The reservation's send slot is consumed and unacknowledged. Independent readback found the same Pending helper, an absent Secret, the three denies absent, and default caching ready at generation 39.

Local file creation times give these offsets from the final delivery journal update.

| Record | Seconds after delivery |
| --- | ---: |
| Configuration reservation | 63.237 |
| Operator lock | 77.482 |
| Publisher fence journal | 84.994 |
| Runner fence journal | 95.058 |
| Acquisition lock | 99.905 |
| Empty acquisition journal | 111.191 |
| Publisher probe journal | 113.387 |
| Cache restoration request | 138.086 |

The interval before the reservation includes holding-job discovery and configuration input validation. The interval after it includes local operator assembly and binding. The file times locate the work but do not attribute live seconds to individual reads. The 120-second freshness clock starts at the verified holding step. The reservation stage begins earlier, so its wall time is measured from a different origin.

Retained recovery now renders the configuration once. The handoff uses the already validated body hash, exact in-memory sources and original deadline from that reservation. It keeps the separate runner freshness checks during operator assembly. The Kubernetes client checks the same publisher deadline again immediately before transport, including after token preparation. Expiry still leaves a consumed claim and makes no configuration POST.

The send-stage stop has different evidence from the previous pre-delivery and reservation stops. A future recovery must adopt that evidence under a separate scope before attempting another send.

In the simulated end-to-end regression, eliminating the second render reduces holding-job metadata reads from 18 to 10. With a modeled 24 seconds of send preparation, the original deadline would expire with both renders. The corrected path sends once with 31 seconds left on the modeled clock. The separate loopback test advances the clock during POST token signing and verifies zero configuration requests. The model gives no live timing guarantee.

### Recovering a stop during configuration send

The successor reader can now distinguish a send-stage timeout from an earlier reservation stop. It requires the exact consumed entry, a matching reservation receipt with a consumed and unacknowledged slot, verified cache restoration, the four empty operator journals, and an independent readback of the original Pending helper with no configuration Secret or service denies. The stopped holding run and configuration hash remain excluded from future attempts.

The offline intake can select unused paths from the pinned local entry, progress, and reservation. A final manifest still requires the terminal holding-run and job evidence for that same delivery. Adding those records binds the new scope and verifies the publisher context recorded in the empty journals. It keeps the candidate paths stable. The offline intake does not create an execution entry or confer permission to send.

### Publish the bootstrap payload before waiting for runner startup

Scope `82b8c2e36278` reserved configuration in 110.945 seconds, ran its pre-send observation in 1.765 seconds, and acknowledged the Secret in a 15.772-second send stage. Writer verification then stopped after 5.982 seconds with `publisher_bootstrap_preparation_expired`. The delivery journal contains checked secret installation and dispatch with no publish entry. Independent readback recorded the Secret present, the original helper Pending, no denies, and default caching ready at generation 41. These stage durations use a different origin from the publisher's holding-step clock.

The old verification order waited for the runner Pod, attached, and authenticated it before signing the mailbox and publishing the publisher's bootstrap profile. The runner's Pending wait also checked the publisher deadline. The readback and timings are consistent with expiry on that path. The stage-level log cannot locate the exact check that failed.

The controller now signs the scoped mailbox URLs locally before dispatching the holding job. After the configuration acknowledgment, it publishes once on the original holding-step deadline and then waits for and authenticates the runner. The runner uses its existing release and startup budgets. Publication still checks original operator and job identity and the same 120-second deadline at the S3 send boundary. Baselines, credential acquisitions and policy changes still require both authenticated holders.

The regression models publication starting at second 113 and taking four seconds. Adding an eight-second runner wait before publication would miss the deadline. The new order publishes before the runner wait and continues under separate runner deadlines. Expired budget and uncertain publication both stop before runner attachment; the latter leaves the existing no-resend path intact. Live timing remains unverified, and the acknowledged Secret needs its own recovery review.

The acknowledged failed-helper adapter now uses the same publication order. It signs the mailbox before dispatch, keeps the original publisher deadline through the acknowledged Secret send and bootstrap PUT, and only then opens the runner attachment under the runner's own deadlines. The branch uses the exact bound operator when composing the runner connection. Existing unacknowledged binding windows retain their original sequence. Offline tests model an eight-second runner delay and refusal at the unchanged 120-second cutoff. This wiring changes no failed-helper replacement prerequisites.

### Prepare a distinct successor while retaining the failed helper

The offline planner reads the pinned stopped-delivery acknowledgment and compares the failed Pod's identity and termination, the immutable Secret's identity and body digest, and the original creation record. It derives the successor Pod and configuration names from the original creation scope, acknowledgment digest and failed Pod UID. Both recovery choices share the existing one-child creation directory for that predecessor. The successor configuration references the successor Pod's verified UID.

The planner returns an unopened creation journal and an unapplied admission proposal. The proposal preserves the exact installed predecessor rule and existing workload validations and adds one exact successor rule. Inventory checks require both the reviewed failed Pod and the selected successor, and reject other ownerless Pods. A changed predecessor, Secret or admission policy stops preparation.

The working-account launcher now has a distinct read-only entry for the late acknowledgment. It reopens the original journal, checks the consumed entry, stopped progress, coordinator claim, delivery and acknowledged reservation, and binds them to the reviewed plan. It uses the existing owner and catalog locks to prepare a fresh coordinator and checks explicit NotFound responses for both successor names. The proposal records the predecessor pins, new names, exact Pod and policy digests, and policy resource version.

The launcher regression simulates a publisher failure after the configuration acknowledgment. It verifies that an occupied successor name or changed prior scope stops the review and that the old files stay byte-for-byte identical.

The installer takes a separate approval for the exact source and proposal digest. It checks the retained objects, the original admission policy and binding, and the vacant successor names. It claims one installation before making a conditional policy update using the reviewed Kubernetes resource version. After the updated policy passes type checking, it uses the existing creation journal to send one successor Pod create and records the exact scheduled, never-started Pod while its configuration Secret is absent. An uncertain update leaves the claim and stops the installer before Pod creation.

Local tests simulate Kubernetes responses for approval refusal, policy response loss and a successful pending Pod. The bounded installation subsequently passed independent readback. The successor is scheduled Pending without its configuration Secret, while the failed Pod and acknowledged Secret remain intact.

The writer flow reopens the installation and creation records by hash. It binds the exact successor UID, checks the installed policy and binding, and requires an unused configuration slot and a fresh observation that the successor Secret is absent. It gives the runner a separate startup clock and uses a new publisher delivery journal that refuses the retained nonces and run IDs, including the last failed delivery.

The controller signs the mailbox before dispatch. It derives one publisher deadline from the actual holding-step observation and uses that same deadline for rendering, release and publication. The runner is attached after the publisher payload is sent. Local regressions cover the selected successor and expiry before configuration. A fresh live review and separate authorization remain before starting the successor, dispatching the holding job or testing writer denial.

The one-use launcher binds the installed successor, the exact proposal, the controller hash and the workflow source to a separate owner approval. It saves an exclusive entry for that installation before the final preflight. The cache controller records each EKS request before sending it and waits for the exact rollout. Writer verification starts after the apply receipt is verified. Conditional restoration uses an independent reader and requires the original apply receipt, expected disabled configuration, generation and DaemonSet specification to match. An unknown apply result or cache drift leaves the records for review without a restore send. An uncertain restore cannot be repeated. A failed writer check still permits restoration while the attempt owns the applied change.

The first attempt under `7b152bb99b12` stopped after claiming the successor configuration slot and before acknowledging it. Readback found the successor Pending and unstarted with no Secret. The failed helper and its acknowledged Secret remained intact. The holding job ended with a publisher fetch deadline and the delivery journal had no bootstrap publication. The automatic restoration stage stopped before its send. A separate readback matched the owned cache apply and the original never-sent restoration request. One restoration send returned default caching to Active and Ready at generation 43. The original stopped records and separate restoration records are retained.

An offline regression reproduced a transient empty catalog binding while a fresh read was in progress. Catalog inspections now publish the binding after validation, serialize guard reads, and still clear the binding if inspection fails. The writer window uses a separate authenticated cache reader without a catalog dependency for restoration. The automatic CI failure traced to an aging synthetic runner observation, which the fixture now records at its simulated read boundary. The consumed configuration claim, incomplete operator and failed delivery remain pinned for a separate recovery path.

The read-only stop review validates those pinned records, the original installation UID, the failed publisher delivery and the separate restoration result. It derives three unused paths for a fresh coordinator, delivery and configuration reservation. The review neither initializes those paths nor grants the ability to resend the consumed configuration claim.

The offline recovery now opens the original installed Pod and partial coordinator under the retained pins. The new coordinator and publisher delivery use the separately derived paths, and the delivery rejects the stopped run and its nonce. The new configuration reservation requires the same never-started Pod with its Secret absent and refuses the previous configuration body. The existing publisher deadline applies across rendering, reservation, release and publication. Tests verify the stopped records remain byte-identical and the actual recovery paths stay unused.
