# Internal Developer Platform

A learning project for a controlled service lifecycle: request a Python service, follow provisioning, release changes through Git, and remove its environment when finished.

The target is one AWS account and region, one shared EKS cluster, one development environment, and one maintained Python template. The first AWS lifecycle is database-free. PostgreSQL and a small portal follow after that lifecycle is verified.

## Current status

The local foundation and authenticated catalog request flow are implemented. The CLI signs in, creates requests, lists services, inspects records, and follows operation status. Team isolation, concurrent retries, transactional rollback, and restart recovery have been checked locally. Requests remain accepted while durable workflow execution, application deployment, and AWS deployment are built.

## Local setup

Follow [the local setup guide](docs/LOCAL_SETUP.md), then run:

    make setup
    make imports
    make db-check

Continue with [catalog, login, and developer commands](docs/CATALOG_API.md):

    make catalog-init
    make identity-up
    make api

The database check inserts an isolated probe, restarts PostgreSQL, replaces its container, verifies the same record twice, and writes timing evidence. It preserves the named database volume.

## Project map

- [Architecture and ownership](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Measurement definitions](docs/MEASUREMENTS.md)
- [Build log](docs/BUILD_LOG.md)
- [Catalog API and developer commands](docs/CATALOG_API.md)
- [Local foundation checks](evidence/local-foundation/README.md)

Learning explanations, exercises, and detailed decision reasoning live in the separate private [learning repository](https://github.com/tejas-ae/internal-platform-learning). This repository holds implementation, operating instructions, and reviewed verification evidence.

## License

MIT. See LICENSE.
