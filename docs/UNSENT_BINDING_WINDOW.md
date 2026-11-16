# Prepare a bounded successor window

The separate reservation/delivery integration is fully verified at `70c7d49`: **4,947 Python tests, 49 Terraform mock checks and 28 container checks**, matching 474 source inputs. Its [CI run](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43743861961) and [exact-source receipt](../evidence/aws-rebuild/writer-startup/unsent-binding-integration-source-verification.json) are retained.

Driver source [`fb007b7`](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/fb007b7d0392b172522ae837fee9b65cb7206999) passes **137 related clean-source regressions**, including nineteen new driver cases and one concrete controller-release case. Lint/formatting pass for 379 files; both auxiliary drivers pass separate lint/format checks. The four committed input hashes match the tested snapshot. Its [own normal CI passes](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/43769276151): **4,967 Python / 49 Terraform / 28 container checks**, matching 476 source inputs. The [exact-source receipt](../evidence/aws-rebuild/writer-startup/unsent-window-source-verification.json) retains the complete reports, artifact digest and source archive. Initial fixture and restricted-network test reports remain preserved. [Local evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-window-local.json).

## Driver behavior

`unsent-binding-window.py` provides separate `review` and `run` entries. It reuses the existing native preparation, credentials, TLS, GitHub, storage and cache adapters through an explicit unsent-recovery mode. The original driver remains available for historical review; its consumed execution cannot be replayed.

Review validates the retained parents and their deterministic paths, checks a verified source receipt and fresh native resources, then writes an unapproved scope outside the canonical execution directory. It creates no execution claim, publisher job, helper configuration or cache update. The cache proposal has fresh request tokens in a distinct private directory; both approval and execution records remain absent.

Run requires an exact new scope and an explicit owner approval before opening native preparation. It checks the published driver bytes, repeats native preparation and compares the full scope. Only then can it exclusively create the canonical execution directory and one execution claim. An existing or uncertain claim stops the attempt; there is no automatic retry or alternate directory.

The bounded operations preserve the original empty coordinator directory and original helper. They create only the separately derived delivery journal and reservation, keep the concrete delivery lease open through release, and pass the recovery capability into the original controller. The unchanged bounds permit one private holding job, one helper configuration, four credential samples, service-only baseline/denial probes and three service-only deny policies, with temporary cache disablement/restoration. The policies would block that service's publishing/infrastructure work and remain afterward. No permission grants, proof admission, helper replacement, application removal or shared teardown are included. Restoration follows the existing owned-update rules; an uncertain update stops for review.

## Fresh read-only intake

The November 15 intake uses the fully verified integration archive. It confirms the same Pending/unstarted helper, exact configuration Secret absence, unchanged empty new operator directory and absent claim, retained unsent reservation, failed historical holding job, no service denies and a Healthy/Synced application. The credential agent is Active/Ready with default configuration at generation 23. All 116 original pins, 84 historical files and 25 catalog table snapshots match; no holding job or cloud write is created.

A separate file-only review holds 136 files and three directories, verifies all eighteen partial-attempt pins, and confirms the three planned successor paths remain absent. All 418 retained runtime source inputs match. Two fresh cache request tokens are prepared locally with approval/execution absent; neither request is sent. [Sanitized intake and custody evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-window-native-intake.json).

The intake is evidence of what was observed at that time. It grants no execution authority. The new driver requires intake associated with its selected verified source and repeats the actual native checks before review and execution. Its own full source verification must finish before the final native driver review; the older integration receipt cannot verify the new driver.

## Passed final read-only review

After full driver CI passes, a second fresh native intake uses that exact 476-input source archive. The verified driver's `review` entry then passes its complete source, helper, resource, delivery ancestry, cache and catalog checks. The scope is recorded outside the canonical execution directory with `approved: false` and `execution_claim_created: false`. All 136 retained file handles and three directory checks pass again; all candidate paths remain absent and the original operator is still empty/unclaimed. [Final read-only evidence](../evidence/aws-rebuild/writer-startup/unsent-binding-window-read-only-review.json).

## Prepared scope for owner review

Scope: `0fb6f2284ad9601299fca7dece35e1ddc4538cf1cfa9012d1d1cc930ef97dbe1`.

This would permit exactly one bounded verification attempt for `demo-team/release-75070aaa68ca`: reuse the original helper, initialize its original empty coordinator through the reviewed preparation, create a separate configuration reservation/Secret and one private GitHub fetch-secret/holding job, use bounded private S3 delivery, collect four credential samples, perform service-only ECR baseline/denial and read-only state probes, and install/test three service-only deny policies. It also temporarily disables/restores shared credential caching through two rollouts. Rollouts may briefly interrupt new credential requests; the deny policies remain afterward and block that service's publishing/infrastructure work. Failure stops without automatic retry and may retain partial state; uncertain cache updates require separate review under the existing restoration rules.

No helper replacement/deletion, permission grant, SQL proof admission, application removal or shared teardown is included. The old consumed scope and approval cannot be reused. Any execution must first receive a new explicit owner approval for this concrete scope, then repeat the verified driver's current checks and match the full review before one exclusive execution claim.

Preparation and read-only review are complete. No live retry or teardown is authorized, and no approval/execution record has been created. Final portal screenshots and video remain deferred until the intended live checks finish.
