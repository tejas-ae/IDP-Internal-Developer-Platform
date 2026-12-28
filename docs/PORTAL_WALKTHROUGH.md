# Screenshots and video of the finished portal

This page says when, where and how the owner takes the final pictures. They follow one small app and its database from the request to the removal, so the pictures tell a story and the video can use the same order. It takes a bit more than an hour, most of it waiting. App and database cost a few cents until they are deleted again.

## Before you start

- The portal API and the portal are running, and the AWS login is fresh.
- The [watching program](SERVICE_REQUESTS.md#start-the-program) runs too, and for this round it may create databases by itself: `watch --kinds python-http own-app postgres-database`.
- Open `http://127.0.0.1:5173/login/` and sign in as `developer`. Pictures of the demo prove nothing about AWS, so take none of them for this story.
- The door for agents is open, and your coding agent is [connected](CODING_AGENTS.md#connect-one).
- Under **Services**, move what is left from earlier tests [to the archive](SERVICE_REQUESTS.md#keep-the-lists-short). Then the pictures show only this story.
- Use a browser window of about 1440 by 900 points and the theme that the portal opens with, unless the list says otherwise.

On a Mac press **Shift-Command-4**, then the **space bar**, and click the browser window. Move the pointer out of the way first.

Put the files into `evidence/developer-portal/screenshots/` with the names they got. Do not rename, crop or edit them. Keep passwords, the sign-in page, account numbers, the address of the load balancer and other windows out of the picture. The address of a service stands below its last step only, so choose another step before you take a picture.

## The pictures

| # | Do this | Then take | What it shows |
| --- | --- | --- | --- |
| 1 | Open the home page and wait until the line has run through | The first screen | How a request becomes a running service |
| 2 | Scroll to **The platform, taken apart** and point at **Remember**. Then **Architecture**, drawing A-101 and one step, and then **Coding agents**, **You read** | All three drawings with their explanations | What a request passes, how the parts work together, and what an agent may do |
| 3 | In the portal: **New service**, **PostgreSQL database**. Name `guestbook-db`, keep the rest and send it | None yet. It takes eight minutes, and the app waits for its turn |  |
| 4 | **New service**, **Your own app**. Name `guestbook`, repository `tejas-ae/idp-example-app` | The filled form | All that a developer has to know |
| 5 | Send it and wait until it is its turn | Overview, while **Build and test** is in progress | The code is tried out before anything exists on AWS |
| 6 | Wait about eight minutes | Overview, **Completed**, first step chosen | Every step has its own record |
| 7 | Step **Build and test**, tab **Evidence** | The commit of the app and the image | Where the statement comes from |
| 8 | **Services** | The card with **Healthy now** | The API asks the app itself and says when it did |
| 9 | Further down on the same page, **Use one** next to **Database** | The dialog with `guestbook-db` | Nobody copies an address or a password |
| 10 | Choose it, wait a minute, open the address of the app and leave a line under an invented name | The page with the line, without the address bar | The app has a database of its own |
| 11 | Switch on **Release every push** | The switch, and what it says | A developer only pushes from now on |
| 12 | On GitHub, open [server.mjs](https://github.com/tejas-ae/idp-example-app/blob/main/server.mjs) of the example, press the pencil, change the words **Leave one, it is still here after the next release.** and commit. Touch nothing in the portal and wait four minutes | The page of the app again | The push went online by itself. The words are new, and the line is still there |
| 13 | **Requests**, choose generation 1 in the history | The earlier version with **Go back to this version** | Every version that was online can come back |
| 14 | **Requests**, then **Compare requests** | Both requests with their commits and images | What is different, without calling it better |
| 15 | **Architecture**, **Trust boundaries** | The map and the text next to it | Who may do what. A design, not a live check |
| 16 | Overview once in the black theme, and once in a narrow window | Both | The other theme and the phone layout |
| 17 | **Spending** | The page with both services | What each one costs, counted live. It is an estimate, not the bill |
| 18 | Tell your coding agent: *Propose a storage bucket called guestbook-files*. Open the link that it gives you | The dialog **An agent asks** | An agent asks, and a person sees exactly what for |
| 19 | Say **No**. Ask the agent what became of it | Its answer in your editor, without other files in the picture | It knows that nothing was created |
| 20 | **Delete** next to `guestbook-db`, type its name and confirm | The answer that `guestbook` uses it | Nobody loses data by a slip |
| 21 | Delete `guestbook` and wait about nine minutes. Then **Services** and the link that shows deleted ones | The deleted service with its three steps | The removal was checked by a second program |
| 22 | Delete `guestbook-db` as well and wait about six minutes. Then **Services**, **Move all to the archive**, and open **Archive** | The archive with both services | The lists are short again, and nothing was erased |

**Pictures 10 and 12 without the address:** in Chrome, switch off **View → Always Show Toolbar in Full Screen** and make the window full screen.

AWS keeps one last snapshot of the data of `guestbook-db`, for a few cents a month, until you delete it in the RDS console under **Snapshots**.

Both names stay reserved afterwards. For another round, choose others.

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
| 7 | Database, and the page of the app | The app gets a user and a database of its own there. The password exists in one place in the cluster, and nobody has seen it |
| 8 | Release every push | A push goes online by itself. The old version answers until the new one is ready, and the lines of the visitors stay. If the new one is broken, the last good one stays or comes back |
| 9 | Architecture | The runner may change infrastructure, the publisher may push images, and neither may do both |
| 10 | Delete, and the deleted service | Both writers are blocked first, then things go in order, and a second program looks for leftovers |

Chapters and the transcript come from the finished recording, never from this plan. Look through the video for private information before it leaves your Mac.

## Still open

A session with VoiceOver, since automated rules cover only a part of accessibility.
