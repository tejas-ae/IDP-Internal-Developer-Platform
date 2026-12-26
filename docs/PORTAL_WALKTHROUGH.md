# Screenshots and video of the finished portal

This page says when, where and how the owner takes the final pictures. They follow one small app from the request to its removal, so the pictures tell a story and the video can use the same order. It takes about half an hour, and the service costs a few cents until it is deleted again.

## Before you start

- The [watching program](SERVICE_REQUESTS.md#start-it), the portal API and the portal are running, and the AWS login is fresh.
- Open `http://127.0.0.1:5173/login/` and sign in as `developer`. Pictures of the demo prove nothing about AWS, so take none of them for this story.
- Use a browser window of about 1440 by 900 points and the theme that the portal opens with, unless the list says otherwise.

On a Mac press **Shift-Command-4**, then the **space bar**, and click the browser window. Move the pointer out of the way first.

Put the files into `evidence/developer-portal/screenshots/` with the names they got. Do not rename, crop or edit them. Keep passwords, the sign-in page, account numbers, the address of the load balancer and other windows out of the picture. The address of a service stands below its last step only, so choose another step before you take a picture.

## The pictures

| # | Do this | Then take | What it shows |
| --- | --- | --- | --- |
| 1 | Open the home page and wait until the line has run through | The first screen | How a request becomes a running service |
| 2 | Scroll to **Architecture**, choose drawing A-101 and one step | The drawing with its explanation | How the parts work together |
| 3 | In the portal: **New service**, **Your own app**. Name `guestbook`, repository `tejas-ae/idp-example-app` | The filled form | All that a developer has to know |
| 4 | Send it and wait a few seconds | Overview, while **Build and test** is in progress | The code is tried out before anything exists on AWS |
| 5 | Wait about eight minutes | Overview, **Completed**, first step chosen | Every step has its own record |
| 6 | Step **Build and test**, tab **Evidence** | The commit of the app and the image | Where the statement comes from |
| 7 | **Services** | The card with **Healthy now** | The API asks the app itself and says when it did |
| 8 | Further down on the same page, switch on **Release every push** | The switch, and what it says | A developer only pushes from now on |
| 9 | On GitHub, open [server.mjs](https://github.com/tejas-ae/idp-example-app/blob/main/server.mjs) of the example, press the pencil, change the words **It runs.** and commit. Touch nothing in the portal and wait four minutes | Overview, generation 2, **Completed** | The push went online by itself, at the same address |
| 10 | **Requests**, choose generation 1 in the history | The earlier version with **Go back to this version** | Every version that was online can come back |
| 11 | **Requests**, then **Compare requests** | Both requests with their commits and images | What is different, without calling it better |
| 12 | **Architecture**, **Trust boundaries** | The map and the text next to it | Who may do what. A design, not a live check |
| 13 | Overview once in the light theme, and once in a narrow window | Both | The other theme and the phone layout |
| 14 | **Delete** next to the name | The dialog, before the name is typed | Nobody deletes by a slip |
| 15 | Type the name and wait about nine minutes. Then **Services** and the link that shows deleted ones | The deleted service with its three steps | The removal was checked by a second program |

The name `guestbook` stays reserved afterwards. For another round, choose another one.

## The video

About five minutes, in your own words, with the same service. Say what is recorded and what is not. Long waits can be cut, but say so.

| Part | Screen | What to explain |
| --- | --- | --- |
| 1 | Home page | What the platform is for, and the six steps of a request |
| 2 | The form | A developer asks here and nowhere else. They name a repository and need no account in the cloud |
| 3 | Build and test | The code is foreign, so it is built where it cannot reach AWS. Nothing is created before it answered |
| 4 | Overview, step by step | Which system does each step, and what must be true before it counts. A filled icon is recorded, a dotted one means the catalog does not know |
| 5 | Evidence tab | A result names its commit and image, so it can be checked later |
| 6 | Services | Asking for a service and seeing it healthy are two different facts |
| 7 | Release every push | A push goes online by itself. The old version answers until the new one is ready. If the new one is broken, the last good one stays or comes back |
| 8 | Architecture | The runner may change infrastructure, the publisher may push images, and neither may do both |
| 9 | Delete, and the deleted service | Both writers are blocked first, then things go in order, and a second program looks for leftovers |

Chapters and the transcript come from the finished recording, never from this plan. Look through the video for private information before it leaves your Mac.

## Still open

A session with VoiceOver, since automated rules cover only a part of accessibility. [How the portal looks, and why](PORTAL_DESIGN.md#checks)
