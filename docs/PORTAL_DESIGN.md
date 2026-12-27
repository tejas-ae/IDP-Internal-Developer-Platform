# How the portal looks, and why

The portal has one story to tell: a request goes through six steps, and each step is only as true as its record. The first screen starts with four numbers about all services. Below them, one line leads through six icons, with the details of one step underneath. Everything else is type, space and thin lines.

![The request journey](images/portal-light.jpg)

## White and navy, like a set of drawings

The site looks like a set of technical drawings: white sheets with a navy title, thin gray lines, a number for every part, and no round corners. The moon at the top turns it black. Nothing shines in either of them. The eye should go to the one thing that moves, because that is what is at work.

- **Orange has one meaning in the portal.** Something is being done right now. Green is there, red needs somebody, navy is what can be pressed, and everything else is ink.
- **Two typefaces, each with one job.** [Archivo](https://github.com/Omnibus-Type/Archivo) for everything that is read, and [IBM Plex Mono](https://github.com/IBM/plex) for the lettering on the drawings, for logs and for names from machines. Both are free and part of the build, so the portal asks no other server for anything.
- **What stands on navy uses the same names for its colors.** They only have other values there, so a button or a link does not need to know where it is. [All of them are in one place](../portal/src/style.css).
- **The overview is a stage, the other pages are for work.** There everything is a size smaller, with the same air around it.
- **What matters stays open.** Everything else is folded in behind a line with a plus. Services had two screens of facts below the cards before, and the architecture page explained itself before it showed the drawing.
- **Black is black and not gray**, so an OLED screen switches those pixels off. The ink on it stays warm. The browser only remembers a theme that somebody has chosen.

## Six icons

Each one is drawn with a single line width in the same square, and each has one solid part.

| Step | Icon | Solid part | What moves while it is at work |
| --- | --- | --- | --- |
| Request accepted | A written request | Its seal | The lines are written, then it is sealed |
| Coordinate work | One hands over to two | The three partners | A signal runs from one to the others |
| Provision infrastructure | Three layers | The top layer | One layer lifts the next |
| Publish & promote | An arrow out of a tray | The tip | It leaves the tray |
| Reconcile workload | Two arrows around a square | What runs | The arrows turn |
| Verify outcome | A lens | The point it looks at | It searches |

The first version used six abstract shapes. They looked calm, but nobody could guess from a circle or four blocks what a step does.

## The solid part is the state

| State | Icon | Mark next to the words |
| --- | --- | --- |
| Recorded | Navy, or white on black, solid part filled | Filled circle |
| In progress | Orange, and it moves | Filled circle with a halo |
| Waiting | Gray outline | Open circle |
| Needs attention | Red | Diamond |
| Not established | Dotted | Dotted circle |

The part is filled when the catalog keeps a fact for exactly this step. The API says which steps those are, and [each step has one source](../src/platform_core/operation_evidence.py): the saved request, the workflow run, the service's own address on AWS, the image with its Git revision, the applied deployment, and the result. Nothing is concluded from a neighbour. While a request runs, a step can be finished and still look open, because its fact arrives with the result. The line works the same way. It is only solid between two steps that are both on record. A release has five steps and a removal three, since the others have no part in them. A service that only needs Terraform has three as well.

The [kinds of services](SERVICE_TEMPLATES.md) are drawn with the same line, such as a window, a bucket or a screen with a prompt. A new kind works without a drawing and shows a plain hexagon until somebody makes one.

## Rules

- Color is used for state only. Icon and words always say the same thing.
- Deleting is easy to find and hard to do by accident. The button is small and quiet, and the dialog waits for the typed name.
- The icons are the buttons. There is no second control for the same thing. The arrow keys go from step to step.
- The page opens on the step that the record names as the current one.
- Text that explains a limit stays on the page, in plain words and next to the fact it limits.
- Movement means something. The line draws itself once, in the order in which the work happens. After that only the step that is at work moves, with a signal on its way there. An icon also shows its movement while somebody points at it.
- **Everything moves at one pace, like a spring.** It starts softly, never jumps and comes to rest. From one page to the next, the bar at the top stands still and the line in it glides to the new place. [One file](../portal/src/style.css) has the speed and the curve for all of it.
- **Nothing changes in one single picture.** Home page, sign-in and demo glide into each other without loading a new page. A dialog grows and shrinks with its content. What leaves fades while the next thing comes. The exception is the list of the search: whoever types wants the answer at once.
- A browser that cannot do this shows the next state at once, and so does everybody who asks their system for less movement.
- The numbers leave out what was deleted. It stays in the history.

## How smooth it is

"It feels rough" was true, and the usual measurement did not see it: no picture ever came late. So every click was filmed, and the question was how much of the change happens in one single picture. All of it means a hard cut. A single movement with this curve cannot do better than about 8 %.

| What somebody does | Before | Now |
| --- | ---: | ---: |
| From the home page to the demo | 57 % | 12 % |
| From the home page to the sign-in | 61 % | 13 % |
| The next step in a dialog | 100 % | 19 % |
| Another kind of service in a dialog | 96 % | 9 % |
| The menu on a phone | 100 % | 11 % |
| Another tab in the details of a step | 81 % | 8 % |

One film of each in the light theme, in the same browser on the same machine, December 26, 2026.

## Why it is not in 3D

A first redesign showed the steps as six moving 3D instruments. It was impressive for a minute and then in the way: the eye went to the scene and not to the record. Flat icons say the same with less, and the page needs less than half of the compressed script of the 3D version.

## The home page

The root of the site explains the platform to somebody who has never seen it. The first screen has one sentence, two ways in and one line. From the portal, **Home page** in the menu leads back.

![The home page](images/home-light.jpg)

- The two ways in are cards of the same size, and both are also at the top of every page before the portal. Each says what it is, what it needs and what happens behind it. The first one is the demo, because most visitors have no account. Its icon has a dotted ring, and dotted means "not established" in the portal as well. The other one has a key.
- The line is the one from the portal, in six short words. It runs once, in about five seconds, and then rests. A click on a step explains it.
- Below it, the platform is explained in technical drawings, with a frame and a title block on every sheet. Five sheets show the whole system, who may do what, what stands in the AWS account, what happens when an answer is lost, and how a service is deleted. Each has five to seven steps, and the current one is explained next to the drawing.
- The sheets move on by themselves until somebody presses **Pause** or picks a step. Then nothing moves. With reduced motion they wait from the start.
- What a [coding agent](CODING_AGENTS.md) may do is one more drawing, a house with its walls cut open. The rules are its walls and doors: the agent has one door, to a counter, its proposal goes on to your desk, and only your yes opens the workshop. First the plan is drawn, flat on the sheet. Then the walls stand up, and the paper sets out. A click on something that the agent cannot do shows the way it would try and the place where that ends. On a small screen, the drawing stays in sight and follows the story from room to room.
- A section comes in once when somebody gets there, and its lines and bars draw themselves.
- A drawing shows the design and says so in its title block. Everything that was measured has a report, and [a test compares every number](../portal/src/home/home.test.tsx) with it.
- Costs and limits stand on the page, next to what an installation needs.
- The last section is the only one in another color, a pale blue with one step of the journey drawn very large. It says how to begin, who made this and where to ask.

The demo, the sign-in and the portal have [addresses of their own](PORTAL_DEMO.md#four-addresses). Links from before and the answer of the identity server still arrive at the root and [are handed on](../portal/src/entry.ts).

## The sign-in page

One button on the left, the demo on the right. The button leads to the identity server of the organization, so there is no field for a password that somebody could mistake for one. The page also stands in front of the portal as long as nobody is signed in. Before, that was an empty portal with dotted icons and a notice.

It says why somebody is there again, for example after a session has ended. If no identity server is connected, it says that nobody can sign in yet and links to the instructions.

## The demo

It is [the portal with a small platform in the browser](PORTAL_DEMO.md), so it looks the same. Four things are only there:

- **The strip at the top** has a color of its own and stays in sight. It says that this is a demo and has the speed, the way back to the start and the sign-in.
- **The guide** has six steps and always one button for what comes next. It can be hidden.
- **A push** has a dialog, because nobody writes code in the demo. It only asks how the new version ends. A line under the sentence then says where the commit is and what it waits for.
- **Behind the scenes** shows the log next to the infrastructure. What does not exist yet has a dashed edge, what is at work is orange, what is there has a green dot, and what is gone is crossed out. A word next to it always says the same.

## Checks

`npm test` covers the sentence under the service name, the line between two steps, the linked views, the addresses and the whole demo, next to the contract tests.

On December 26, 2026, after the entrances were separated, the automated WCAG 2.2 A and AA rules of axe-core were run on 110 views: the home page, both states of the sign-in page, every page of the demo, its states from running to deleted, and all its dialogs, in both themes at 1440 and 390 pixels. They first found two buttons that had no name on a phone. Corrected, they found nothing. Automated rules cover only a part of accessibility. A session with a screen reader is still open.

After the move to white and navy on the same day, the rules were run again on 52 views: the home page, the sign-in page with and without its answer, every page of the demo, all three steps of the form for a new service and the search, in both themes, on a desktop and on a phone. They found nothing. The keyboard went through the whole form, and the focus always stood where the next step begins.

The drawing for coding agents followed on December 27, 2026. The rules found nothing in 18 views of the home page, in both themes and at four widths, also while a step or a closed door was chosen. With reduced motion, the house stands there from the start and nothing in it moves. On a computer slowed down to a quarter of its speed, the browser still showed 58 pictures a second while the walls stood up.

The demo was walked through in a real browser from the first request to the deletion, also from a plain file server without HTTPS. The sign-in was tested with a stand-in for the identity server and the API: signing in and out, a link into the portal, a refusal and a session that ends.

## Code

[Icons](../portal/src/StepMark.tsx) · [How they move](../portal/src/marks.css) · [First screen](../portal/src/Journey.tsx) · [Details of a step](../portal/src/StepDetails.tsx) · [Sentence](../portal/src/summary.ts) · [Request form](../portal/src/RequestDialog.tsx) · [Styles](../portal/src/style.css) · [Home page](../portal/src/home/Home.tsx) · [Drawings](../portal/src/home/sheets.tsx) · [Sign-in page](../portal/src/login/Login.tsx) · [Demo](../portal/src/demo)
