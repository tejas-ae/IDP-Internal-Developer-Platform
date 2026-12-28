# The catalog keeps what was written into it

October 14, 2026, on one machine, before anything existed on AWS.

| What happened to the database | Result | Time |
| --- | --- | ---: |
| It was only asked | It answered | 0.75 s |
| It was restarted | The record was still there | 0.40 s |
| Its container was replaced by a new one | The record was still there | 6.05 s |

The reports are about [the database](local-catalog-check.json) and [a fresh Python environment](environment-check.json), in which every package of the project could be loaded.

**What this does not show:** restoring a backup, and anything on AWS. The database was already running when the clock started.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/local-foundation/README.md)
