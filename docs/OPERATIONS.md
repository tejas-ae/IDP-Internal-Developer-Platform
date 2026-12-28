# Operate

What you do once the platform runs: keep it up to date, know whether the services are well, and know what they cost.

## Updates

[Four commands](AWS_INSTALL.md#bring-an-installation-up-to-date) bring an installation to the newest version. They save a backup of the catalog first and compare every row afterwards.

## Is everything well?

The API asks every web service every 30 seconds at the path that its developer named. The portal shows the answer: **Healthy now** with the time, or **Not answering** since when. One missed answer changes nothing, two in a row do.

A machine, a database, a bucket or a queue cannot be asked like that. For them, the portal shows the result of the last check.

`HEALTH_CHECK_SECONDS` changes the pause, and `0` turns the check off. Nobody is alerted yet. A change stands in the log of the API as `service_health_changed`.

## What it costs

The page **Spending** counts live what every service has cost this month, and `idp spending` shows the prices behind it. It is an estimate: the list price of the chosen size, times how long the service exists. Traffic, stored files and messages come on top.

| Part | About |
| --- | --- |
| The platform itself, also without any service | $7.83 a day |
| A web service, for its load balancer | $24 a month |
| A machine or a database, in the smallest size | $13 to $14 a month |

AWS shows what was really spent a day later. To see it for each service, switch on the tag `ServiceId` as a cost allocation tag in the billing settings.

## Put the site online

The home page, the documentation and the demo are plain files. No server, no database, no account:

```sh
cd portal
npm ci --ignore-scripts --no-audit --no-fund
npm run build:public
npx vercel deploy dist --prod --project dist
```

Any other host will do, too. Upload only the folder `dist`. The security headers are in it, for Vercel, Netlify and Cloudflare Pages.

To connect a real sign-in, set the three public `VITE_OIDC_*` values, build with `npx vite build`, and let the host pass `/api` on to the API. Both have to use HTTPS.

**Never open the development server to the internet.** It is made for your own machine.

If your copy of the repository is private, set `isPublic` in [repository.ts](../portal/src/repository.ts) to `false`. The site then leaves out every link into it.

## The demo

The demo on the site is the real portal with a small made-up platform in the browser. A visitor can create, push, break, connect and delete, and everything takes as long as it did on AWS, or up to 60 times faster. Nothing is sent anywhere.
