# Recorded workflow replay

In a signed-in workspace, open **Overview**, **Requests** or **Activity** and find **Recorded replay**. Select an operation, then choose **Open recorded replay**. The separate local pending request has no reviewed workflow export, so its replay is explicitly unavailable.

## What the cursor means

Replay displays a prefix of the selected operation's reviewed saved workflow events. Play/pause, first/previous/next controls and the keyboard-accessible slider move the cursor. The selected card retains the exact original event ID, timestamp and recorded attempt text. Expanding **Included records through this cursor** shows only that prefix; selecting an earlier record removes later records from the replay view.

This is historical browsing. It does not execute a Temporal replay test, resume a worker, retry a request, reconcile resources or send a lifecycle mutation. Current catalog state, health, the full timeline and final report summaries stay outside this cursor. Their later facts are not presented as facts known at an earlier replay position. The Journey remains a separately labeled catalog projection.

The original create view includes 18 of 44 events; the release includes 15 of 33. Original IDs have gaps because internal or unsupported events were omitted by the reviewed projection. The cursor shows the omitted count through its selected original ID and never synthesizes missing events. The original history projection still validates raw ordering, execution identity and terminal correspondence before the browser receives it.

## Playback and clearing

Playback advances one included event at a time. The 0.5×, 1×, 2× and 4× options control reading pace; recorded time gaps are skipped. They do not measure deployment speed, compress a known continuous trace or establish a recovery objective. The full timestamp string retains its original precision even when two records fall within one JavaScript millisecond.

Playback starts only after Play is selected and stops at the last event. Scrubbing, stepping or closing pauses it. A hidden browser tab pauses it without automatic resumption. Changing operation, source digest, workspace or session discards the old replay. Leaving pages that contain replay also unmounts its timer. Opening or reopening starts at the first included event. No animation is needed to read or step through the records.

The component consumes the existing authorized, normalized saved-event response. It adds no endpoint, network client, dependency, database change or new event collection. The source digest and operation ID scope its local state; it never combines demo or catalog rows into the saved-workflow cursor.

## Verification and capture timing

Cursor tests cover prefix boundaries, later-fact exclusion, backwards seeking, exact IDs/timestamps/attempts, equal-millisecond order, omission counts, invalid positions and unavailable coverage. Actual browser play/pause, stepping, speed, operation/workspace changes and rendered states are recorded separately from those tests. Earlier backend checks remain tied to their original source; this frontend change does not rerun or extend their cloud claims.

Owner portal screenshots remain deferred until the explicitly announced final walkthrough. No interim capture is requested. The final capture checklist will include the selected operation, historical label, original event, omission counts and a recovery attempt where recorded. Keep owner originals separate from internal QA previews.
