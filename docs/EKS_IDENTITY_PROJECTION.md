# Match the observed EKS credential projection

The approved native window updates the existing Pod policy to generation two and observes clear type checking. The exact-holder server dry-run is then denied before Pod creation. The failed window remains recorded; no Pod, Secret, IAM/RBAC grant, writer proof or resource deletion occurs.

Read-only diagnosis compares the deployed policy with the existing original runner Pod. Two injected values differ from the synthetic model:

| Field | Earlier expectation | Actual original runner |
| --- | --- | --- |
| Credential-token mount | Directory with a trailing slash | Same directory without the trailing slash |
| Requested token lifetime | Exactly 86,400 seconds | 82,346 seconds |

These are observed contradictions, not a claim that the generic admission error identifies every failed subcondition. The independent fixture retains the actual projection fields without token bytes or credentials.

## Keep the acceptance window narrow

The corrected generator uses the observed canonical mount and accepts a requested **79,200–86,400 seconds** for only the EKS credential-token projection. AWS's maintained webhook [defines those default jitter bounds](https://github.com/aws/amazon-eks-pod-identity-webhook/blob/master/pkg/constants.go) and [samples within them](https://github.com/aws/amazon-eks-pod-identity-webhook/blob/master/pkg/handler/handler.go). This corroborates the chosen policy window; it does not establish the managed control plane's exact build or promise future provider behavior. An out-of-range value still refuses.

| Token | Audience | Requested lifetime | What it is for |
| --- | --- | --- | --- |
| Holder purpose | Original-action-specific `urn:idp:writer-holder:…` | Exactly 600 seconds | Authenticate the intended holder to the operator |
| EKS credential projection | Exactly `pods.eks.amazonaws.com` | Bounded 79,200–86,400 seconds | Authenticate the Pod to the EKS credential agent |

The audience, file path, file mode, source count, read-only mount and other Pod settings remain exact. Requested projection lifetime does not set the lifetime of AWS role credentials. Existing session and purpose-token checks are unchanged.

Selection validates the observed bounded value and keeps its **exact raw definition pin**. It does not replace the observed lifetime with 86,400 or discard it from the hash. The admitted-spec helper requires the actual observed value when independently reviewing the later Pod. The retained executable image's 44 inputs remain unchanged; this correction affects operator-side admission/selection code.

## Improve the evidence

The earlier synthetic tests constructed provider fields from the same constants as the implementation. They therefore repeated the incorrect assumptions. A new captured-field regression fails on the old validator and passes after correction. Boundary, wrong-audience/path, extra-projection and purpose-token cases preserve the security checks. The isolated local API probe adds both bounded positive cases and five negative cases; all workload submissions remain server dry-run.

The existing generation-two policy remains in place during diagnosis. A corrective policy proposal and completion of the already approved unstarted-Pod setup need a fresh reviewed scope before another stored update. Original policy observations, the failed window, current ServiceAccount evidence and creation histories are preserved. No shared teardown is authorized.


## Corrective window prepared for review

The corrected source passes **3,054 local units**, including 23 new cases, and an overlapping 106-case focus. Its actual isolated local API probe passes **45 conditions**, including the bounded lifetime cases, unchanged ordinary runner controls and five new denial cases. Ten exact owned test objects are removed; its empty test Namespace is retained, and all workload creates use server dry-run.

The real EKS corrective review passes server policy schema dry-run. Only the existing holder predicate changes; the ordinary runner expressions, binding, Job policy and exact already-approved Pod request body are unchanged. The stored generation-two policy remains untouched during this review.

Proposed policy spec SHA-256: `431c183cbffb86d1d3544082a942870580fe7a8d8d9c9d6dd14678155c335e4e`.

Corrective review SHA-256: `d3dcb6fb497f70e335162b02182fdc007d3ce000f09a3720a42b6c86a7739dfe`.

The proposed window performs one corrective update to the same existing policy, then completes the still-unexecuted, already-approved creation of one scheduled Pending holder Pod. Its required configuration Secret stays absent; no holder process may start. No Secret, IAM/RBAC grant, writer proof, resource deletion or shared teardown is included. A failure preserves the original failed window and this separate corrective attempt without automatic replay or cleanup.


[Hosted source verification](../evidence/service-deletions/holder-projection-source-run.json) now passes 3,577 Python cases, 49 Terraform mocks, six application and 22 holder-image checks for source `87ab398d1e554738cd06d6f512168c5a5a277661`. All 389 archived inputs match Git and every report input map agrees. This is independent of the [45-condition local API probe](../evidence/service-deletions/holder-projection-api-check.json) and the [read-only real EKS corrective review](../evidence/service-deletions/holder-projection-correction-review.json). None of those checks performs the proposed stored correction.


## Account for the rest of the provider mutation

The separately approved range correction updates the same policy to generation three, with observed clear type checking. The exact holder dry-run is still denied, so that attempt stops before any Pod or creation-journal directory exists. Preserve both failed execution records; do not replay either controller.

Further read-only probes are also denied when the projection is supplied explicitly. The original runner reveals two more contradictions with the model: `eks.amazonaws.com/pod-identity: enabled` is added to labels, and the credential volume is **first**, before the submitted volumes. AWS's [maintained mutation code](https://github.com/aws/amazon-eks-pod-identity-webhook/blob/master/pkg/handler/handler.go) corroborates both operations. These observations do not identify every possible failed conjunct or establish the managed service's exact build.

The corrected rule requires the exact provider label and exact captured volume order. The submitted request remains unchanged; only its expected admitted definition changes. The creation acknowledgement now expects that provider label too, retaining the actual CREATE-time definition pin. Secret acknowledgement rules remain unchanged.

Scheduling is a later boundary. The original runner also carries region and zone labels. Kubernetes documents that [PodTopologyLabels copies those labels from the assigned Node during binding](https://v1-36.docs.kubernetes.io/docs/reference/access-authn-authz/admission-controllers/#podtopologylabels). The CREATE rule requires no topology labels. The scheduled-Pending selector permits only the reviewed regional pair, preserving both values in its raw definition pin; the installer separately compares them with the actual assigned Node. Other labels still refuse. CREATE and scheduled definition pins can therefore differ while retaining the same acknowledged Pod UID.

A new captured-field regression initially fails against the earlier model. Negative cases cover missing/wrong provider labels, extra/action labels, incomplete or foreign topology labels, incorrect volume order and changed CREATE-acknowledgement metadata. The final focus passes **200 checks**, including real local HTTPS with simulated cloud replies. Initial restricted-loopback failures and the earlier acknowledgement mismatch remain retained separately. The retained executable image's 44 inputs are unchanged; this is an operator-side correction. Full-unit, isolated API and hosted results are recorded independently.

## Provider mutation correction prepared for review

The real EKS read-only review verifies the same generation-three policy, unchanged binding and current ServiceAccount, absent holder Pod/Secret names and absent creation directory. The proposed policy passes server schema dry-run. It changes only the existing holder predicate; ordinary runner expressions, Job policy and originally reviewed Pod request body remain identical.

Proposed policy spec SHA-256: `57ac207cef7332c9732ff06de136b834ce2d355b4dc057ad0df010aeaccba641`.

Review SHA-256: `85da8208a1b60415de9c9cd6ad7597c86dcd334299f063e5c85378d4a9681cc4`.

The proposed window performs one conditional update to the same policy, checks actual positive and negative dry-runs and their admitted fields, then creates the previously unexecuted single holder Pod. It stops at scheduled Pending, independently matching the Node and never-started definition, with the required Secret still absent. A bounded wait can repeat only non-persistent admission probes while caches converge; no stored update or creation is automatically retried. Failure preserves the new attempt and both earlier windows. No Secret, IAM/RBAC grant, writer proof, resource deletion or shared teardown is included. This proposal is unapplied.


[Final local verification](../evidence/service-deletions/holder-mutation-check.json) passes **3,070 units**, including 16 added cases and the overlapping 200-case focus, with 523 PostgreSQL integrations excluded. Ten critical hashes and all 389 final source inputs are retained. [Actual generation-three attempt](../evidence/service-deletions/holder-projection-native-attempt-check.json) and [fresh read-only review](../evidence/service-deletions/holder-mutation-correction-review.json) remain distinct from those source tests.


The [actual isolated API probe](../evidence/service-deletions/holder-mutation-api-check.json) now passes **49 conditions** at committed source `72b79c8498aa8159603fe82ecd7462a99ab0c6b8`, with simulated EKS injection and IAM usernames. It covers the corrected exact provider label/volume order, four added denials and preserved ordinary runner controls. All workload submissions are server dry-run; ten exact owned fixture objects are removed while their empty Namespace is retained. This establishes local API enforcement of the model, not actual EKS holder admission. [Hosted run #110](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/40874616155) is in progress; no successful hosted result is claimed yet.


[Hosted verification](../evidence/service-deletions/holder-mutation-source-run.json) completes successfully: 3,593 Python cases, 49 Terraform mocks, six application and 22 holder-image checks. The 389-input source archive and all original report checksums agree. The earlier in-progress statement describes the preceding dated checkpoint. This satisfies the owner's hosted-verification condition before the separately approved live window; its actual result remains a separate observation.


## Actual unstarted holder installed

After the owner's fresh scoped approval and successful hosted verification, one existing-policy update reaches generation four with clear type checking. Actual EKS positive and changed-argument negative dry-runs pass; the unchanged original Pod request is created once and its returned UID is acknowledged. [Independent readback](../evidence/service-deletions/holder-native-installed-check.json) verifies the same selected definition, scheduled Pending status, never-started process, matching Ready main Node topology and absent required Secret. The creation journal's Secret slot remains unprepared. Both earlier failed windows stay byte-for-byte unchanged.

The approved stop is reached. No Secret, IAM/RBAC grant, writer proof, resource deletion or shared teardown occurs. Actual source/client/runtime assembly, private profile delivery, held credential acquisition and writer barriers remain separate unfinished work. Scheduled Pending is installation evidence, not running readiness or effective permission proof.
