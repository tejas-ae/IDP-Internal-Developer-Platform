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
