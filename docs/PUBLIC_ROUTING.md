# Public application routing

Terraform owns the public load balancer and its network access. A restricted Kubernetes controller keeps the target group pointed at the current application Pod. A Pod replacement changes its address; a fixed address in Terraform would become stale.

The first route serves the generated sample application's health and version endpoints over HTTP at an AWS-generated hostname. Do not send credentials or confidential data. A custom domain is unnecessary for this experiment. TLS, platform API access, identity administration and Argo administration are outside this route.

## Ownership and permissions

`infra/routing-controller` holds six retained resources: an IAM boundary, role, inline policy, one EKS Pod Identity association, and two TCP 9443 webhook rules between the selected control plane and worker security groups. Shared deletion is blocked. Final shared removal requires explicit owner approval.

The registrar can read regional routing metadata and register or remove IP targets only in `idp-public-*` target groups tagged `Project=idp`, `ManagedBy=terraform`, `Cluster=idp-development`. Its boundary denies other AWS authority. It cannot create a load balancer, change security groups or access Terraform state. The node role still pulls images; application Pods receive neither this identity nor an API token.

The registrar runs in `idp-routing`, watching `idp-apps`. Its Kubernetes permissions allow reading workload discovery, updating TargetGroupBindings and status, and writing its exact leader lease and events. It cannot read Secrets or change application Services, Pods or RBAC. Only its own TargetGroupBinding validation webhook is registered. The operator creates the TLS Secret; the process reads the mounted files. The certificate lasts 90 days and needs reviewed rotation before expiry.

`infra/routing` holds eight disposable resources per service: frontend security group, public TCP 80 ingress, frontend-to-node TCP 8080 egress, matching node ingress, ALB, two IP target groups, and HTTP listener. One target group is the real route. The other deliberately has the wrong Cluster tag for a negative permission test. Terraform and the reviewed source are the operator's authority; this is not yet a developer-facing routing workflow.

The route's NetworkPolicy adds application TCP 8080 ingress from the two selected ALB subnets. The combined fixture also temporarily allows one labeled internal HTTP probe through separate policies. Kubernetes combines allow rules across policies selecting a Pod; review that entire set when assessing effective access. The registrar can reach DNS, the Kubernetes API, the EKS Pod Identity agent and public AWS HTTPS endpoints. Its webhook accepts TCP 9443 only from observed control-plane interfaces. Interface replacement requires a fresh selection and policy review. AWS instance metadata remains outside the permitted traffic.

## Prepare and review

From the project directory:

```sh
make routing-prepare
.venv/bin/python scripts/operator_terraform.py plan --profile routing-controller
```

Preparation reads the retained cluster and exact foundation backend. It writes selected network identifiers privately. Planning checks the exact resource set, trust, boundary, ports, tags and references, and rejects untracked identity or named-route collisions. Review the saved plan checksum and six create/no-op actions. Apply that exact checksum:

```sh
.venv/bin/python scripts/operator_terraform.py apply --profile routing-controller --checksum <reviewed-plan-sha256>
make routing-install
make routing-install-review
```

Do not substitute a new plan after approval or remove a stuck state lock. An interrupted writer must be reconciled first. Operator state has versioned storage and verified private recovery copies. Installation requires committed source and the exact pinned upstream manifest and image digest in `deploy/aws/routing-lock.json`.

## Evidence and limits

Installation verifies controller readiness and the reviewed permission configuration. A separate actual experiment must establish registered healthy targets, an external HTTP response with the exact service/generation/baked source, denial on the wrong-tag group, Pod replacement, target withdrawal and owned fixture cleanup. Do not infer public availability from a Ready Deployment or a successful Terraform apply.

Capture evidence only after the actual report is complete. Clear Terminal, run the supplied review target, use Shift–Command–4 on the output, and save the original at the requested evidence path. Do not include AWS console account details, credentials, raw controller errors or signed image URLs. Raw diagnostics stay under `.local/`.

An ALB adds hourly, capacity-unit, public IPv4 and possible data charges. AWS bills a partial ALB hour as a full hour. Short experiments still have a cost. Credits offset eligible billing; they do not stop resources. The $8/day threshold is a review threshold, not a hard spending cap. The shared registrar uses the existing worker's capacity. Disposable routing cleanup does not authorize final shared teardown.

References: [TargetGroupBinding](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/targetgroupbinding/targetgroupbinding/), [controller configuration](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/deploy/configurations/), [ELB IAM actions and resource conditions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_elbv2.html), [load balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/).

## Run the disposable experiment

After the registrar is Ready and GitHub Verify passes for the exact current source:

```sh
make public-routing-check
make public-routing-review
```

This intentionally creates and removes its own sample service fixtures, including eight route resources. It also exercises the actual hosted publisher, immutable build admission, Git recovery, AWS application isolation and earlier failure checks. It preserves the retained working environment. Run it with the selected operator and local dependencies; the source and current intent must remain consistent throughout.

A journal marks the route active before creation. A failure keeps that original selection and blocks normal fixture cleanup. Inspect the original Terraform process/state, Application, bindings and target groups; do not start another fixture, force-unlock state, delete a finalizer or overwrite an unknown result. A single successful test does not establish every interrupted routing writer case.

The review command only reads the saved result. For an original screenshot, clear Terminal with Command–K, run `make public-routing-review`, then use Shift–Command–4 on the output. Save it as `evidence/continuous-delivery/screenshots/public-routing-checks.png`. Review its pixels against the exact saved source, fixture/service/operation IDs, original interval, check counts, digest, endpoint response and limitations before publishing. A screenshot of reopened output is not a new endpoint measurement.

## Actual public routing result

Source `546259ff17dcdc808bf283ef9dcfe6cd20c0f7bc`, fixture `d4b8cc0a20a0`, service `8926fe8b-9b2d-4ae6-9f53-688041e74ade`, operation `841bcbc7-c60d-45e2-9383-141f7e6b2457`. Original interval: 2026-10-16T00:26:51.716338+00:00 through 2026-10-16T00:39:20.746993+00:00. The completed experiment passes 20/20 overall, 8/8 Git, 12/12 AWS and 12/12 public-routing conditions. Groups overlap and must not be summed. The separate read-only inventory passes 34/34 cleanup/retention conditions.

The external ready/version responses match generation 1, service ID and `build-546259ff17dc`. The current Ready Pod is the healthy IP target on port 8080. An actual registration attempt by the selected assumed role is denied on the matching-name, wrong-Cluster-tag group. Secret/RBAC reads and Service creation by the registrar are also denied. A deliberately deleted Pod is replaced with a different UID, the current target is healthy, and a new public response matches the admitted image. The address-change observation is `true`; replacement identity is checked separately.

| Measured interval | Seconds | Boundary |
|---|---:|---|
| Route preparation to verified public response | 194.204042 | Before operator plan/init/apply through current healthy target and external ready/version checks |
| Public Pod-loss recovery | 19.379452 | Before the UID-selected Pod delete through replacement UID, current target and fresh matching response |
| Binding removal to empty AWS target group | 17.072586 | Before the UID-selected binding delete through an actual empty target-health response |
| Whole fixture | 749.030655 | Operator preparation, hosted publication, admission, Git recovery, AWS checks, routing and disposable cleanup |

These are single guided observations. Manual effort, a comparable manual baseline, actual charges and continuous availability remain unmeasured. The route interval starts after build and application startup; it is not total developer provisioning time.

TargetGroupBinding deletion completes its finalizer, removes all targets and produces a real HTTP 503 from the remaining listener. The owned ALB, two target groups, frontend security group, node backend rule, both bindings and route NetworkPolicy are absent afterward. Empty versioned route state and exact private backups remain. The publisher's owned images/repositories/role/secrets/branches/database and AWS application fixture are also removed.

The shared registrar and six-resource identity/webhook state remain retained with the working cluster, Argo and original read-only Git key. AWS created its ELB service-linked role during the first routing apply; it is recorded and retained as a shared AWS-managed dependency. Final shared teardown remains subject to explicit owner approval.

The first install stopped on optional cert-manager discovery. Its original failed report is preserved beside the corrected CRD-selector installation. GitHub's actual source verification passes 523 Python tests, 49 Terraform mock cases and six container conditions; original archive digests and source are authenticated. The original routing source also has its separately preserved 516-test CI receipt. These checks do not complete the developer lifecycle. Durable unattended Application coordination, workflow completion, subsequent release and developer deletion remain next, before optional database or portal work.

The [original summary capture](../evidence/continuous-delivery/screenshots/public-routing-checks.png) is reviewed against this exact source/report, IDs, results, responses, intervals and all four limitations, then published unchanged. [Capture metadata](../evidence/continuous-delivery/captures.json) records its original hash/dimensions/file time, report hash, renderer checksum and privacy review. File time is not independently verified capture time. `make public-routing-review` reopens the completed report; this capture establishes no fresh deployment, new timing sample or live inventory. The five earlier image/report pairs remain unchanged.

## Preserved observer failures

The first public fixture, `3bc12b343fda`, returned the intended external release but stopped when the Service-create probe matched uppercase `Forbidden` while kubectl returned lowercase `forbidden`. The original API request was denied. Source `c8df4b9` corrects the observer and has its own 521-test CI receipt.

Reconciliation on that original route repeats the correct permission checks and verifies actual wrong-tag registration denial and different-UID Pod replacement. It then fails an immediate empty-target assertion after the binding disappears. The earlier nonempty target response body was overwritten by a later read, so its exact state is unknown. Later actual reads establish empty groups and HTTP 503, followed by explicit UID-selected fixture cleanup and 34 independent absence/retention checks. These are separate observations; both original failures remain failed.

Source `546259f` adds a bounded empty-group wait and retains timestamps and selected target states during polling. Its fresh fixture uses new identifiers and completes all expected checks. The original no-op route refresh and assisted cleanup are not a fresh provisioning sample or proof of automatic interrupted-writer recovery. Final shared teardown remains unapproved.

AWS's ELB service role was absent before the first routing apply and present afterward. Automatic creation is consistent with [AWS's documented load balancer or target-group behavior](https://docs.aws.amazon.com/elasticloadbalancing/latest/userguide/elb-service-linked-roles.html); no CloudTrail creation event was imported. It remains retained with the shared environment.

The separate `public-routing-retention-comparison.json` passes four comparisons: original shared provider state bytes, registrar role ID, registrar state bytes, and all five prior image/report hash pairs remain unchanged. The fresh withdrawal trace records draining targets before the actual empty response; the earlier failed response body remains unknown.
