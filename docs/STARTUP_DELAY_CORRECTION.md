# Startup observation delay

The last approved recovery stopped in the additional `runner.collect` call after accepting a Running response. Its bounded diagnostic says `guard_rejected` at response-body processing. The underlying guard reason was suppressed; these offline reproductions do not establish its exact cause.

Two avoidable costs are corrected in the operator library:

- Transport fragments no longer trigger another full catalog/file validation. Route validation, checks before and after token preparation, pre-send validation and post-response validation remain. Every fragment still checks both clocks, the original fifteen-second request deadline, startup/release limits and response size. Changed inputs are refused before a response is returned. Clock reversal between fragments also refuses.
- A prepared attachment may enter directly after configuration release. It polls only the pinned Pod, charges the original native process start timestamp, and retains both complete namespace/service-account/Pod observations around the actual child. The extra complete collection between Running and attachment is unnecessary in this path. The observed test inventory falls from nineteen to thirteen Kubernetes reads before authentication.

[Offline verification](../evidence/aws-rebuild/writer-startup/startup-delay-local-verification.json): 373 tests pass in an isolated archive plus only the four changed inputs. This includes a 32-fragment slow-guard reproduction, changed input/deadline/clock refusals, a real owned child with TLS and signed purpose authentication, and missing/foreign release, UID/definition drift, restarted/failed/stale Pods, expiry and post-poll drift. Required source lint/format checks pass for 364 files. Simulated cloud/catalog results are not live AWS measurements.

The fifteen-second request, sixty-second native startup, thirty-second handshake, 240-second release wait and 900-second session bounds are unchanged. The two full attachment brackets still compare process identity, all original object pins and fresh catalog state. No cached API response supplies authority.

## Adoption boundary

Prepare and bind the operator resources, static attachment and TLS context before releasing the configuration. After its one-use release, enter `PreparedHolderAttachment` directly while the original startup budget is still prepared; it owns the Running observation. Then use the existing `prepared_runner_connection` factory and open it once. Do not precede this entry with the consumed controller's `wait_for_runner` / extra `runner.collect` sequence. Existing callers with an already-active budget retain their previous path.

All three consumed controllers stay byte-identical. No replacement live controller or runtime cutover was performed. The next controller integration must use the new direct entry and freshly reviewed retained history; this patch does not authorize replaying a consumed window. The library correction now passes [full hosted verification: 4,689 Python / 49 Terraform / 28 container checks](../evidence/aws-rebuild/writer-startup/startup-delay-source-verification.json). A [separate direct-observation controller](OBSERVED_STARTUP_CONTROLLER.md) now integrates this path offline; that newer composition needs separate verification.

All sixty-four historical file pins and 418 runtime inputs match. There was no native preflight, live retry, policy/cache change, permission grant, deletion or shared teardown. This is an offline correction with local verification; performance and authentication under real cloud latency remain unproven.
