# Your own app

Name a GitHub repository with a `Dockerfile`, and the platform puts it online, in any language. Your code is built and tried out where it cannot reach the cloud, and nothing is created on AWS before it has answered there.

![A new version is tried out in a closed hall at GitHub. In the AWS account it starts next to the old one, and the load balancer leads the visitors over when it is healthy](images/plan-apps.jpg)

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

In the portal: **New service**, **Your own app**, then the address of the repository. Or on the command line:

```sh
uv run --locked idp create guestbook --team demo-team --template own-app \
  --set repository=tejas-ae/idp-example-app --set health_path=/healthz
```

An app reaches nothing outside. With **The app may call other services over HTTPS**, port 443 on the internet is open. The network of the platform stays closed either way.

## If it is not accepted

The first sentence in the portal says what was wrong, for example:

- *Nothing answered on port 8080 within 90 seconds. The app has to listen on 0.0.0.0 and on the port that the variable PORT names.*
- *GET /healthz answered 404. It has to answer 200.*
- *The app needed more than 256 MB of memory.*

Push a correction. The next commit is tried by itself, within a minute.

## Release every push

A switch for each app, under **Services**, or `idp every-push SERVICE_ID --on`. From then on, a push to the branch is enough:

1. The program looks at the branch once a minute. Nothing gets lost while it is off.
2. The newest commit is built and tried out. If it does not answer, the running version is not touched.
3. It starts next to the running version. After ten healthy seconds, the visitors move over.
4. The right image has to run, and the public address has to answer. Then it counts.

Each commit is tried once. If the person who used the switch loses the right to write, it goes off.

## The way back

A version can pass its test and still fail in the cluster. It gets two minutes to become healthy. Then the last good version comes back, without a build, and the portal says why. The old version answers the whole time.

By hand: under **Requests**, choose an earlier request and **Go back to this version**. Every version that was online can come back.

In the [recorded run](MEASUREMENTS.md), a broken version was among five changes in a row. All 1,309 requests were answered, and none by the broken one.

## What keeps this safe

- **The build has no identity.** It holds no secret and cannot ask AWS for anything.
- **Only the tested image goes online.** Its checksum is compared before it is published, and again when it runs.
- **Whose repositories are allowed** is part of the [template](../templates/own-app/template.json), under `owners`. Changing that takes a review.
- **A running app** has no account in the cluster, a fixed amount of memory and half a CPU, and it does not learn the names of its neighbours.

## Limits

- Public repositories, one container, one port, HTTP.
- The password of a [database](DATABASES.md) is the only secret that an app can get.
- For a few seconds of every change, both versions answer. The new one has to get along with the old one.
- Going back changes the code and not the data.
