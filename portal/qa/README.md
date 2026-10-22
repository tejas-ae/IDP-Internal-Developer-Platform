# Record-hook browser checks

Run `npm run qa:records` from `portal/`, then open `http://127.0.0.1:5174/` and choose **Run read checks**. The production portal and API keep their existing ports. Stop only this dedicated harness when finished.

The harness imports the production record hooks and mounts them with controlled promise clients. Twenty-six scenarios exercise delayed success/rejection after operation or service changes, deactivation, pending-read unmount, current read errors, failed same-service refresh retention, successful replacement, duplicate pagination clicks, client changes and explicit 401/403/404 withdrawal during refresh or pagination. A temporary availability failure retains old rows only inside their original service/client/active scope; explicit denial or unavailable scope withdraws them. A passing result requires the actual hook output and AbortSignal state to match the scenario.

Transport and records are synthetic. This is actual browser/React lifecycle coverage, not an AWS call, real API outage, identity expiry, permission revocation or database observation. It has no API proxy or identity login. All four hook reads use fixture clients. The separate loopback server restricts file access to this harness, portal source and installed dependencies. The harness is outside the production entry point and is not bundled into the production portal.

`npm run build` checks both source and harness types before the normal portal build; formatting includes this directory. `npm test` includes separate server-rendered markup regressions. The interactive browser scenario count is separate from JUnit unit cases; do not add them as unique end-to-end requests. Keep initial failed diagnostics and later passing results separately source-bound.

## Fixed-width demo layout review

On the same check server, open `http://127.0.0.1:5174/responsive.html`. Choose a 390px or 768px frame and a page, inspect the rendered portal, then choose **Read rendered layout**. The iframe loads the actual portal entry/source through `demo.tsx` with an explicit local/demo view. Its check-server origin keeps public mode/theme preferences separate from the product server. No API proxy or identity configuration is supplied here. Use this entry only for demo review, not real sign-in or deployment evidence.

Frame widths are actual CSS viewports, without scaling the portal to fit. Narrow tables may scroll inside their own container; page-wide horizontal overflow is a separate failure. Use native keyboard controls inside the frame for drawer/search/focus checks. The report reads current layout, dialog bounds, media preference and computed motion; it does not force a preference or inject fixture results. Its focus field reflects the measurement moment after choosing the parent report button; keyboard focus is verified separately through the accessibility tree.

Demo records remain illustrative. This proves neither physical-device/touch behavior nor signed-in mobile history, and the demo has no two-generation comparison table. Enable Reduce Motion through the actual owner setting when reviewing that branch. Screen-reader announcements require a separate real session. Internal previews are QA only. Preserve failed results before correcting them, separately from owner originals.
