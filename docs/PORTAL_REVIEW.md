# Portal review and remaining manual checks

This review checks the implemented local portal, not a new cloud deployment or completion of the original backend removal/recovery obligations. The retained AWS workspace reads dated original records. Final shared teardown remains unapproved.

## Corrections

Documentation cards reused the dialog title ID four times. Remove those unused card IDs so a dialog's accessible name resolves to its own unique heading. Seven server-rendered regression cases check document identity and exact/unavailable view boundaries. The initial five-case run reproduced the duplicate-ID failure; its other four cases passed. Two later cases distinguish retained and withdrawn history messages.

A failed same-service history refresh cleared rows despite the UI promising to retain them. Retain a loaded page only while service, client and active scope match. Keep its original observation time on failure; a successful refresh replaces the viewing window/time. Changing service/client or deactivating clears the visible scope, and old pagination responses remain cancelled. The isolated browser harness reproduced this failure before correction. Explicit 401/403/404 refresh responses and a denied older-page read withdraw cached rows instead of treating lost authority as a temporary availability failure. Four added scenarios failed on the initial retention candidate, then passed after this correction.

The [record-hook harness](../portal/qa/README.md) now checks twenty-six actual React lifecycle scenarios with simulated transport. It does not connect to identity, catalog or cloud. These observations are separate from unit tests and actual signed-in browser checks. Initial failed results remain preserved alongside the corrected results.

A final handoff then exposed an ended-session recovery issue: initialization had previously succeeded, so a stale initialization result suppressed a later explicit login after SDK authentication became false. A ninth adapter regression failed before correction. Await initialization once, then consult current SDK authentication for explicit sign-in. Passive checks still never redirect. The underlying real session-expiry cause was not established or deliberately injected; this correction changes no provider configuration, scopes, permissions or token storage.

## Available browser coverage and limits

The available browser controls expose page assets and page-defined tools, but no viewport, media-preference or screen-reader emulation. The main pane was observed at 1087 CSS pixels. A separate temporary tab provided an actual 1280-pixel desktop view: the architecture map and inspector sit side by side, without page overflow. Earlier narrow checks have their own source-bound receipts; they are not a fresh pass for these final changes. Current reduced-motion preference was false. Do not mark phone/tablet, reduced-motion or a screen-reader session passed without performing them.

The real read-only smoke pass covers documentation/dialog identity, existing reader sign-in, dated current service facts, original release report/check/recovery limits, successful history refresh and comparison, saved replay boundaries, expected resource categories, real logout clearing and re-login to the local pending request. Simulated hook deactivation is not the same evidence as real logout. No denied-account, permission-revocation or real backend-outage experiment is claimed.

## Manual checks before final capture

1. Narrow the portal pane to roughly 390 CSS pixels. Check Services, Requests comparison, Architecture Resource scope and the command palette. The page should not scroll horizontally; wide tables/maps may scroll within their own labeled container. Buttons and notices must remain reachable. Then inspect an intermediate tablet width; the separate 1280-pixel architecture layout has already been checked. Report any clipping before capturing originals.
2. Temporarily enable Reduce Motion in the operating system/browser settings, then verify the rendered preference and UI behavior. Journey decoration and transitions should stop; Architecture selection should not smoothly scroll. Replay is explicit user-controlled record reading, not a deployment-speed animation. Restore the previous preference afterward. A static screenshot alone cannot prove motion behavior.
3. If a screen reader is available, verify page headings, command combobox/listbox selection, dialog title and Escape dismissal, inspector tabs, comparison headers and report disclosures. Automated semantics and keyboard checks do not establish a screen-reader pass.
4. Recheck light/dark views, visible keyboard focus and the distinction between Demo, local Live and AWS Recorded. Confirm local pending health stays unknown and dated AWS healthy values do not become current-health claims.

The owner requested screenshots only at the final walkthrough. The explicit capture reminder is still pending these remaining checks. The [walkthrough plan](PORTAL_WALKTHROUGH.md) specifies exact states and destinations in advance; it is not a claim that video or new original screenshots already exist.

## Responsive and motion follow-up

A separate check-server entry renders the unchanged demo records inside actual 390px/768px CSS viewports. This avoids changing product-server public preferences or using unavailable viewport emulation. It is a frame-layout check, not physical-device or signed-in mobile evidence. All six pages fit at both widths. A dark pass precedes the modal cleanup correction; a final light pass with the owner-enabled actual reduced-motion preference rechecks all twelve page/width combinations.

The review reproduces two narrow navigation problems: closed drawer controls still receive focus, and the open drawer has no explicit close/Escape path. Hide the closed drawer through CSS visibility, add a close control and expanded/control semantics, focus Close on opening, and restore toggle focus on dismissal. Selecting a destination closes it and focuses the page heading. Five actual keyboard observations pass. At 768px, the normal sidebar remains visible and mobile-only controls are absent.

The palette also loses focus to the web area after Escape. Preserve the opener before autofocus, retain the original dialog node for cleanup, and restore a connected opener only when focus otherwise remains on body. Escape and Close now restore Search; Enter navigation keeps the destination heading. Initial failed observations/source copies and three corrected focus checks remain preserved.

Narrow search fits its 352px dialog inside 390px; keyboard selection opens the exact illustrative request. Resource scope keeps unavailable ownership fields, comparison preserves its honest demo empty state, and service-table right columns remain reachable by horizontal scrolling. These do not establish a signed-in two-generation narrow comparison.

The owner enabled Reduce Motion. The browser reports true; the final twelve samples have zero running document animations. Sampled journey signal/sidebar/node styles resolve to no animation, 0s transitions and auto scrolling. Resource selection reaches/focuses its inspector heading. Source chooses instant scrolling under this preference; scroll duration was not instrumented. A static preview alone is not the motion evidence. The owner may restore the prior preference afterward.

The owner chose to record VoiceOver review as pending and begin final screenshots. Signed-in physical-mobile behavior and an actual screen-reader session remain unverified. This scoped learning-prototype review is not a complete accessibility audit. Original backend obligations and explicit final-teardown approval remain unchanged.
