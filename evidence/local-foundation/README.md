# Local Foundation Checks

The [local catalog check](local-catalog-check.json) passed on October 13, 2026, America/New_York. It records the foundation commit, input checksums, PostgreSQL version, and measured startup and recovery durations. UTC timestamps fall on October 14.

The [fresh environment check](environment-check.json) passed using a separately downloaded Python 3.14.6 interpreter, an empty package cache, and a new virtual environment. All five project packages imported. uv was upgraded to 0.12.19 after discovering that the older manager could not download this interpreter version; the earlier catalog run used uv 0.11.5 with an already installed interpreter.

| Check | Result | Duration |
| --- | --- | --- |
| Catalog startup and readiness | Passed | 11.904 seconds |
| Restart and record recovery | Passed | 0.383 seconds |
| Container replacement and record recovery | Passed; container identity changed | 6.092 seconds |

One local sample was measured. Startup includes any required image download and readiness wait. Recovery durations cover the restart or replacement command through the successful record query. No application deployment exists yet, and active human effort was not timed. No performance improvement is claimed.

Runtime inspection confirmed idp-local_catalog_data is mounted at /var/lib/postgresql/data. Its ownership labels identify Compose project idp-local and volume catalog_data. The probe record was removed after verification; the named database volume remains available for development.

[The tool version record](../../docs/TOOL_VERSIONS.md) records the selected versions. Reviewed results belong here; private configuration, credentials, virtual environments, and raw sensitive material remain outside Git.

The evidence folder and report descriptions were renamed after verification. Recorded measurements and execution timestamps are unchanged. Each report's input_commit identifies a committed snapshot matching its input checksums; later wording changes do not replace that execution record.
