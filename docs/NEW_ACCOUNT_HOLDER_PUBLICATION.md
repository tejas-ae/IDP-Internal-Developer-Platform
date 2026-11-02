# Publish the recreated-account holder image

The exact publisher update at `7b1f710` passes 4,031 Python cases, 49 Terraform mocks and 28 container checks, with all 415 Git inputs and original artifact digests verified. The 66 relevant new cases are included. A separate controller passes eleven isolated cases and actual read-only preflight. [Evidence](../evidence/aws-rebuild/holder-publication/README.md).

## Approved window (completed November 2, 2026)

For the existing reserved action `43863048-5c95-4cc6-b848-ed456dca07e5`, in the selected recreated account and `us-east-1`:

1. Recheck the original action, shared-catalog identity, operator, verified source, unchanged exported image and absent destination. Create a fresh private canonical plan only after owner approval; require it to match the already reviewed immutable proposal.
2. Create exactly one private action-owned ECR repository, `idp/holders/43863048-5c95-4cc6-b848-ed456dca07e5`, with immutable tags, AES256 encryption and the fixed ownership tags.
3. Obtain the existing operator's temporary registry authentication and invoke one Linux/amd64 image push with tag `source-b2603494bf9424be972fce05e36bf9bde3b11bc3`. Verify the returned repository/manifest/configuration, then independently read back the result.

The local OCI manifest is `sha256:1d57cd6a1a277d0149eb32a7407dd33189967cce8d1b28a75fe039b3d1a5c50e`; configuration is `sha256:0689de4c7bf67243b9b9ff556e3cc02cad078722742f2f2681f9c3e05b544ac7`. All eleven exported layers verify. Independent registry readback now confirms these exact manifest and configuration identities. The embedded image source remains the genuinely built `b260349`, with all forty-nine inputs unchanged; no replacement build is invented.

This window installs no Pod/holder, changes no IAM, admission or writer policy, creates no Kubernetes/GitHub Secret, admits no proof and removes no resource. Service/shared repositories and the current workload are outside its write scope. The reserved writer gate remains unproved. Final shared teardown remains separately unapproved.

## Freshness without replacing history

The private immutable proposal already fixes the target, source, image-report bytes and selection scope. It is not the short-lived canonical publication plan. After approval, the [one-use controller](../evidence/aws-rebuild/holder-publication/publish-window.py) performs fresh checks, exclusively claims its local window, calls the maintained publisher to prepare the canonical plan, compares every approved field and immediately publishes using that plan's review hash. The existing thirty-minute publisher limit still applies; no old plan timestamp is edited or renewed.

The [native proposal](../evidence/aws-rebuild/holder-publication/proposal-check.json) confirms repository absence, Docker single-platform push support, the complete exported content chain and the same original action, with all twenty-five catalog table row sets unchanged. At that preparation checkpoint, no canonical plan/attempt, registry authorization, repository or upload existed; the approved execution is recorded below. The [window review](../evidence/aws-rebuild/holder-publication/window-review.json) pins the exact private proposal and checked controller/test bytes.

The exclusive local claim and the publisher's durable repository/push dispatch records are one-use. Failure may retain an empty repository, uploaded image or uncertain partial state. Do not clear/replay the window, retry an unknown write, overwrite its plan or delete resources automatically. One Docker invocation can perform its own network retries; no single-wire-request guarantee is claimed.

Registry authorization stays in memory and an owned temporary Docker configuration, never in permanent Docker configuration, arguments, GitHub secrets or evidence. It carries the existing operator's registry permissions; the controller constrains its use to this one destination. It is a reusable credential until expiry; deleting the temporary file does not revoke the token. The registry authentication is necessary for this upload and is distinct from the unfinished publisher/runner writer-credential experiment.

## Approval boundary

The owner explicitly approved the frozen proposal at commit `c0880535e3ea14c76e32779e7ad979a431976375`. The controller executed once; this repository/create/upload approval and the earlier local-only approval are consumed. Do not rerun either window. Publication is a prerequisite for later holder/admission review; it proves neither holder authentication nor effective denial, native lock handoff or service removal. Final screenshots/video remain deferred.

## Actual execution and independent readback

November 2, 2026, UTC: fresh checks matched the unchanged approved proposal. The one-use controller created the fresh canonical plan, created the dedicated repository and invoked one successful Linux/amd64 push. Original proposal, plan, attempt, result and consumed claim remain private and intact. Registry authentication used only the temporary private configuration.

[Independent readback](../evidence/aws-rebuild/holder-publication/publication-verification.json) verifies the returned repository incarnation, ownership tags, immutable tags, AES256 encryption, absence of a repository policy and exactly one image with the exact approved tag. Returned manifest bytes hash to the approved digest and reference the checked configuration. All eleven remote layers are available with matching descriptor sizes; remote layer bytes were not downloaded and rehashed. One Docker invocation may contain internal network retries.

All twenty-five catalog table row sets remain unchanged from proposal through readback. The same original writer action remains reserved, with zero admitted proofs. No holder installation, IAM/admission/writer-policy change, resource deletion or shared teardown occurs. Next is a separate concrete holder/admission and fresh service-account identity-coverage review; publication alone establishes no running holder or effective writer denial.
