# Internal Developer Platform

A learning project for a controlled service lifecycle: request a Python service, follow provisioning, release changes through Git, and remove its environment when finished.

The target is one AWS account and region, one shared EKS cluster, one development environment, and one maintained Python template. The first AWS lifecycle is database-free. PostgreSQL and a small portal follow after that lifecycle is verified.

## Current status

Local foundation local foundations are being implemented. The source packages are scaffolds; there is no platform API, workflow, application deployment, or AWS environment yet. Completion is tied to recorded verification.

## Local setup

Follow [the local setup guide](docs/LOCAL_SETUP.md), then run:

    make setup
    make imports
    make db-check

The database check inserts an isolated probe, restarts PostgreSQL, replaces its container, verifies the same record twice, and writes timing evidence. It preserves the named database volume.

## Project map

- [Architecture and ownership](docs/ARCHITECTURE.md)
- [Build sequence](docs/ROADMAP.md)
- [Measurement definitions](docs/MEASUREMENTS.md)
- [Build log](docs/BUILD_LOG.md)
- [Local foundation evidence](evidence/local-foundation/README.md)

Learning explanations, exercises, and detailed decision reasoning live in the separate private [learning repository](https://github.com/tejas-ae/internal-platform-learning). This repository holds implementation, operating instructions, and reviewed verification evidence.

## License

MIT. See LICENSE.
