# From a commit to a public address

October 15 and 16, 2026. Each step was tried alone first, with a program that is killed or a write that comes too late.

| Step | What was tried | Result | Report |
| --- | --- | --- | --- |
| Tests on GitHub | The same code, started by a push and by hand | Passed twice, in 138 and 143 seconds | [Push](push-run.json) · [By hand](manual-run.json) |
| Publish the image | From `main`, and from another branch | 10 of 10: AWS refuses the other branch, and the role can neither read nor delete anything else | [Check](publisher-check.json) |
| Accept the image | The program ends right after it has saved the result | 17 of 17: found again, and another checksum is refused | [Check](build-result-check.json) |
| Write the version into Git | The program ends right after the push | 18 of 18: found again, without a second commit | [Check](git-publication-check.json) |
| Start it with Argo CD | A Pod is taken away, the number of copies is changed by hand | 19 of 19: repaired after 33 and 7 seconds | [Check](aws-delivery-check.json) |
| The public address | The Pod is replaced, then the service is taken off the address | 20 of 20: it answers again after 19 seconds, and at the end nobody answers | [Check](public-routing-check.json) |
| Change the app in the cluster, on one machine | An old and a late write | 21 of 21: both are refused | [Check](application-writer-check.json) |
| Prove that it runs, on one machine | Three programs are ended, one after the other | 18 of 18: the same request finishes | [Check](endpoint-completion-check.json) |
| Look at the cluster | The right to look is taken away | 17 of 17: refused at once | [Check](application-observer-check.json) |
| Everything in one request | From the request to the proof | 9 of 9, after several corrections on the way | [Check](aws-completion-check.json) |

After each try on AWS, a second look made sure that nothing was left: [image](publisher-cleanup-check.json), [result](build-result-cleanup-check.json), [Git](git-publication-cleanup-check.json), [Argo CD](aws-delivery-cleanup-check.json), [address](public-routing-cleanup-check.json), [everything](aws-completion-cleanup-check.json).

## What failed first

| Step | Reason | Report |
| --- | --- | --- |
| Publish the image, twice | The check compared two ways of writing the same rule, and then the sign-in was probably sent in a form that AWS does not take | [First](initial-publisher-check.json) · [Second](branch-publisher-check.json) |
| Write the version into Git | The check asked for a change of status that is not allowed | [Check](initial-git-publication-check.json) |
| Start it with Argo CD, twice | The check saw the old and the new Pod at the same time, and then a start on GitHub was never confirmed | [First](initial-aws-delivery-check.json) · [Second](dispatch-aws-delivery-check.json) |
| The public address | The refusal was right, but the check looked for the word with a capital letter | [Check](initial-public-routing-check.json) |
| Everything in one request | Wrong settings for Temporal and for the worker, and a deletion in the wrong order | [Temporal](aws-completion-initial-failure.json) · [Worker](aws-completion-worker-configuration-failure.json) · [Order](aws-completion-cleanup-order-failure.json) |

Ten original pictures are in [screenshots](screenshots).

**What this does not show:** HTTPS, and a request without somebody who helps. The [newest reports](../aws-install/README.md) show the second one.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/continuous-delivery/README.md)
