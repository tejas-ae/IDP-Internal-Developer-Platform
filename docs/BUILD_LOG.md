# Build Log

## Local Development Foundation

Date: October 13, 2026.

The repository now separates API, catalog, dispatcher, worker, and CLI code. Python and the build backend are pinned. Local PostgreSQL uses an immutable image, a named volume, loopback-only access, and an ignored password file.

Locked Python installation, all five package imports, script compilation, and Docker Compose configuration validation passed. The database experiment inserted a probe, restarted PostgreSQL, replaced its container, and recovered the same record after both operations. The container identity changed. Runtime inspection confirmed the named catalog volume at the correct data path.

The single local run measured 11.904 seconds for catalog startup, 0.383 seconds for restart recovery, and 6.092 seconds for replacement recovery. Active human effort was not timed, and application deployment is not yet implemented. These measurements establish an initial local observation, not a service objective or a time-saving claim.

Evidence: [initial storage observation](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/993162f902afed858e7bc76466b18a6e0f549092/evidence/local-foundation/local-catalog-check.json), against foundation commit 73cc51c2c203483328c715bc5b1e13945bae16f5. Original execution checksums are retained alongside the normalized source references.

The first package installation could not reach the package index from the restricted environment. Repeating it with network access completed the installation. Docker Desktop was selected for local containers; no alternate runtime was started.

A new-machine check found that uv 0.11.5 lacked the pinned interpreter in its download catalog. uv was upgraded to 0.12.19 and made a minimum project requirement. Downloading Python 3.14.6 into an ignored local directory, installing from an empty cache into a separate environment, and importing all five packages passed. The guide now includes this prerequisite and the exact clone and setup steps.

The local foundation is verified. Local configuration, secrets, and environment files are excluded from version control. Next: define the catalog schema, authenticated API, and CLI. Cloud resources have not been created.

## Verification Record Refresh

Date: October 13, 2026.

The evidence directory now uses a descriptive name, and documentation refers to capabilities rather than a numbered schedule. The catalog check was repeated against the updated source: the record survived restart and replacement, and the container identity changed. This run measured 0.753 seconds for readiness of the existing catalog, 0.403 seconds for restart recovery, and 6.047 seconds for replacement recovery. Its starting conditions differ from the initial run.

A new isolated Python environment using the pinned downloaded interpreter and cached dependencies imported all five packages successfully. [Current reports](../evidence/local-foundation/README.md) identify their committed input source and checksums.
