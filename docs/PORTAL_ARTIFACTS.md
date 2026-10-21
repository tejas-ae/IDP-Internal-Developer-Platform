# Operation report summaries

Open a recorded AWS operation, choose **Overview → Evidence**, then expand **Recorded verification reports**. These are reports for the whole operation, separate from the selected step's catalog references. The portal reads existing published files; it performs no new cloud or workflow observation.

## What belongs to each operation

The create view includes the initial stopped checkpoint, the stopped continuation, the earlier absence readback and the successful create verification. The final report directly matches service, operation, generation, original run and recorded source/Git/image result. Its continuation fields link both earlier failures by exact file digest. The readback matches the same service and failed-checkpoint digest; its checks must match the recovery record. Matching filenames or fixture labels alone are insufficient.

The release view contains its own successful report, twelve recorded checks and one historical replacement-launch-to-original-result interval. Create reports are not silently attached to generation two. The interval is one observed sample, not a recovery objective, speedup or newly measured result.

An empty check dictionary in a stopped checkpoint means **zero recorded results out of five expected**, including five unrecorded checks. It does not mean five passed checks or that the failed checkpoint succeeded. Earlier absence readbacks describe the original recovery boundary. Their report timestamp is not an independently recorded timestamp for every sample, and they do not prove current absence or completed deletion.

## Source and access contract

The optional loopback API setting `PORTAL_ARTIFACT_MANIFEST` selects a reviewed manifest inside ignored `.local/`. It requires the existing retained AWS binding. Schema 1 contains its `catalog_binding_sha256`, an immutable `repository_commit`, five `reports` descriptors keyed by the maintained report IDs, and `operations` keyed by original operation UUID. A descriptor contains the original file's SHA-256 and Git blob ID; operation selections pin service, generation, kind, workflow and run.

The maintained server registry fixes all report paths under `evidence/service-releases/`. Browser requests and the manifest cannot select arbitrary source paths. Reads are bounded to 200 KB per report and 100 KB for the manifest. At startup the file bundle and Git blob IDs are checked. Each read rechecks the pinned manifest, catalog selection, complete report bundle and execution correspondence. Changed data fails unavailable rather than showing only a convenient successful subset. SHA-256 detects changed bytes; the Git blob ID matches repository provenance. Neither independently signs or authenticates the original report author. The reviewed pins and host remain trusted inputs.

`GET /v1/workspaces/aws/operations/{id}/artifacts` authorizes read scope and current team membership through the catalog before report lookup. `GET /v1/operations/{id}/artifacts` returns explicit unavailable coverage for the separate local operation. Unknown or another team's records return 404; an authorized operation without reviewed reports has no invented artifacts. These routes add no mutation handler, grant, migration, worker replacement or infrastructure action.

Responses contain fixed report labels, status and association types, original report dates, bounded check counts, executor source, file digest and a fixed GitHub link pinned to the reviewed repository commit. Raw results, private report bodies, arbitrary prose/URLs and connection details are excluded. Opening the original published report uses the person's existing repository access separately; the platform token is not sent to GitHub.

## Browser behavior

Report summaries load when the Evidence tab opens. Changing operation/workspace, leaving the tab or ending the session cancels the read and hides old report data. The browser independently validates identity, complete report order, parent relationships, counts, dates, source hashes, fixed link destinations and the single-sample measurement. Catalog references remain separate when the report view is unavailable.

Existing source verification reports describe checked code. These operation reports describe recorded execution and recovery. Neither substitutes for present endpoint health, independent future deletion/absence evidence or learner reproduction.

## Verification and capture timing

Verification covers original create/release correspondence, retained failures, broken digest edges, mixed services/runs/results, missing failure records, changed manifests/files/blobs, path escapes, malformed counts/metrics, safe-field projection and scopes/team boundaries. Actual local identity/API and browser observations are recorded separately from fixture tests.

Owner portal screenshots remain deferred until the final walkthrough. An explicit reminder will identify the finished views, required visible states and destination then. No interim capture is requested.
