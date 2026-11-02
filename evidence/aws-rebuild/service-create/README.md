# Recreated service baseline

The [actual create](verification.json) passes all five checks at source `b867223`: original EKS runner provisioning, trusted hosted image admission and Git publication, public endpoint/digest agreement, original workflow result/observation agreement and unchanged V1 workflow definitions. This is a fresh generation-one service in the new account. Its 55-event Temporal history replays.

The [source receipt](source-verification.json) verifies 3,918 Python cases, 49 Terraform mocks, six application-container checks and 22 holder-container checks, all 409 archived Git inputs and the original artifact digest. Sixteen existing-catalog cases are included in the Python total. The actual hosted publishing run is separate and succeeds. Previously checked worker code is reused with matching current input hashes; the receipt retains its earlier build source explicitly.

The publisher cutover first preserves recoverable original values from verified Terraform state and recorded configuration, then matches current GitHub timestamps and checks for active publishing jobs. It retires only three repository binding names; the new service installs its own three values. Historical local journals and old AWS resources remain untouched. Source verification and native preflight pass before the cutover. The service uses the initialized canonical catalog shared with operator admission, without database creation, upgrades, initialization or password updates during create.

An [independent later observation](current-observation.json) confirms succeeded catalog state, healthy observation and exact public ready/version HTTP 200 responses for the original service, generation one and `build-b8672234b49c`. Routing identity and system policies still match their contracts. This is a dated observation, not continuous availability. URLs, account identifiers, registry addresses, credentials and full private ownership/state remain excluded.

| Interval | Seconds | Scope |
| --- | ---: | --- |
| Acceptance through workflow result | 353.726348 | Catalog acceptance through the original completed operation, including setup, build and route |
| Publication through workflow result | 268.740447 | Before hosted publication through the original workflow result |

Manual effort and a comparable manual baseline remain unknown. These intervals overlap and must not be added. This verifies an API-role integration, not a portal browser submission, generation-two release or ordered deletion. The sample's public HTTP endpoints carry no credentials; TLS, backup/zone recovery and independent learner reproduction remain open.

Keep the service, route, original catalog/Temporal history and shared environment for the next release and deletion checks. Final shared teardown requires explicit owner approval. Screenshots and video remain deferred until the required implementation is ready; no capture is claimed here.
