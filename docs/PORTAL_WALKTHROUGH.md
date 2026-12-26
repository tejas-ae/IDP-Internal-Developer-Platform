# Screenshots and video of the finished portal

This page says when, where and how the owner takes the final pictures. It replaces the list for the environment that was torn down in November.

## When

- **All pictures:** now. The first service is running, and `test-service` and `test-new` are in the history.
- **The video:** last, when the pictures are done.

## Where

Start the portal API and the portal as in [step 9 of the install guide](AWS_INSTALL.md#9-look-at-it-in-the-portal), open `http://127.0.0.1:5173/app/`, choose the workspace button in the top bar and sign in as `developer`. Use a browser window of about 1440 by 900 points and the dark theme, unless the list says otherwise.

## How

On a Mac press **Shift-Command-4**, then the **space bar**, and click the browser window. Move the pointer out of the way first.

Put the files into `evidence/developer-portal/screenshots/` with the names they got. Do not rename, crop or edit them. Two files are better than one that is hard to read. Keep passwords, the sign-in page, account numbers, addresses of the load balancer and other windows out of the picture. The address of a service stands below its last step only, so choose another step first.

| # | Page | What must be visible | What it shows |
| --- | --- | --- | --- |
| 1 | Overview, first step chosen | The four numbers, service name, **Completed**, release, generation 2, all icons filled | Every step of the second release has its own record |
| 2 | Overview, step **Publish & promote**, tab **Evidence** | The commits and the image digest | Where the statement comes from |
| 3 | Overview, scrolled down | **What happened** and **Requests** | What a team looks at in the morning |
| 4 | Services | The cards with **Healthy now** and the time of the last check | The API asks the running services itself and says when it did |
| 5 | Services, scrolled down | Intent on the left, last observation on the right | What was asked for and what was seen stay apart |
| 6 | Requests | The history with generation 2 and generation 1 | The first request is still there after the release |
| 7 | Requests, **Compare requests** open | Both requests with their commits and image digests | What changed between the two, without calling it faster or slower |
| 8 | Architecture, **Trust boundaries** | The map and the text next to it | Who may do what. A design, not a live check |
| 9 | Overview in the light theme, and once in a narrow window | The same service | Both themes and the phone layout |
| 10 | Services, then the link that shows deleted services, then `test-service` | **Deleted**, with its three steps | The removal was verified by a separate check |
| 0 | The home page, first screen, when the line has run through | The headline, **Dashboard** and all six icons filled | How a request becomes a running service |
| 12 | The home page, section **Architecture**, drawing A-101 | One step highlighted, the explanation next to it | How the parts work together |
| 11 | Services, then the link that shows deleted services, then `test-new`, then its first request under **Requests** | **Completed**, create, generation 1, all icons filled | A request from the portal that became a running service without a typed command |

## The video

About five minutes, in your own words. Say what is recorded and what is not.

| Part | Screen | What to explain |
| --- | --- | --- |
| 1 | Overview | One request goes through six steps. A filled icon is recorded, a dotted one means the catalog does not know |
| 2 | Overview, step by step | Which system does each step, and what must be true before it counts |
| 3 | Evidence tab | A result names its commit and image, so it can be checked later |
| 4 | **New service**, up to the review | A developer asks here and nowhere else. The [watching program](SERVICE_REQUESTS.md) carries it out within its limits. Close the form without sending it, or send it and show the status moving. A real service costs about $24 a month |
| 5 | Services | Asking for a service and seeing it healthy are two different facts |
| 6 | Requests, compared | Two generations of the same service, with the same owner and address |
| 7 | Architecture | The runner may change infrastructure, the publisher may push images, and neither may do both |
| 8 | The delete dialog, without confirming it, then the deleted `test-service` | The name has to be typed. Both writers are blocked first, then things go in order, and a second program looks for leftovers |

Chapters and the transcript come from the finished recording, never from this plan. Look through the video for private information before it leaves your Mac.

## Still open

A session with VoiceOver, since automated rules cover only a part of accessibility. [How the portal looks, and why](PORTAL_DESIGN.md#checks)
