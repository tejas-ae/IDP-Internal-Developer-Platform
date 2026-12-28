# Catalog and CLI Verification

[Verification report](verification.json) records the local run against [implementation 6350e4d](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/6350e4df7fff838dab49ea9a5cb434462a36c286). Its input checksums match the committed source, and those inputs stayed unchanged during execution.

[Environment check](environment-check.json) records a new isolated environment built from the pinned interpreter and locked, cached dependencies. All five project packages imported, the installed CLI entry point exposed all eight commands, and 28 database-free checks passed. This is an offline cache reproduction; it does not repeat the earlier empty-cache download experiment.

All 44 automated checks passed with no errors, failures, or skips. Eight simultaneous identical requests returned one operation and one pending handoff. Six different keys competing for one name produced one acceptance. Other checks covered invalid tokens and scopes, cross-team access, reader restrictions, membership revocation, an injected outbox failure and transaction rollback, runtime database permissions, repeated migrations, and obsolete-schema rejection.

The live experiment used real CLI device login and the pinned local provider's HTML forms for the developer, outsider, and reader. It checked creation, normalized retry, listing, inspection, operation lookup, and bounded progress observation. It verified actual 403 and 404 rejections. A replacement API process and restarted PostgreSQL recovered the same accepted operation, with one undelivered outbox row. The temporary test catalog and local session files were removed.

| Local measurement | Observed seconds | Boundary |
| --- | --- | --- |
| CLI request acceptance | 0.191 | Start CLI create process to accepted response received; includes client startup |
| API restart recovery | 0.659 | Begin stopping API to recovered operation read through a new process |
| Catalog restart recovery | 1.664 | Begin PostgreSQL restart to recovered operation and pending handoff verified |

These timings describe one local sample using an already-installed environment and running login provider. They do not establish a service objective or time saved. Human effort was not timed. Service provisioning and deployment remain null because workflow execution and applications are not connected.

The test helper models local provider forms and loopback cookie behavior. Browser rendering, manual learner execution, provider outage recovery with live cached keys, catalog restoration from backup, and cloud behavior are outside this run. Synthetic token tests include unavailable key fetching; cached keys can continue validating tokens until their cache expires.

Reproduce with `make catalog-check` after [local catalog setup](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/CATALOG_API.md). It briefly restarts the shared local PostgreSQL container. Raw output stays under `.local`; review the resulting report before publication.
