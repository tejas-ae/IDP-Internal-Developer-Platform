# Security

## Report a security problem

Please do not open an issue for it. Use the [private form](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/security/advisories/new) instead, which only the maintainer can read.

Say what you did, what happened, which commit you used, and whether it was local or on AWS. Leave passwords, keys and account numbers out.

One person maintains this project, so no response time is promised. Fixes go into `main`. There are no older versions that receive them separately.

## Before you rely on it

The platform has run on AWS, but it is not finished for a whole company. The [status page names what to add](docs/STATUS.md#before-a-whole-company-depends-on-it). For security, these matter most:

- The sign-in server runs in development mode and without HTTPS. Keep it, the API and the portal on the operator's own machine, and never open their ports to the internet.
- Web services answer over plain HTTP.
- The program that creates and deletes services works with the AWS rights of the person who started it. Give that person a second factor.
