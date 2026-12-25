# Screenshots and video of the finished portal

This page says when, where and how the owner takes the final pictures. It replaces the list for the environment that was torn down in November.

## When

- **Pictures 1 to 9:** after the second release in the new account is verified, and before the service is removed. They show a running service, and that is over once it is gone.
- **Picture 10:** after the removal, if the owner approves it.
- **The video:** last, when the pictures are done.

## Where

Start the portal API and the portal as in [step 9 of the install guide](AWS_INSTALL.md#9-look-at-it-in-the-portal), open `http://127.0.0.1:5173/`, choose the workspace button in the top bar and sign in as `developer`. Use a browser window of about 1440 by 900 points and the dark theme, unless the list says otherwise.

## How

On a Mac press **Shift-Command-4**, then the **space bar**, and click the browser window. Move the pointer off the instruments first and wait two seconds until the light has settled.

Put the files into `evidence/developer-portal/screenshots/` with the names they got. Do not rename, crop or edit them. Two files are better than one that is hard to read. Keep passwords, the sign-in page, account numbers, addresses of the load balancer and other windows out of the picture.

| # | Page | What must be visible | What it shows |
| --- | --- | --- | --- |
| 1 | Overview | Service name, **Completed**, release, generation 2, the lens in the middle | The recorded end of the second release |
| 2 | Overview, tab **Evidence** | The recorded outcome with its time and commit | Where the statement comes from |
| 3 | Overview, scrolled down | The four numbers, **What happened** and **Requests** | The first thing a team looks at in the morning |
| 4 | Services | The card with **Last seen healthy** and its date | A dated observation, not a live health check |
| 5 | Services, scrolled down | Intent on the left, last observation on the right | What was asked for and what was seen stay apart |
| 6 | Requests | The history with generation 2 and generation 1 | The first request is still there after the release |
| 7 | Requests, **Compare requests** open | Both requests with their commits and image digests | What changed between the two, without calling it faster or slower |
| 8 | Architecture, **Trust boundaries** | The tilted map and the panel next to it | Who may do what. A design, not a live check |
| 9 | Overview in the light theme, and once in a narrow window | The same service | Both themes and the phone layout |
| 10 | Overview after the removal | The delete request with its three steps | The removal was verified by a separate check |

## The video

About four minutes, in your own words. Say what is recorded and what is not.

| Part | Screen | What to explain |
| --- | --- | --- |
| 1 | Overview | One request goes through six steps. Polished means recorded, an outline means the catalog does not know |
| 2 | Overview, step by step with the rail | Which system does each step, and what must be true before it counts |
| 3 | Evidence tab | A result names its commit and image, so it can be checked later |
| 4 | Services | Asking for a service and seeing it healthy are two different facts |
| 5 | Requests, compared | Two generations of the same service, with the same owner and address |
| 6 | Architecture | The runner may change infrastructure, the publisher may push images, and neither may do both |
| 7 | Overview after the removal, if it happened | Both writers are blocked first, then things go in order, and a second program looks for leftovers |

Chapters and the transcript come from the finished recording, never from this plan. Look through the video for private information before it leaves your Mac.

## Still open

A session with VoiceOver, since automated rules cover only a part of accessibility. [How the portal looks, and why](PORTAL_DESIGN.md#checks)
