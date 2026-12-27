# The demo, and how to put the site online

Somebody who hears about the platform should be able to try it before anything is installed. The demo is the portal itself, with a small platform behind it that exists only in the browser. It asks no server for anything and creates nothing on AWS.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/demo-dark.jpg">
  <img src="images/demo-light.jpg" alt="The demo while a service is created: the log of the platform on the left, and next to it the parts of the infrastructure. Most of them exist, the load balancer is being created, and the public address is not there yet">
</picture>

## Four addresses

| Address | What it is | Who it is for |
| --- | --- | --- |
| `/` | The home page. Both ways in are on its first screen and at the top | Everybody |
| `/demo/` | The demo. A strip at the top says so on every page | Everybody, without an account |
| `/login/` | The sign-in. Where no platform is connected, it is closed and says so | Your team |
| `/app/` | The portal with real services. Without a sign-in it shows the sign-in page instead | Your team |

Before, one button called "Dashboard" opened a portal that was a demo until somebody found the switch in a dialog. Now the address decides, so nobody can take one for the other. Links from before still work: one that names the demo opens the demo, and one that names a real service opens the portal.

## What somebody can do there

The visitor is the developer and the operator. A guide leads through the whole life of a service and ticks off what is done:

1. **Request a service.** All six [kinds of services](SERVICE_TEMPLATES.md) are there, with the real form, settings and prices.
2. **Watch it.** The log says what the real program says, and every part of the infrastructure appears when it is created.
3. **Open it.** The page of the service is drawn by the demo. It is asked again and again, so a gap would be visible.
4. **Release it.** The old version answers until the new one is ready. The new version can also be broken on purpose, and then the running one stays.
5. **Push a commit.** The example `guestbook` is an app that [follows its branch](OWN_APPS.md#release-every-push). Nobody asks for this release: the platform sees the commit within a minute, builds and tests it and puts it online. The visitor says how the new version ends. It works, it fails its test run, or it fails only in the cluster. Then the platform [takes it back](OWN_APPS.md#if-a-new-version-is-not-healthy) and says why.
6. **Give it a database.** The team of the example has one. `guestbook` gets [a user and a database of its own](OWN_APPS.md#use-a-database) there, and its running version starts once more.
7. **Let an agent ask.** A coding agent wants to put an app online. The visitor reads [what exactly it proposes](CODING_AGENTS.md) and says yes or no. Only then it becomes a request.
8. **Delete it.** Everything goes in the [real order](SERVICE_REMOVAL.md#order), and a last search finds nothing.

More that is worth a try:

- Push twice in a row, and see that only the newest commit is built.
- Switch off **Release every push** under **Services**. The next commit then waits until somebody releases it.
- [Go back to an earlier version](OWN_APPS.md#go-back-by-hand) from the history under **Requests**. The platform does not overrule this choice.
- Approve or refuse the plan of a database or a bucket.
- Try to delete the database while `guestbook` uses it. The portal refuses and names the app.
- Open **Spending** and see [what each service costs](SERVICE_REQUESTS.md#what-a-service-costs). The prices are real, and at 60 times the speed they are easy to watch.
- Move the deleted `notifications` [into the archive](SERVICE_REQUESTS.md#keep-the-lists-short) under **Services**, and bring it back.
- Stop a deletion halfway, look at what is left, and let it continue.
- Request two web services at once and see the second one wait.
- Reload the page in the middle.

## What is real and what is not

| | |
| --- | --- |
| **The order of the steps and their words** | Real. They are taken from the [program that carries out requests](../scripts/service_requests.py) |
| **The seconds** | Real. They are those of [recorded runs on AWS](../evidence/aws-install/README.md), and [a test compares every one](../portal/src/demo/demo.test.ts) with its report. For a machine, a database, a bucket and a queue, the reports have the whole time from the approved plan to the result. How it is shared between the steps is made up |
| **The rules** | Real. One web service after the other, a deletion before a release, no change while a request is at work, a name stays reserved. The branch of an app is looked at once a minute, and each commit gets one try |
| **Commits, checksums, addresses and names of resources** | Made up. A push never reaches GitHub, and every address ends in `.example`, which belongs to nobody |
| **An app of your own** | It is not built or opened. The demo takes any public repository, while a real platform only takes [those of its owners](OWN_APPS.md#set-it-up-for-your-organization) |

A web service takes about seven minutes, as on AWS. The switch at the top makes it 10 or 60 times as fast. It hurries only while there is something to wait for.

The demo lives in one browser tab. A reload or a look at the home page loses nothing, and **Start over** or closing the tab ends it.

## How it works

Only what somebody did is stored, with the moment on the clock of the demo: this request, this push, this approval, this stop. Everything on the screen is worked out from that list and the current time: how far a request is, what the log says, what exists, who answers at an address. So nothing can get out of step, whatever the speed, and an old moment can be shown again. That is what **Watch replay** does.

What the platform asks for by itself follows from the list as well. A push is released at the next look at its branch, and the way back begins in the moment in which the bad release is closed. A tab that was in the background for an hour finds the same as one that was watched. [A test](../portal/src/demo/demo.test.ts) lets visitors push, release, stop, switch and change the database in random order, and nothing that was shown before may change.

[What each kind of request does](../portal/src/demo/script.ts) · [What is stored](../portal/src/demo/world.ts) · [What follows from it](../portal/src/demo/run.ts) · [What the platform asks for by itself](../portal/src/demo/automatic.ts) · [Clock and storage](../portal/src/demo/store.ts)

## Put the site online

```sh
cd portal
npm ci --ignore-scripts --no-audit --no-fund
npm run build:public
```

The folder `portal/dist` is the whole site. Any web host that serves files at the root of a domain will do, without rules for redirects, because every address has a file of its own. The home page and the demo work right away.

**Upload only this folder.** Then the host needs no access to the repository. With Vercel it is one command:

```sh
npx vercel deploy dist --prod --project dist
```

`dist` is the name of the project as well, because Vercel named it after the folder on the first day. **[idp-tejas-ae.vercel.app](https://idp-tejas-ae.vercel.app)** is online this way since December 26, 2026.

**The security headers come along.** The build writes them into `vercel.json`, and into `_headers` for Netlify and Cloudflare Pages. Another host needs the same lines in its own settings.

| Header | What it does |
| --- | --- |
| `Content-Security-Policy` | The page loads its own files and nothing else. A script that somebody slips in does not run, and no other site can show the page in a frame |
| `Strict-Transport-Security` | The browser stays with HTTPS |
| The other three | No guessing of file types, no full addresses for other sites, no camera, microphone or location |

They were checked on the live site from outside, by playing the demo and by trying to break in: a script that was slipped in did not run, another server could not be asked, and a frame on another site stayed empty. [How they are made](../portal/src/headers.ts)

**Never open the development server to the internet**, for example through a tunnel. `npm run dev` is made for your own machine. Before version 8.3.7, its tool let strangers who could reach it [run programs there](https://github.com/advisories/GHSA-p4f5-76q4-ffq7).

`build:public` works in an [installation](AWS_INSTALL.md) too, where the reports for the tests are missing. It leaves out the sign-in settings in your own `.env.local`. They lead to your machine, and a visitor would be sent to theirs. Instead, the form on the sign-in page is closed. It looks at nothing that somebody types, and both fields are empty again before the answer comes: the sign-in is switched off, nothing was sent or saved, and the source code and the demo are open to everybody. To connect a real identity server, set the three public `VITE_OIDC_*` values and build with `npx vite build`, and let the host pass `/api` on to the platform API. The address of the site has to be registered [with the identity server](PORTAL_CONNECTION.md), and both have to use HTTPS. **Read [what is missing for production](../portal/README.md#connect-a-live-catalog) first.** The portal can create and delete real resources.

The home page, the sign-in page and the demo link to this repository. For a private copy of it, set `isPublic` in [repository.ts](../portal/src/repository.ts) to `false`. A visitor would only find "404" there, so these pages then leave the links out, and the demo has no page with the guides. The portal behind the sign-in always has the links.
