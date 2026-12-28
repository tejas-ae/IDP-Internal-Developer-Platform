# Local Foundation Checks

The latest [catalog check](local-catalog-check.json) passed on October 13, 2026, America/New_York. Its UTC timestamps fall on October 14. The report records the source commit, input checksums, PostgreSQL version, and recovery results.

| Check | Result | Duration |
| --- | --- | --- |
| Readiness of the existing catalog | Passed | 0.753 seconds |
| Restart and record recovery | Passed | 0.403 seconds |
| Container replacement and record recovery | Passed; container identity changed | 6.047 seconds |

These values describe one local run with the database already running. The [initial observation](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/993162f902afed858e7bc76466b18a6e0f549092/evidence/local-foundation/local-catalog-check.json) started under different conditions. Compare matching starting conditions before drawing a performance conclusion. Application deployment is not implemented, and active human effort was not timed.

The [environment check](environment-check.json) also passed in a new virtual environment using the pinned downloaded Python interpreter and cached dependencies. All five project packages imported. The earlier installation used an empty cache and remains recorded in the build history.

Runtime inspection established the named volume idp-local_catalog_data at /var/lib/postgresql/data. The probe record was removed after verification; the volume remains available for development.

The [tool version record](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/a12821b/docs/TOOL_VERSIONS.md) lists the selected versions. Each current report's input_commit identifies a committed snapshot matching its input checksums. Earlier records retain original checksums separately when report labels were normalized.

Reviewed results belong here. Private configuration, credentials, virtual environments, and raw sensitive material remain outside Git.
