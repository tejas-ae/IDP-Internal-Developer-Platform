# Tool Versions

Recorded October 13, 2026 on macOS with Apple silicon. Versions listed as available still need compatibility checks before their later milestones.

| Tool | Version | Verification |
| --- | --- | --- |
| Project Python | 3.14.6 | Pinned; isolated installation and package imports verified |
| Python build backend | Hatchling 1.32.4 | Pinned in pyproject.toml; package build verified |
| uv | 0.12.19 | Pinned interpreter download and fresh locked installation verified |
| Git | 2.54.0 | Repository and commit identity verified |
| Docker Desktop | 4.95.0 build 242831 | Installed; engine connection verified |
| Docker client | 29.8.2 | Desktop-provided client verified |
| Docker engine | 29.8.2 | Running locally |
| Docker Compose | 5.6.0 | Local configuration validated |
| PostgreSQL | 16.15, image pinned by digest | Record persistence verified across restart and replacement |
| Temporal CLI | 1.9.1 | Installed; bundled Server 1.32.0 and UI 2.54.1; execution starts in Durable workflows |
| kubectl | 1.36.2 | Available; local cluster not created |
| kind | 0.32.0 | Available; node image selection pending Local application delivery |
| Helm | 4.2.3 | Available; chart compatibility checks pending |
| Terraform | 1.15.8 | Available; provider selection and cloud execution pending |
| AWS CLI | 2.34.45 | Available; no account operation performed |

Changing a pinned runtime, dependency, or image requires updating its record and repeating the affected verification. Available tools are not evidence of a verified cloud environment.
