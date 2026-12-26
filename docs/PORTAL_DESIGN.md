# How the portal looks, and why

The portal has one story to tell: a request goes through six steps, and each step is only as true as its record. The first screen starts with four numbers about all services. Below them, one line leads through six icons, with the details of one step underneath. Everything else is type, space and thin lines.

![The request journey in the light theme](images/portal-light.jpg)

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
| Recorded | White lines, solid part filled | Filled circle |
| In progress | Blue, and it moves | Filled circle with a halo |
| Waiting | Gray outline | Open circle |
| Needs attention | Red | Diamond |
| Not established | Dotted | Dotted circle |

The part is filled when the catalog keeps a fact for exactly this step. The API says which steps those are, and [each step has one source](../src/platform_core/operation_evidence.py): the saved request, the workflow run, the service's own address on AWS, the image with its Git revision, the applied deployment, and the result. Nothing is concluded from a neighbour. While a request runs, a step can be finished and still look open, because its fact arrives with the result. The line works the same way. It is only solid between two steps that are both on record. A release has five steps and a removal three, since the others have no part in them. A service that only needs Terraform has three as well.

The [kinds of services](SERVICE_TEMPLATES.md) are drawn with the same line, such as a window, a bucket or a screen with a prompt. A new kind works without a drawing and shows a plain hexagon until somebody makes one.

## Rules

- Color is used for state only. Icon and words always say the same thing.
- The dark theme is black, not gray, so an OLED screen switches those pixels off. A thin edge separates a surface from the page. Only the current step and the status dots glow.
- Deleting is easy to find and hard to do by accident. The button is small and quiet, and the dialog waits for the typed name.
- The icons are the buttons. There is no second control for the same thing. The arrow keys go from step to step.
- The page opens on the step that the record names as the current one.
- Text that explains a limit stays on the page, in plain words and next to the fact it limits.
- Movement means something. The line draws itself once, in the order in which the work happens. After that only the step that is at work moves, with a signal on its way there. An icon also shows its movement while somebody points at it. Everything stands still when the system asks for reduced motion.
- The numbers leave out what was deleted. It stays in the history.

## Why it is not in 3D

A first redesign showed the steps as six moving 3D instruments. It was impressive for a minute and then in the way: the eye went to the scene and not to the record. Flat icons say the same with less, and the page needs less than half of the compressed script of the 3D version. Two open typefaces are part of the build, so the portal asks no other server for anything.

## The home page

The root of the site explains the platform to somebody who has never seen it. The first screen has one sentence, one line and one way in: **Dashboard**, at the top and below the headline. From the portal, **Home page** in the menu leads back.

![The home page in the dark theme](images/home-dark.jpg)

- The line is the one from the portal, in six short words. It runs once, in about five seconds, and then rests. A click on a step explains it.
- Below it, the platform looks like a set of technical drawings: thin lines, square corners and a title block on every sheet. Five sheets show the whole system, who may do what, what stands in the AWS account, what happens when an answer is lost, and how a service is deleted. Each has five to seven steps, and the current one is explained next to the drawing.
- The sheets move on by themselves until somebody presses **Pause** or picks a step. Then nothing moves. With reduced motion they wait from the start.
- A section comes in once when somebody gets there, and its lines and bars draw themselves.
- A drawing shows the design and says so in its title block. Everything that was measured has a report, and [a test compares every number](../portal/src/home/home.test.tsx) with it.
- Costs and limits stand on the page, next to what an installation needs.

The portal itself lives under `/app/` and loads only there. Links from before and the answer of the sign-in page still arrive at the root and [are handed on](../portal/src/entry.ts).

## Checks

`npm test` covers the sentence under the service name, the line between two steps and the linked views, next to the contract tests. On December 26, 2026, the automated WCAG 2.2 A and AA rules of axe-core found nothing on any page of the demo, in its main dialogs or on the home page, in the dark theme at 1440 and 390 pixels and in the light theme at 1440. Automated rules cover only a part of accessibility. A session with a screen reader is still open.

## Code

[Icons](../portal/src/StepMark.tsx) · [How they move](../portal/src/marks.css) · [First screen](../portal/src/Journey.tsx) · [Details of a step](../portal/src/StepDetails.tsx) · [Sentence](../portal/src/summary.ts) · [Request form](../portal/src/RequestDialog.tsx) · [Styles](../portal/src/style.css) · [Home page](../portal/src/home/Home.tsx) · [Drawings](../portal/src/home/sheets.tsx)
