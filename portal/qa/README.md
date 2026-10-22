# Record-hook browser checks

Run `npm run qa:records` from `portal/`, then open `http://127.0.0.1:5174/` and choose **Run read checks**. The production portal and API keep their existing ports. Stop only this dedicated harness when finished.

The harness imports the production record hooks and mounts them with controlled promise clients. Twenty-six scenarios exercise delayed success/rejection after operation or service changes, deactivation, pending-read unmount, current read errors, failed same-service refresh retention, successful replacement, duplicate pagination clicks, client changes and explicit 401/403/404 withdrawal during refresh or pagination. A temporary availability failure retains old rows only inside their original service/client/active scope; explicit denial or unavailable scope withdraws them. A passing result requires the actual hook output and AbortSignal state to match the scenario.

Transport and records are synthetic. This is actual browser/React lifecycle coverage, not an AWS call, real API outage, identity expiry, permission revocation or database observation. It has no API proxy or identity login. All four hook reads use fixture clients. The separate loopback server restricts file access to this harness, portal source and installed dependencies. The harness is outside the production entry point and is not bundled into the production portal.

`npm run build` checks both source and harness types before the normal portal build; formatting includes this directory. `npm test` includes separate server-rendered markup regressions. The interactive browser scenario count is separate from JUnit unit cases; do not add them as unique end-to-end requests. Keep initial failed diagnostics and later passing results separately source-bound.
