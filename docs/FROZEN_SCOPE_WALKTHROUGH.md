# One bounded writer verification attempt

This is the approval walkthrough for the existing `demo-team / release-75070aaa68ca` action in `us-east-1`. It grants no authority by itself. The exact scope remains **`e0c8361c799484692cce76b847583ba52220d6f54766f225fbaf576b9e8cf120`**; the verified source and core controller remain those in the [frozen entry guide](FROZEN_EXECUTION_ENTRY.md). Keep `main` pinned to source `d546ec2649c8fa6891e5b90c463c3e1675966f30`.

The owner subsequently approved entry `913bfb9` once. [Its observed attempt is now stopped and consumed](FROZEN_ENTRY_OBSERVED_RESULT.md), with default caching restored and the unstarted successor retained. The walkthrough below describes that historical approval; it authorizes no retry.

## What the attempt is intended to establish

The remaining writer test must observe both publisher and runner credentials before and after the service's write barriers. It checks actual allowed operations first, then the expected refusals under the barriers. A passing source suite or read-only permission review cannot supply these results. Successful execution still does not admit SQL proof or complete the project's remaining lifecycle acceptance.

## What approval would allow, in order

| Step | Work and limit | Practical consequence |
| --- | --- | --- |
| Recheck and claim | Reopen the original owners and reproduce the exact frozen scope. One outer entry, followed by the existing core preflight and execution claim. | The outer entry is consumed even if later reconstruction fails. No second launcher entry is automatic. |
| Replace the failed test helper | Conditionally delete its one owned configuration Secret before its one terminal Pod, checking exact UID/version and absence. Create one successor using the same verified image, namespace and service account. | Replaces only the reviewed failed validation helper; it does not remove the application or shared environment. Histories stay intact. |
| Prepare local delivery | Open one separate local coordinator/delivery branch under the original protocol. | This does not recover an old live lease or renew a consumed attempt. |
| Temporarily disable credential caching | One shared credential-agent rollout before credential verification. | New credential requests may be briefly interrupted. The original frozen cache request tokens remain unchanged. |
| Deliver and check credentials/barriers | One configuration Secret and one private GitHub fetch-secret/holding job with bounded private S3 transport; four old/later publisher/runner samples. Service-only ECR baseline/fixture work has sixteen planned allowed write operations; sixteen publishing probes then expect denial. State baseline and old/later probes are read-only. | Real GitHub/Kubernetes/S3/ECR writes occur. Install/test two service-role deny policies and one service-repository deny policy; all three remain afterward and block this service's publishing/infrastructure work. An unexpectedly allowed negative probe may write in that service repository and fails the test. Lost replies retain their original claims. |
| Restore default caching when owned | One restoration rollout, bringing the intended total to two shared-agent rollouts. | Restore only a matching, independently verified owned apply. An uncertain reply requires separate reconciliation; restoration success is not assumed. |

The bootstrap and four mailbox object identities are bounded by the original transport protocols. Object counts do not imply only four network requests. Exact send journals and independently observed responses, rather than a controller return or estimated total, establish actual effects.

## Time limits and failure behavior

Existing limits are unchanged: 240 seconds for Kubernetes release waiting, 60 seconds for startup charged from observed process start, 30 seconds for the peer handshake, 900 seconds for the session, 15 seconds per native request, 30 seconds for a cache update response and 720 seconds for the cache-controller process. These are protocol limits, not a promise of successful startup or a single total wall-clock limit. The previous retained-helper timing model does not measure actual successor scheduling, authentication or network variance.

Any mismatch, timeout or uncertain response stops and retains the original claims and partial state. The adapter attempts owned cache restoration only under its existing conditions. There is no automatic retry, deadline renewal, history cleanup, permission grant or proof admission. Failure may leave an unready helper, private configuration/job/objects or service-deny policies for explicit review.

## What approval excludes

Application-resource removal, shared teardown, new IAM/RBAC permissions, another helper/image, a second job or live attempt, SQL proof admission and cleanup of retained histories are excluded. Project acceptance still includes the remaining accepted-work reconciliation and ordered lifecycle/removal/recovery evidence. Those later operations need their own reviewed authorization where required.

Before asking for a decision, report the fresh read-only observations and any failed gate. Approval must identify the exact published entry commit as well as the unchanged scope and controller. Fresh checks run again at entry; a current read-only review never grants a live execution lease.

## Fresh read-only review: November 21

The authenticated review of corrected entry `f16c970629b0676f903d11d68ba9dab877d11901` passes at **17:06:31 UTC**. It reconstructs the complete frozen scope using the original account/profile, coordinator and six creation predecessors. It verifies the current Failed helper, exit code one and zero restarts; full acknowledged configuration in memory; Ready/default cache generation 25; original active workflow and eleven failed first-attempt jobs; service targets/fixture and absent service barriers. Non-persistent replacement and TokenReview permission reviews pass.

All **25 catalog snapshots, 162 retained pins, 418 runtime inputs, nineteen frozen files and 487 verified source inputs** match. The complete reader-fix CI run remains successful at the exact source. Execution hooks are blocked in this diagnostic process; approval, outer/core launch entries, execution claims and prospective child paths remain absent. No writer credentials, persistent cloud write, cache/policy change, resource deletion, proof admission or teardown occurs. [Original sanitized result and request counts](../evidence/aws-rebuild/writer-startup/frozen-scope-fresh-readonly.json).

The review takes 88.872 seconds, including local custody checks and authenticated metadata reads. **This is not a measured holder startup or handshake.** Five Kubernetes POSTs are non-persistent identity/access reviews; no holder TokenReview or credential minting is performed. Closing this diagnostic frame leaves no live execution authority. Entry will recheck current state under any later explicit approval and may still stop. Earlier 138-case evidence remains historical; the corrected supplemental suite has 142 local passing checks with simulated providers and no new full-source CI claim.
