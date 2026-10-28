# Share one holder startup window

`HolderStartupBudget` gives one original action and one selected holder Pod a single 60-second startup window. The Kubernetes client, operator assembly, attachment, binary stream and authenticated runner connection can share that same object. Time spent in one step reduces the time available to every later step; observing Running does not start another window.

This is timing coordination for the [reviewed startup order](HOLDER_POD_STARTUP.md). It creates no action, Pod, Secret, permission or transport. Durable creation records, exact Secret read/write routes, conditional policy installation and a runnable live installer remain separate work.

## Start before the process can be released

The holder waits for its startup marker after its process starts. Waiting until the operator first observes Running would lose the time between actual startup and that observation. Independent 60-second waits for each read, operator opening and attachment could then exceed the holder's original window.

Prepare the budget after the real scheduled, never-started Pod has been independently selected. Start it immediately before the future dispatch of the required immutable Secret, while that Secret is still absent. This is a conservative boundary: creating the Secret can release the holder, so its dispatch must not precede the startup clock. `start()` captures the clock anchors before reading the original catalog guard; the guard's own read time counts too.

The budget does not observe Secret absence or dispatch its creation. The future installer must establish that ordering through its separate exact-name reads, reviewed write slot and durable result handling. An uncertain write cannot be retried by constructing another budget.

## Keep time and identity together

The budget copies and seals the original AWS `writers_fenced` binding and the selected namespace, ServiceAccount and Pod pins. It requires the action-specific Pod name, original namespace and consistent context UIDs. It retains the original guard and clock functions. A changed binding, selection or clock source refuses the attempt.

Both an aware wall clock and a monotonic clock measure elapsed time. The remaining allowance is the smaller of their two remaining values. Reversed clocks, nonfinite monotonic values, expiry and invalid transitions permanently fail the budget.

| State | Allowed timing behavior |
| --- | --- |
| Prepared | Identity can be matched; a valid ordinary wait limit remains unchanged. No startup window has begun. |
| Active | `remaining()` checks the existing window; `limit(cap)` uses the smaller of the cap and remaining time. |
| Completed | The startup window cannot restart; ordinary later runtime limits apply again. |
| Failed | Further operations refuse. There is no reset or retry method. |

The snapshot read at `start()` establishes the original action at that point. Existing catalog and holder readers continue their own freshness and identity checks during subsequent operations. A timing budget is not a substitute for those guards or permission to perform a write.

## Pass the same object through startup

The optional `startup` argument preserves existing callers. The future installer must explicitly pass the same budget instance to every participating component; simply constructing a budget adds no timing enforcement elsewhere.

- `OriginalKubernetesClient` requires the original action and matching catalog guard. During the active window, it reduces CLI authentication and HTTP phase timeouts to the remaining allowance and checks again after consumption. It adds no route or request authority.
- `OriginalWriterOperator` requires the active window before opening its files. Its runner client must carry the same budget, and its existing selection and guard checks consume that window. A late failure closes its owned lock while retaining any original partial history for reconciliation.
- `KubectlHolderAttachment` requires the same selected reader, guard and client budget. Both holder observations consume the existing allowance. A separate startup timer can terminate its owned kubectl child until authenticated startup completes; normal stream lifetime remains independently bounded. A delayed timer callback cannot expire an already completed startup.
- The operator side of `StdioSocket` limits marker waits and partial writes by the same remaining time. A full local marker write leaves the budget active: the pipe cannot acknowledge remote receipt. The holder side cannot complete the operator's budget.
- `OperatorHolderConnection` accepts that same budget only for the selected runner. TLS handshake and framed purpose-token authentication consume the existing allowance. Only after those checks and the ready-frame send succeed does it complete the startup window; later session limits remain separate.

The initial marker-only implementation passed local tests but could have stopped timing while kubectl still held queued bytes. Review exposed that gap. Completion now follows authenticated runner startup rather than a local pipe write. This does not acquire writer credentials, verify denial barriers or complete the deployment lifecycle. State transitions use a reentrant lock, so concurrent failure cannot be overwritten by completion.

## Preserve unresolved state

Expiry or partial attachment does not authorize a new Pod, Secret, action, attachment or session. Failure closes owned local streams and children; remote objects, the retained catalog and original journals remain available for reviewed reconciliation. No automatic remote cleanup or restart is introduced.

These are cooperative deadlines: configured waits are reduced and late continuation refuses. The budget cannot interrupt arbitrary database or operating-system calls. HTTP phase timeouts are set before consumption; a later blocking chunk can overrun the remaining window and is rejected afterward. AWS metadata construction keeps its existing bounded SDK waits and rechecks the startup budget between calls. Actual EKS startup timing, kubelet mounts and holder authentication still need a separately reviewed live installation and evidence.

The retained generation-two service still has no deletion action. Its missing historical Terraform ServiceAccount pin remains unknown; current observations do not manufacture an earlier record. Final counts, source identities and results belong in the [evidence index](../evidence/service-deletions/README.md). No new VPN is required. Owner screenshots/video remain deferred until the final flow is ready, with an explicit capture reminder then; VoiceOver remains pending. Final shared teardown requires fresh explicit approval.

## Verification boundaries

The [local receipt](../evidence/service-deletions/holder-startup-window-check.json) records 2,942 passing unit cases, including 84 new cases, with 523 PostgreSQL cases excluded. Real local pipes, owned test children, TLS and signed test tokens combine with simulated cloud/catalog/TokenReview responses. Initial permission, fixture and collection errors remain preserved. These counts overlap; controlled clocks establish behavior rather than a measured production duration.

The separate [committed-source catalog check](../evidence/service-deletions/holder-startup-window-retained-check.json) still observes generation two present and no original deletion action. The proposal refuses before image or startup-budget selection and makes no cloud request or catalog write. It does not establish live EKS startup. Final hosted results belong in the evidence index.

[Hosted run #105](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40616871653) separately passes 3,465 Python cases, including 523 disposable PostgreSQL cases, plus 49 Terraform mocks, six application-container checks and 22 holder-image checks. The [source receipt](../evidence/service-deletions/holder-startup-window-source-run.json) verifies the original report identities, complete 382-file input tree, twelve critical hashes and all report input maps. This verifies the committed implementation with isolated/simulated services; it installs no live holder.
