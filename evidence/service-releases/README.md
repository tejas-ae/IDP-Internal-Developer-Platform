# The first release on AWS

October 16, 2026.

| What was tried | Result | Report |
| --- | --- | --- |
| A release on one machine, with invented answers from AWS | 18 of 18: the worker was ended after the success, and its replacement gave the same result after 15.8 seconds | [Check](execution-check.json) · [Second look](execution-independent-audit.json) |
| Create a service on AWS | 5 of 5, after two stops | [Check](aws-create-identity-recovery-check.json) · [Second look](aws-create-identity-recovery-independent-audit.json) |
| Release its second version on AWS | 12 of 12, in 69 seconds. The address, the roles and the repository stayed. The worker was ended here as well, and its replacement needed 15.9 seconds | [Check](aws-release-check.json) · [Second look](aws-release-independent-audit.json) |

**The two stops:** a VPN had changed the address of the Mac, so [the cluster was not allowed](aws-create-check.json), and later [one question to AWS took too long](aws-create-recovery-check.json). Both times a second look proved that nothing had been made, and the same request went on.

Pictures: [the release on one machine](screenshots/execution-checks.png), [the release on AWS](screenshots/aws-release-checks.png).

**What this does not show:** whether visitors notice a release. That was measured [in December](../aws-install/portal-release-check.json).

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/service-releases/README.md)
