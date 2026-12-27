# Run your own app

A developer names a GitHub repository, and the platform puts the app online: with a public address, health checks, releases and a clean removal. Any language works, as long as there is a `Dockerfile`.

The code is foreign to the platform. So it is built and tried out in a place that cannot reach the cloud, and nothing is created on AWS before the app has answered there.

```mermaid
flowchart LR
    Ask["Repository, branch,<br/>path, memory"] --> Build["GitHub builds the newest<br/>commit and starts it once"]
    Build -->|no answer| Reason["The portal says why.<br/>Nothing was created"]
    Reason -->|next commit| Build
    Build -->|200| Create["Repository, roles and<br/>load balancer on AWS"]
    Create --> Publish["Exactly this image<br/>is published"]
    Publish --> Argo["Argo CD starts it"]
    Argo --> Proof["Its image runs and<br/>its address answers"]
```

## What an app has to do

| Rule | Why |
| --- | --- |
| There is a `Dockerfile` at the top of a public repository | The platform reads the code without any account |
| It listens on all addresses, on the port in the variable `PORT` (8080) | The load balancer comes from outside the container |
| One path answers with status 200 when the app is ready. The developer names it, `/` by default | This is how everybody finds out that it works: the test run, the cluster, the load balancer and the health check |
| It works as an ordinary user and writes only to `/tmp` | It runs as user 10001 with a read-only disk |
| It fits into the memory that was chosen: 256 MB, 512 MB or 1 GB | It gets this memory for sure, and never more |
| It answers within 90 seconds after its start | Then the start counts as failed |

`APP_COMMIT` holds the commit that was built, `SERVICE_ID` and `SERVICE_GENERATION` the identity in the catalog. When the platform wants an app to end, it sends `SIGTERM` and waits 15 seconds. An app that finishes its open requests in that time loses none of them.

[idp-example-app](https://github.com/tejas-ae/idp-example-app) does all of this in 60 lines and explains how to try an app with the same limits on your own machine.

## Put it online

In the portal: **New service**, **Your own app**, then the repository. An address copied from the browser is fine. On the command line:

```sh
uv run --locked idp create guestbook --team demo-team --template own-app \
  --set repository=tejas-ae/idp-example-app --set health_path=/healthz
```

If there is no Dockerfile on that branch, the API says so at once. Everything after that is done by the [watching program](SERVICE_REQUESTS.md).

Outgoing traffic is closed. With **The app may call other services over HTTPS**, port 443 on the internet is open. The network of the platform and the metadata of the machine stay closed either way.

## If the build fails

The first sentence in the portal says what was wrong, for example:

- *Nothing answered on port 8080 within 90 seconds. The app has to listen on 0.0.0.0 and on the port that the variable PORT names.*
- *GET /healthz answered 404. It has to answer 200.*
- *The app ended with exit code 1. It runs as user 10001, and only /tmp can be written. Its last line was: …*
- *The app needed more than 256 MB of memory.*
- *The image was not built. ERROR: failed to solve: …*

Push a correction. The program looks at the branch once a minute and builds the next commit on its own. The same commit is not built twice, unless the operator asks for it with `service_requests.py create NAME`. Other requests are not held up.

If the request itself was wrong, cancel it with the button next to its name. That is possible as long as nobody works on it, because nothing exists yet.

## Release

**Release** takes the newest commit of the branch and tests it in the same way. If it does not answer, the release is closed and the running version stays. If it does, the new version starts next to the old one. When it has been ready for ten seconds in a row, the old one keeps answering for 15 more, until the load balancer has moved on, and only then is asked to end. The address stays the same.

### Release every push

**Release every push** is a switch for each app, under **Services** in the portal. On the command line it is `idp every-push SERVICE_ID --on`.

```mermaid
flowchart LR
    Push["Push to<br/>the branch"] --> Look["Seen within<br/>a minute"]
    Look --> Test["Built and tested<br/>on GitHub"]
    Test -->|no answer| Stays["The running version<br/>was never touched"]
    Test -->|200| Start["Started next to<br/>the running one"]
    Start -->|healthy| Online["Online, and checked<br/>from outside"]
    Start -->|not healthy| Back["The last good<br/>version comes back"]
    Stays -->|next push| Push
    Back -->|next push| Push
```

The watching program compares the branch with the last commit that it built, once a minute. It asks for the release in the name of the person who used the switch. [The demo](PORTAL_DEMO.md#what-somebody-can-do-there) plays all of this without an account.

- **Nothing gets lost.** What counts is where the branch is now, not a message from GitHub. If the program was off, it finds the push when it starts again.
- **Only the newest commit is released** after several pushes in a row.
- **Each push is tried once.** If it fails, the portal says why, and the next push is tried.
- **The rights stay the same.** If this person loses write access to the team, the switch goes off.

### If a new version is not healthy

An app can pass its test run and still fail in the cluster, for example because something is different there. Kubernetes gives it two minutes to become healthy. If it does not, the platform goes back by itself:

1. It reads in the cluster what went wrong, and closes the release with this reason.
2. In the same transaction it asks for the last good version, so there is always one of the two on record.
3. This version takes the way of every release: a new commit in Git, Argo CD, and the check from outside. Its image exists already, so nothing is built.

The old version is still running when the new one fails, so it answers the whole time.

| What happens | What the program does |
| --- | --- |
| The cluster started the new version, and it does not become healthy | Goes back |
| It is healthy first, and fails before the release is recorded | Goes back. The old version has ended by then, so there is a gap of a few minutes |
| The cluster, AWS or the network does not answer | Stops, and a person continues. Nobody knows yet whether the version is bad |
| The version that comes back is not healthy either | Stops for a person. A way back never starts another one |
| A version fails hours later | The portal shows it. Go back by hand |

### Go back by hand

Under **Requests**, choose the earlier request, then **Go back to this version**. Every version that was online can come back, after about a minute. The newest push is not released again after that, but the next one is. On the command line, name the request that brought the version online:

```sh
uv run --locked idp release SERVICE_ID --expected-generation 4 --version-of OPERATION_ID
```

## The first app on AWS

On December 26, 2026 the [example app](https://github.com/tejas-ae/idp-example-app) went the whole way through the portal, with a real browser: created, released, once refused, deleted.

| Step | Creation, seconds | Last release, seconds |
| --- | ---: | ---: |
| Build the image and try it out on GitHub | 45 | 45 |
| Create repository, roles and workflow. A release compares them with the records | 73 | 4 |
| Connect the publisher | 27 | |
| Compare the image and publish it | 93 | 66 |
| New version in Git, Argo CD starts it | 19 | 13 |
| Load balancer, until the address answers | 174 | |
| Compare what runs, record the result | 5 | 20 |

Two things went wrong and are corrected:

- **The last check refused an app that was online.** It asked Argo CD which image runs. Argo CD leaves that out here, because it may not read Pods in the whole cluster. The check now reads the Pods themselves. After this correction the creation was continued, and it was finished 23 seconds later.
- **A release lost one request.** A probe asked the address twice a second, and 1 of 261 requests got no answer. The old version had ended before the load balancer moved on. An old version now answers for 15 seconds longer. The first release with this change still replaced a version with the old rule, and lost 1 of 269 requests at the same point. In the release after that, all 310 requests were answered.

Two things were broken on purpose, both by an app that listens on `127.0.0.1`:

- **A new request.** The portal said why after 149 seconds. Nothing had been created, and the request was cancelled.
- **A release.** It was refused after its test run. The running version answered all 307 requests meanwhile.

From inside the app, nothing answered: not the metadata of the machine, not the login of the cluster, not the Kubernetes API and not the internet. [Report with 12 checks](../evidence/aws-install/own-app-check.json)

## The first pushes on AWS

On December 26, 2026 a second test service followed a branch of the [example app](https://github.com/tejas-ae/idp-example-app). Its creation was the first one of an own app that ran from the request to the result without any help, in 7 minutes and 49 seconds. Then the switch was used, and nobody pressed **Release** any more.

| What was pushed | What happened | Time from the push |
| --- | --- | ---: |
| A new headline | Online by itself | 3 min 31 s |
| A version that answers 500, but only inside a cluster | It passed its test run, was started, and was taken back. The good version was recorded as online again | 5 min 23 s |
| The correction | Online by itself | 3 min 31 s |

Up to a minute of that is the time until the program looks at the branch again. The broken version had two minutes to become healthy. After that, the way back took 34 seconds.

Then a person chose the first version in the history. It was back after 47 seconds, without a build. The newest push was not released again.

A probe asked the address twice a second the whole time. **All 1,309 requests during these five changes were answered, and none of them by the broken version.** For six to eight seconds of a change, the old and the new version answered in turn. [Report with 15 checks](../evidence/aws-install/push-check.json)

## Use a database

An app can use a [PostgreSQL database](SERVICE_TEMPLATES.md) of its team. Several apps can share one. Each of them gets a user and a database of its own there and cannot look into the others.

In the portal, the page of an app has a line called **Database**. **Use one** opens the list of your team's databases, and the form for a new app offers them too. The same on the command line:

```sh
uv run --locked idp use-database APP_ID --database DATABASE_ID --expected-generation 3
```

The version that runs is started once more, without a new build. This time it finds:

| Variable | Content |
| --- | --- |
| `DATABASE_URL` | `postgresql://user:password@address:5432/name?sslmode=verify-full&sslrootcert=/etc/platform/database-ca.pem` |
| `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`, `PGSSLMODE`, `PGSSLROOTCERT` | The same in parts, as most drivers read them |

`verify-full` means that the app checks who answers before it sends its password. The certificates of AWS are in that file.

```mermaid
flowchart LR
    Choose["Somebody chooses<br/>a database"] --> User["A user and a database<br/>of its own on the server"]
    User -->|no answer| Closed["The release is closed.<br/>The app was not touched"]
    User -->|signed in once| Secret["Its password goes into<br/>one Secret in the cluster"]
    Secret --> Start["The same version starts<br/>next to the running one"]
    Start -->|healthy| Online["Online with<br/>its database"]
    Start -->|not healthy| Back["The version without it<br/>comes back, its user is locked"]
```

- **The app makes its own tables.** The user owns its database and can do everything in it. A new version that changes tables runs next to the old one for a few seconds, so both have to get along with them.
- **Every push is tested with a database too.** It is an empty PostgreSQL on GitHub, with the same variables, rights and encryption.
- **An app that needs one to start** names it in its first request: `idp create shop --team demo-team --template own-app --set repository=… --database DATABASE_ID`.
- **`--none` ends the use.** The user is locked and the data stays. Whoever connects the app to the same database again finds its data.
- **A database that is in use cannot be deleted.** The answer names the apps. A deleted app leaves its data there, and the data goes with the database.

| Risk | What prevents it |
| --- | --- |
| Somebody reads the password | It exists in one Secret in the cluster, for this app only. Git has the name of the Secret. The catalog, the portal, GitHub and the logs have nothing. The server gets a checksum of it |
| The app becomes the administrator | It never gets that password. AWS keeps it and changes it every seven days |
| An app reads the data of another one | Its user may enter only its own database |
| The database gets a public address, so that the platform can reach it | A small Pod in the cluster passes bytes on for about a minute. The encryption goes through it, so it cannot read them |
| A foreign app opens connections until nobody gets one | At most 20 for each app |
| The program stops halfway | What it is about to make is on record first. The next look finishes it or takes it away |

### The first app with a database on AWS

On December 27, 2026 the [guestbook](https://github.com/tejas-ae/idp-example-app) from the example repository ran on AWS without a database first. Then somebody chose one in the portal, and a visitor left a line.

| What was changed | Seconds until it was recorded | What the visitor found |
| --- | ---: | --- |
| The database was connected | 52 | An empty guestbook |
| A new version | 155 | The new version, and the line from before |
| A version that answers 500, but only inside a cluster | 249, and 34 for the way back | Never the broken version. A line that was written meanwhile stayed as well |
| No database | 31 | The app still ran, without a guestbook |
| The same database again | 45 | All three lines again |

A probe asked the address twice a second. **All 1,123 requests during these changes were answered.**

Making the user and its database took 16 of the 52 seconds. Seen from inside the server, the app was signed in as its own user over TLS 1.3, without any special right. A second user, made for this test, got into its own database and was refused by the one of the guestbook. Without encryption nobody got in.

While the app used the database, nobody could delete it. After the use had ended, the app no longer reached the server at all.

Three things went wrong. All of them are corrected, and none of them touched the app or its data:

- **The app did not wait for its turn.** It was requested while an operator still created the database, both needed the same lock, and it gave up. Nothing of it existed yet, and it was started again by hand. An operation now [waits for the one before it](SERVICE_REQUESTS.md#what-has-to-be-true-before-it-starts-one).
- **The portal did not say why.** It only spoke of a conflict when the used database could not be deleted. Now it names the app, as the API does.
- **The deletion could not end.** After 514 seconds everything of the app was gone. But its user had been locked, the catalog had noted when, and the last look took this for a lost record. After the correction the deletion was continued and ended in 11 seconds.

[Report with 20 checks](../evidence/aws-install/app-database-check.json)

[Rules](../src/platform_core/app_database.py) · [The way to the database](../src/platform_core/database_access.py) · [Catalog](../migrations/versions/catalog_app_databases.py) · [Tests of the users](../tests/test_app_database.py) · [Tests of the way](../tests/test_database_access.py) · [Tests of the catalog](../tests/test_app_database_catalog.py)

## What keeps this safe

| Risk | What prevents it |
| --- | --- |
| The code tries to reach AWS while it is built | The [build job](../.github/workflows/build-app.yml) has no secret and no permission to ask for an identity. Its containers have no privileges |
| The image is exchanged between the test and the cloud | The job records the checksum of the image. The [publishing job](../scripts/publish_service_image.py) compares it before it signs in, and the catalog accepts no other image for this request |
| The app attacks the job that publishes it | That job reads the image as a file and never starts it |
| Somebody has a foreign repository built | Whose repositories are allowed is part of the [template](../templates/own-app/template.json), so it takes a review to change it |
| A build prints commands for GitHub into its log | The log is marked, so GitHub does not read it |
| The app reads the network or other services | No outgoing traffic without the switch, no account in the cluster, no names of its neighbours |
| It takes the machine away from others | Fixed memory, half a CPU, 512 MB of disk |
| "Online" is only a claim | Argo CD has to have rolled out exactly this version, every Pod has to run the tested image, as the machine reports it, and the public address has to answer |

An app does not tell which version it is, so the platform does not ask. The [web service that comes with it](../templates/python-http/app.py) answers with its identity. An app is recognized by the checksum of its image instead.

## Set it up for your organization

`owners` in the [template](../templates/own-app/template.json) lists the GitHub accounts whose repositories may be built. Everything else is part of the [installation](AWS_INSTALL.md). An older installation has to be [brought up to date](AWS_INSTALL.md#bring-an-installation-up-to-date) first.

## Limits

- Public repositories only. A private one needs an app on GitHub with read access.
- One container, one port, HTTP.
- The password of a [database](#use-a-database) is the only secret that an app gets. It changes only when the app is disconnected and connected again.
- A network rule in the cluster names addresses and no databases. An app with a database can therefore knock at the port of another one, but it has no user there.
- A backup holds the whole server, so the data of one app cannot be restored alone.
- A build costs two to four minutes of the GitHub Actions quota, also for each push that is released by itself.
- For a few seconds of every change, both versions answer. A new one has to get along with the one before it.
- Going back changes the code, not the data. An older version has to understand what a newer one has stored.

[Rules](../src/platform_core/own_app.py) · [Build job](../scripts/build_own_app.py) · [Catalog](../migrations/versions/catalog_own_apps.py) · [Pushes and the way back](../migrations/versions/catalog_automatic_releases.py) · [Tests of the job](../tests/test_own_app_build.py) · [Tests of the catalog](../tests/test_own_app_catalog.py) · [Tests of the way back](../tests/test_automatic_releases.py)
