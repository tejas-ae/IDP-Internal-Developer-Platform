# Restore default credential caching

Status: owner approved exact publication `b710070`; the one restoration update completed and independent native readback verifies default Active/Ready generation 19. This approval is consumed. This addresses the cache change from the consumed `e74e8793` window, not a new writer verification attempt.

The approved disable request timed out locally but AWS applied it successfully. Independent native reads find the exact add-on Active and same agent Ready at generation 18, with only `--max-cache-size 0` added. Read-only update history identifies one successful update in the original request interval with the requested configuration. The original unknown-response journal and stopped controller record remain intact.

The original controller requires its own returned-and-verified acknowledgment before restoration. Its guard stopped, so the separate recovery below requires explicit approval; the old one-use approval is not replayed.

## Exact prepared action

- Scope SHA-256: `e3d9efb2c3213af1e759c165dca50a56c6f11dea8f763aadce9d3a9364b52b6a`.
- Controller SHA-256: `a66941c785a00124f285790d61562e0517d61e4353a86a40df05736abc025f46`.
- [Prepared source](../evidence/aws-rebuild/writer-startup/cache-default-restoration.py); [native preflight](../evidence/aws-rebuild/writer-startup/cache-default-restoration-preflight.json). Full private request/resource identifiers remain in the owner-only proposal.
- One `UpdateAddon` call for existing `idp-development` / `eks-pod-identity-agent` in `us-east-1`, reusing the original never-sent restoration request: same version, `configurationValues={}`, `resolveConflicts=OVERWRITE`, original restoration token. No disable resend.
- Recheck exact identity, tool hashes, add-on identity/version, successful prior update, same daemonset UID, Ready generation 18 and otherwise unchanged spec. Any mismatch stops before sending.
- Save one exclusive separate restoration claim before sending; the SDK permits one attempt. Poll read-only for completion and verify default configuration, original daemonset spec and Ready generation 19.
- Preserve the original uncertain cache journal and stopped-window journal byte for byte. A separate result records restoration only.

One shared-agent rollout can briefly interrupt new credential requests. A missing response remains a consumed send and stops for read-only reconciliation; do not replay. Preparation validates all 460 imported source inputs, the exact SDK request shape and native preconditions. The prepared source compiles and refuses both optimized Python modes. This is not a full product-suite rerun or live restoration result.

No helper/Secret replacement, configuration release, GitHub job/secret, S3 delivery, writer credential/sample/probe/deny, permission grant, SQL proof admission, application removal or shared teardown is included. The writer verification window stays stopped.

## Actual restoration result

The owner explicitly approves restoration only. The published controller bytes and scope match; fresh native checks pass. One separate exclusive restoration claim and one SDK `UpdateAddon` call return an update ID. Read-only polling verifies success, then native inspection verifies default configuration, the original daemonset spec and Ready generation nineteen. A fresh-process readback independently confirms these postconditions.

The original unacknowledged application journal and stopped-window journal are byte-identical; they are not rewritten as successful. The separate restoration receipt resolves the operational cache state. The application remains Healthy/Synced. The same helper is Pending/unstarted with its Secret absent; all three service denies remain absent. All eighty-four history files, twenty-five catalog table snapshots and 418 active runtime inputs match. No writer retry, job, transport, credential sample, permission grant, SQL proof, application removal or shared teardown occurs. [Actual independent result](../evidence/aws-rebuild/writer-startup/cache-default-restoration-result.json).

No further live verification is authorized. Preserve the original stopped window and uncertain response, the completed restoration record and the pending helper.
