# Recreated service release

The [actual release](verification.json) passes twelve checks for generation two at source `05fc974`. It keeps the original repository, publishing role, Application, Service, target binding, route and create/runner records. The admitted image and desired Git revision change to the requested source. No second infrastructure runner is selected.

The release worker deliberately exits with code 47 after committing its SQL result. A replacement using the same image recovers the original workflow run. Its 33-event history replays; replacement launch through original result takes 15.755985 seconds. The original create report, 55-event history, result and ownership snapshot remain byte-identical.

The [source receipt](source-verification.json) verifies all 409 source inputs, 3,918 Python cases, 49 Terraform mocks and 28 container checks. The manual run also verifies GitHub's signed identity without assuming AWS authority. The actual publishing run is separate. A [later independent observation](current-observation.json) confirms succeeded/healthy catalog state and exact public ready/version HTTP 200 responses for generation two and `build-05fc974e99d1`.

Acceptance through the catalog's finish timestamp is 70.366322 seconds. Publication through the helper's final result/recovery checks is 89.110456 seconds. They end at different boundaries: the SQL result commits before worker recovery completes. These single guided samples overlap, cannot be added and do not measure manual effort or improvement over a manual baseline.

Retain the service, route, catalog, original histories and shared components for portal reads and ordered removal verification. Old-account resources and journals remain unchanged. This does not establish browser submission, complete writer fencing/removal, backup recovery or continuous availability. Final shared teardown requires explicit owner approval; screenshots and video remain deferred.
