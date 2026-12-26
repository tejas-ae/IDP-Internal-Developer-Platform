# Navigate loaded records and reopen a view

Press **Cmd/Ctrl-K** or choose **Search workspace**. Search loaded pages, services and requests by name, team, generation, kind, status or request ID. Multiple search terms must all match. Use **↑/↓** to choose, **Enter** to open and **Escape** to close. The input keeps keyboard focus while its selected option is announced. Selecting a destination closes the dialog and focuses the page heading. Search cannot submit a lifecycle request; the shortcut does not replace an open request/connection dialog or a busy submission.

Results cover six pages and records already loaded in the current workspace. At most fifty matching destinations are shown with an explicit count. Empty results create nothing. Service destinations open Services; request destinations open that exact stored Journey. Existing API authorization remains authoritative; client scope checks do not grant permission.

## Copy a specific view

Use **Copy view link** in the page heading. The demo does not offer it, because its services exist only in the browser of the person who made them. On Overview it includes the selected operation, canonical journey step and detail tab. Other supported pages retain their service/operation context where applicable. The link is a view reference, not an immutable report or screenshot. It does not include zoom, pan, search filters, replay cursor, comparison pair or a selected architecture component.

The URL contains only allowlisted workspace, mode, page, service ID, operation ID, step and tab fields. Query parameters and identity credentials are excluded. UUIDs are identifiers, not credentials. The URL uses this portal's current origin/path; a loopback URL works on the computer running that portal, not as a publicly hosted demo. A recipient still needs the same configured application, server binding and independent team access.

Opening a link selects its explicit local/retained workspace. A link of the demo opens `/demo/`, every other one opens `/app/`, whatever address it was pasted behind. It resolves only against API-authorized records loaded in that workspace. The linked service never falls back to a different service, and an unresolved operation never substitutes the current request. Unknown services/requests display a bounded-window notice. A release link cannot open the create-only provisioning step. Unsupported/duplicate parameters, unknown pages, malformed IDs and demo/retained combinations are rejected without echoing raw parameters.

The service list and operation history remain bounded. A valid older operation outside the initially loaded history page may be unavailable after reopening; there is no arbitrary-ID fetch or automatic scan through every history page. Absence from that window does not prove that the record does not exist or that access was denied. **Open loaded workspace** exits an unresolved target. Ordinary sidebar navigation clears the incoming target; Copy view link creates an explicit shareable view. Back between explicit fragment links resolves those links again. The skip-to-content anchor preserves the active target.

Legacy `#service=<uuid>` links remain service hints in the current workspace. At the root they open the portal, and those of the five examples open the demo. They do not encode retained-workspace selection, request, step or identity.

## Sign-in and scope changes

A link into the portal first shows the [sign-in page](PORTAL_DESIGN.md#the-sign-in-page), which says that the link needs one, and nothing of the portal. During a requested sign-in, the portal may retain only the validated live destination and a ten-minute expiry in session storage. It consumes that preference on the normal identity callback; expired, malformed or unsupported preferences are ignored. Tokens remain in the existing identity SDK's memory. Storage refusal, expired preferences or an abandoned sign-in can require reopening the original link.

Changing the workspace or following another explicit view link remounts the workspace and cancels existing scoped reads. Session loss clears loaded identity/catalog records. Request links establish no new scope, membership, grant, policy or execution authority. Existing historical and retained-workspace mutation restrictions remain in force. Final shared teardown still requires explicit owner approval.

## Verification and captures

Model tests cover route syntax, bounded field combinations, exact operation scope, canonical step availability, sign-in preference expiry, command scope, matching and keyboard index behavior. Actual browser checks separately cover copied historical views, reload/sign-in restoration, unavailable records/steps, explicit-link Back, skip navigation, active-dialog protection, empty search, keyboard selection, focus and both themes. An initial native-dialog focus issue was corrected and preserved privately. No arbitrary cloud probe or lifecycle action follows from these checks.

The [evidence index](../evidence/developer-portal/README.md) binds implementation source to local and hosted checks with their limits. Owner screenshots remain deferred until the explicitly announced final walkthrough. Internal previews are QA only; the final instructions will identify the exact page, request, selected step/tab and original-file destination.
