# Connect the original resource readers

`OriginalWriterResources` connects the existing publisher and runner policy adapters, identity-state reader and complete cluster-association collector to the retained operator identity. Selection performs reads only. The original catalog must already expose its current AWS writer action; this component creates no action, parent history, workflow, Secret or holder.

The optional [connection-pool adapter](WRITER_READ_CONNECTIONS.md) keeps those validators and the original one-shot CLI write path, while reusing fixed original-account SDK clients for fresh reads. The preview can opt in with `--connection-reuse`; it reports SDK reads and selection time separately from CLI command counts. It creates no recovery capability for an incomplete operator.

## Select from real sources

The check authenticates the actual caller, reads the two exact service roles and original ECR repository, collects the current versioned identity state twice between absent-lock reads, and checks the complete configured-cluster Pod Identity association inventory. The existing `target` and `runner_target` validators compare role/repository incarnations, Terraform identities, boundaries, trust and associations. Publisher IDs and repository birth also match the original catalog ownership plan.

```text
.venv/bin/python scripts/writer_sources.py --check \
  --aws-executable <reviewed-resolved-absolute-path> \
  --aws-sha256 <reviewed-installed-binary-sha256>
```

The command has no apply mode. It reports digests and logical CLI command counts, never credentials or raw Terraform state. Exit two means the original action is not ready; exit one means a read or validation failed. Every result keeps runtime readiness false. The first actual working-tree preview passes all resource selections in **33 logical CLI commands**, without policy writes, grants, holder startup or proof. CLI-internal HTTP request counts remain unobserved; a later committed-source check is separate evidence.

## Keep the identity explicit

The transport uses the same `RetainedAwsIdentity` as the original Kubernetes/operator clients. Each child receives only the frozen static credentials, selected region, fixed AWS endpoint and explicit null configuration/credential files. Ambient profiles, endpoint overrides, proxy settings and SDK data paths are absent from that child environment. Credential issuance commands and unrelated resources refuse before launch. Tool bytes, private identity inputs and the current original action are rechecked around requests. A tool hash identifies the installed bytes; it does not independently establish their distribution provenance or every linked dependency.

State downloads use owned private temporary files, enforce encryption/version/length metadata and feed the existing duplicate-key/state validator. The complete state/lock read sequence is unchanged. Missing locks and missing state are distinct outcomes. This read is neither a Terraform reservation nor a lease over later mutations.

## Preserve the existing write boundary

The factory can supply a `WriterBootstrapSources` bundle to the existing original operator. Its APIs remain unable to write until explicitly bound to that same open operator and source bundle. Only the three exact existing fence policy requests are supported, and each requires its corresponding original child record to be dispatched. The ordinary controller still owns durable intent, reconciliation and restart behavior. The transport also consumes an in-memory send slot before launch; that extra slot is not a replacement journal.

A read-only selection is not approval for those policies. The check never opens the operator, binds a writer, dispatches a workflow or issues an expiring capability. Initial selection rejects pre-existing fences; it cannot create fresh targets to replace an existing operator's histories or lost held credentials. Actual policy enforcement, accepted-work reconciliation and continuous native handoff remain separate requirements.

## Keep the verification holder in the complete inventory

The operator HTTP client adds only the original namespace's unfiltered Job and Pod collection GETs. Queries, sibling namespaces and generic writes remain refused. `RunnerDrainReader` retains the complete lists.

When the original operator checks runner work, it supplies its exact `PodStdioHoldingReader`. The validator freshly checks that reader before and after inspecting the inventory, matches its action-specific name, UID and full definition pin, and distinguishes that one live verification process from the completed original Job Pods. It does not remove it from the raw evidence or call it terminated. A label, guessed name, replacement UID, changed definition, extra orphan or plain uploaded assertion cannot obtain this distinction. A Pending holder still refuses readiness.

The original 30-second freshness checks and permission-effectiveness requirements stay intact. These resource/inventory connections do not assemble the live profile/session orchestrator, install a Secret or complete lifecycle proof. Owner portal captures/video remain deferred; final shared teardown requires explicit approval.


## Read native typed lists without inventing evidence

The first actual complete-namespace read exposes another fixture assumption: EKS returns typed `JobList`/`PodList` envelopes whose nested items omit `kind` and `apiVersion`. The initial helper refuses; its output and decoded raw response remain retained. The regression fails against the earlier reader.

`complete_list` now validates the envelope, completeness metadata and every explicit item type first. Only omitted item type fields are supplied in a copied working view. Explicit wrong or null types still refuse. The raw collected lists are unchanged and remain in the observation hash; an independently reviewed standalone Pod GET pin can therefore be compared using the envelope's verified type context.

The corrected actual read observes **one Job and two Pods**. It verifies the selected holder's same original definition pin and Pending state, then reaches the expected `writer_context_pod_not_running` refusal. This is successful collection and a deliberate readiness stop, not a passed drain or permission test. The read takes **4.054 seconds**, including its client setup and checks; it is a single observation, not a performance benchmark. No holder starts and no cloud resource is modified.


[Final local verification](../evidence/service-deletions/writer-resource-check.json) passes **3,118 units**, including 48 new cases and an overlapping 258-case focus, with 523 PostgreSQL integrations excluded. All 393 final inputs and twelve critical hashes remain retained. [Actual resource reads](../evidence/service-deletions/writer-resource-live-check.json) and [actual complete inventory/refusal](../evidence/service-deletions/writer-holder-inventory-live-check.json) are separate observations. The retained holder image's 44 inputs are unchanged; no new image upload or startup is performed. Hosted results are recorded separately.


The next [isolated image-check proposal](HOLDER_IMAGE_CACHE.md) uses the same existing node and exact published image to exercise `--help` before releasing the original holder's timed Secret. Read-only preparation creates no live object, grant or startup. The earlier resource and inventory checks are independent of this unapplied proposal.


[Hosted run #111](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40979640183) passes **3,641 Python / 49 Terraform mock / six application / 22 holder-image checks** at source `e637d5a56f933562d9a6a3cee848da491ff859b1`. The [source receipt](../evidence/service-deletions/writer-resource-source-run.json) verifies the original artifact digest, all 393 archived Git inputs, twelve local critical hashes and every original report input map. Its 258 focused-module cases include the 48 added cases and overlap local verification; 523 integrations use disposable PostgreSQL. Implementation hashes from both separate actual-read receipts also match this verified commit. Hosted checks perform no actual cloud change or holder startup.
