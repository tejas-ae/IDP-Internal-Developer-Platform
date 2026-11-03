# Collect writer evidence when it is needed

Prepared for separate explicit approval. The [previous attempt](SUCCESSOR_WRITER_WINDOW.md) consumed its approval and stopped before creating a configuration Secret. Its job failed, its cache restoration verified, and both failed delivery histories remain intact. This correction creates no replacement Pod or image.

## Timing correction

Runner observations expire after thirty seconds. Previously, Git/deployment reads ran after resource selection, making the selection stale before configuration rendering. Reusing that same selection after a potentially 240-second Kubernetes wait would also fail when constructing the runner fence.

The new controller completes Git/deployment work first, then collects genuine new resource evidence immediately before rendering the Secret. After the same Pod starts, another independent resource selection must match the reviewed identities, role policies, repository, state version, association and deployment. Both holders must remain identical. It then supplies that new bundle to the operator. No saved timestamp is rewritten, freshness guard widened or startup clock restarted. Authentication remains limited to sixty seconds from the native process start; the resource collection itself consumes that time and must stop on expiry.

The installed profile binds the original account, role and holder identities. Those values must stay equal across both collections; collection timestamps are observations, not replacement identities. New resource objects own their own read evidence and operator binding. The old objects and historical journals are never reset.

## Proposed live window

For the same original action and existing acknowledged Pod only:

1. Recheck original resource identities, unstarted Pod, missing Secret, empty operator history, both expired failed grants/jobs, all frozen source/tool/TLS inputs and the Ready/default generation-five credential agent. Hold both delivery ancestors under their maintained locks and exact hashes.
2. Temporarily disable credential caching, then restore defaults after a verified matching application: **two shared-agent rollouts**. New credential requests may briefly be interrupted.
3. Create **one** fresh private GitHub fetch secret/holding job, **one** immutable configuration Secret for the existing Pod, and bounded private S3 delivery: one bootstrap object and four mailbox keys. Retain both earlier jobs and delivery records. Use the maintained continuation path; do not reuse the failed recovery directory.
4. Run the corrected release/observation/authentication sequence, then collect **four** old/later credential samples. Perform real bounded ECR baseline/upload/manifest probes in the selected service repository; retain their artifacts. State baseline and denial probes remain read-only: no protected state write, lock or unlock.
5. Install/read back **two** service-role deny policies and **one** service-repository deny. Test sixteen publisher denials and two runner-state read denials, finish both holder sessions and retain their observations. Repository-step results exercise combined barriers, rather than independently attributing denial to the repository policy.

Failure preserves consumed sends and partial state; it may block this service's publishing/runner work or leave cache restoration unresolved. Unknown provider replies cannot be resent. Conditional restoration follows only a verified matching cache application. No new Pod/image, permission grant, resource deletion, SQL proof admission, application removal, shared teardown or automatic cleanup is included. The earlier one-use approval authorizes none of these new requests.

## Review evidence

[Local regression receipt](../evidence/aws-rebuild/writer-startup/fresh-source-controller-check.json): 38 new-controller cases and 421 focused cases total, with overlapping counts. The focused run includes the earlier controller plus maintained startup, release, fence, Pod, bootstrap, resource and delivery components. Provider interactions are simulated in these tests. Final formatting/lint and a 38-case recheck pass. The unchanged runtime source remains `5a3b232`, with its existing 4,094 Python / 49 Terraform / 28 container checks; this is not a new full-suite claim.

[Independent actual read-only review](../evidence/aws-rebuild/writer-startup/fresh-source-native-review.json) verifies the scope, both failed delivery ancestors, unchanged histories/catalog and the same unstarted holder/default agent. [Cache preparation](../evidence/aws-rebuild/writer-startup/fresh-source-cache-preparation.json) validates two fresh request tokens without sending them. The observed resource-selection duration is one sample, not a future latency guarantee or successful authentication result.

- Live scope: `33085127e19f203c21d8da8d4583f95afd79bdf17fdab5ab9619ada87a2aaf76`
- Live controller: `e33181d6d4f84eb4a0ee19944743f80fd060a802c8e233cbad74e73b1ee471a3`
- Cache scope: `00b6cb8976b38cbdcd1f2d3d475292cb9236f4003205502faa818736b8103efe`
- Cache controller: `4cae6aa1d7bd29eacf98fbf746083f9c53f5e47d4e41043fb15bab32a51f777e`

[Controller](../evidence/aws-rebuild/writer-startup/fresh-source-live-window.py), [cache driver](../evidence/aws-rebuild/writer-startup/fresh-source-cache-window.py), [cases](../evidence/aws-rebuild/writer-startup/test_fresh_source_live_window.py). No approval or execution claim exists for this new window. Final portal captures/video remain deferred; shared teardown remains unapproved.
