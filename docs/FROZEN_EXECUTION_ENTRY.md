# Frozen writer execution entry

The bounded entry was prepared and reviewed offline, then entry `913bfb9` received one explicit owner approval. **That attempt is now consumed and stopped; writer verification remains incomplete and cache defaults are independently verified restored.** No new live retry is approved. See the [observed result](FROZEN_ENTRY_OBSERVED_RESULT.md). Its scope is the [existing final review](FINAL_WRITER_REVIEW.md), unchanged:

- Source: `d546ec2649c8fa6891e5b90c463c3e1675966f30`.
- Scope: `e0c8361c799484692cce76b847583ba52220d6f54766f225fbaf576b9e8cf120`.
- Core controller: `1ae2c1d11d44e244665fe8776f01afe35fa4150a3c81b723e8e996887a0b22ed`.

The entry adds no resource, permission, retry, timer extension or teardown to that scope. Any future execution still includes the reviewed failed-helper replacement and service barriers; those are real effects requiring the owner's separate approval. Do not confuse this offline preparation with authorization for those effects.

## Files and trust boundaries

| File | Purpose |
| --- | --- |
| [frozen-account-entry.py](../evidence/aws-rebuild/writer-startup/frozen-account-entry.py) | Standard-library entry, immutable-input and publication checks, exact owner approval and one-use outer record. |
| [frozen-account-frame.py](../evidence/aws-rebuild/writer-startup/frozen-account-frame.py) | Reopens original account/catalog/protocol owners, reviews fresh state and reconstructs the exact existing adapter. Imported only after approval and entry checks. |
| [frozen-entry.json](../evidence/aws-rebuild/writer-startup/frozen-entry.json) | Fixed paths and hashes for nineteen local inputs. Contains no credentials, private key bytes, approval or new scope. |
| [test_frozen_account_entry.py](../evidence/aws-rebuild/writer-startup/test_frozen_account_entry.py) | Temporary approvals/journals and simulated providers; exercises the real maintained adapter at the entry boundary. |
| [Offline result](../evidence/aws-rebuild/writer-startup/frozen-entry-offline-review.json) | Test counts, file digests, preservation results and explicit verification limits. |

The nineteen inputs bind the existing scope/review, consumed predecessor, catalog baseline, complete source receipt/archive/map, cache proposal/controller, connection materials and original custody manifests. They are compared without creating another review or changing cache client-request tokens. The original 487 source inputs remain unchanged; core code loads from that verified extraction rather than the owner's unfinished working files.

## Offline check

Use a fresh Python 3.14 process and the original project data root. From this review worktree, the following mode performs local reads only:

```sh
python evidence/aws-rebuild/writer-startup/frozen-account-entry.py check \
  --project /absolute/path/to/IDP-Internal-Developer-Platform \
  --publication EXACT_PUBLISHED_REVIEW_COMMIT
```

The publication argument must be the full commit containing these exact supplemental files. The check verifies ancestry from the frozen scope publication, entry/frame/specification bytes, scope/controller publication, the original complete source receipt/archive, all 487 extracted source inputs, unchanged local `main` and absence of original execution/prospective paths. It neither imports the account frame nor reads AWS credentials, connects to the catalog/account, grants approval or creates an entry record. A local publication check does not establish that its commit is remotely available; remote identity is checked again during an approved reconstruction.

Keep `main` at the verified source. Publish these supplements on `review/writer-recovery-e0c8361c7994`; do not merge them before the pinned holding-job dispatch. The prior 5,080 Python / 49 Terraform / 28 container CI result covers the original 487 inputs. **It does not cover these new supplemental files.** Their separate local regression result is 138 passing checks: 52 new entry cases plus 86 existing adapter/native cases, using simulated providers. No new hosted verification is inferred.

## Future approved entry, in order

1. The owner reviews the unchanged effects and explicitly approves one attempt at the exact published entry commit. The private approval must contain exactly the scope hash, core controller hash, published commit and literal `explicit_owner_approval: true`. This document and the entry never create that approval.
2. Explicit `run` mode checks original files, absent progress and that approval before importing account code. It exclusively creates `bounded-entry.json` in the existing canonical review directory. **That one entry is consumed even if later publication checks or account reconstruction fail.** A restarted process cannot reuse it.
3. Source and publication checks finish before account reconstruction. The approved account frame reopens original owners and checks the catalog, full acknowledged configuration, helper/creation ancestry, tools/TLS, original identity, cache state, targets, fixture and historical holding jobs. Cache tokens, recovery plan and scope must match the frozen values exactly. No execution hook runs during reconstruction.
4. After reconstruction, approval and the full adapter scope/controller/review location are compared again. The entry invokes the original adapter once. Its own source/publication/native-preflight gates, in-memory stage leases, launch record, execution claim and individual send journals remain authoritative for actual effects.
5. Any error stops and preserves the outer record, core records and partial state. There is no automatic retry, approval renewal, history removal or unowned cache restoration. Owned restoration remains in the original adapter. A return records no SQL/native proof admission and does not complete project acceptance.

There is deliberately no ready-to-run command or approval-generation snippet here. A future live decision must be explicit and fresh. The frame has been inspected and its constructor/reader contracts checked offline; its fresh authenticated reconstruction has **not** been run in this preparation. The prior timing model still excludes real successor startup, handshake and scheduling variance.

## Review outcome and remaining work

The regression checks cover missing/foreign/duplicate/integer approvals, source/publication mismatch, file replacement and unsafe file modes/links, changed selection, retained claims, reconstruction failure, changed approval, real adapter success/failure with simulated providers, and failure-record preservation. Static review checks that reconstruction contains no execution/proposal-regeneration or mutating account API call. These checks do not replace the original protocols or a future authenticated preflight.

Offline preservation verifies all 162 retained pins, 418 runtime inputs, nineteen frozen inputs and 487 review-source inputs. No new database snapshot or account observation is claimed. Existing live writer evidence, accepted-work reconciliation, ordered lifecycle/removal/recovery acceptance, final captures and video remain pending. No live retry, account change, resource deletion or teardown occurred in this work.

Date: November 21, 2026, America/New_York.

## Commit lookup correction before account review

The follow-up review found that `PrivateGithubDelivery.read` accepts only fixed bootstrap routes, so it refuses a commit-metadata suffix. Preserve the original 138-case result as historical offline evidence. The frame now uses the existing explicit GET path for commit metadata, just as it does for historical run metadata; it adds no route or permission to the core client. Four regressions use the actual client and reproduce the original fixed-route rejection, validate the exact GET request and reject malformed commit identifiers before sending. The corrected supplemental suite passes **142 cases: 56 entry cases plus 86 existing adapter/native cases**. [Correction receipt](../evidence/aws-rebuild/writer-startup/frozen-entry-route-correction.json).

The scope, nineteen frozen input hashes, cache request tokens and all 487 verified core inputs remain unchanged. This correction is separately tested locally; it is not covered by the prior full-source CI result. Explicitly requested read-only diagnostics may reconstruct the frame with execution/hooks blocked, without creating approval or entry claims. That diagnostic work grants no live lease and does not replace the approved entry's fresh reconstruction or native preflight.

The subsequent owner-requested [fresh read-only review and scope walkthrough](FROZEN_SCOPE_WALKTHROUGH.md) pass using the corrected published entry. They verify exact scope/current custody and permissions without an execution hook or claim. Approval remains absent and is still required before one live attempt; no automatic retry or teardown is authorized.

That paragraph records the earlier read-only snapshot. The owner subsequently approved entry `913bfb9` once. The [actual attempt stopped](FROZEN_ENTRY_OBSERVED_RESULT.md) after the publisher's bootstrap deadline; the original controller restored caching and retained partial state. Outer/core entry claims and the configuration reservation remain. Check mode must now refuse retained progress. Do not remove claims, replace approval or re-enter the original entry to obtain another attempt.
