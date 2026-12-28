# Git says what runs

October 14, 2026, on one machine: a cluster in Docker, with Argo CD.

| What was tried | Result |
| --- | --- |
| A request on the command line | The app answered at its address after 4.6 seconds |
| A new version in Git | Online after 3.9 seconds |
| A version whose image does not exist | The version before it went on answering, and a correction in Git repaired it |
| Somebody changes the number of copies in the cluster by hand | Argo CD put it back after 29 seconds |
| A file that asks for more rights than an app may have | Refused |
| Taking the app away | Everything of it was gone after 31 seconds |

The report has [15 of 15 conditions](verification.json).

Pictures: [all parts running](screenshots/argocd-ready.png), [the healthy app](screenshots/application-healthy.png), [its address](screenshots/verified-endpoint.png), [the image that does not exist](screenshots/invalid-image.png), [after the correction](screenshots/recovered-application.png).

**What this does not show:** AWS, and releases or deletions that somebody asks for. Both came later.

[The long text](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/0566472/evidence/local-delivery/README.md)
