# How the portal looks, and why

The portal has one story to tell: a request goes through six steps, and each step is only as true as its record. The first screen shows that as one line through six flat shapes, with the details of one step below. Everything else is type, space and thin lines.

![The request journey in the light theme](images/portal-light.jpg)

## Six shapes

| Step | Shape | What it stands for |
| --- | --- | --- |
| Request accepted | A seal | The request is saved under its own identity |
| Coordinate work | Two circles that overlap | A handoff, with a part that both sides know |
| Provision infrastructure | Three stacked bars | Foundations |
| Publish & promote | Four blocks | An image made of its layers |
| Reconcile workload | Seven dots around a hub | Every part in its place |
| Verify outcome | A lens | Somebody looks before it counts |

## The fill is the state

| State | Shape | Mark next to the words |
| --- | --- | --- |
| Recorded | Filled | Filled circle |
| In progress | Filled in blue | Filled circle with a halo |
| Waiting | Outline | Open circle |
| Needs attention | Filled in red | Diamond |
| Not established | Dotted | Dotted circle |

A shape is filled when the catalog keeps a fact for exactly this step. The API says which steps those are, and [each step has one source](../src/platform_core/operation_evidence.py): the saved request, the workflow run, the service's own address on AWS, the image with its Git revision, the applied deployment, and the result. Nothing is concluded from a neighbour. While a request runs, a step can be finished and still look open, because its fact arrives with the result. The line works the same way. It is only solid between two steps that are both on record. A release has five steps and a removal three, since the others have no part in them. A service that only needs Terraform has three as well.

The [kinds of services](SERVICE_TEMPLATES.md) have flat shapes in the same square, such as a window, a bucket or a screen with a prompt. A new kind works without a drawing and shows a plain hexagon until somebody makes one.

## Rules

- Color is used for state only. Shape and words always say the same thing.
- The dark theme is black, not gray, so an OLED screen switches those pixels off. A thin edge separates a surface from the page. Only the current step and the status dots glow.
- Deleting is easy to find and hard to do by accident. The button is small and quiet, and the dialog waits for the typed name.
- The shapes are the buttons. There is no second control for the same thing.
- The page opens on the step that the record names as the current one.
- Text that explains a limit stays on the page, in plain words and next to the fact it limits.
- Nothing keeps moving. A short fade when something appears is all, and it is off when the system asks for reduced motion.

## Why it is not in 3D

A first redesign showed the steps as six moving 3D instruments. It was impressive for a minute and then in the way: the eye went to the scene and not to the record. The flat shapes say the same with less, and the page needs 118 kB of compressed script where the 3D version needed 266. Two open typefaces are part of the build, so the portal asks no other server for anything.

## The home page

The root of the site explains the platform to somebody who has never seen it. It looks like a set of technical drawings: one flat color, thin lines, square corners and a title block on every sheet.

![The home page in the dark theme](images/home-dark.jpg)

- Five sheets show the whole system, who may do what, what stands in the AWS account, what happens when an answer is lost, and how a service is deleted. Each has five to seven steps, and the current one is explained next to the drawing.
- The sheets move on by themselves until somebody presses **Pause** or picks a step. Then nothing moves. With reduced motion they wait from the start.
- A drawing shows the design and says so in its title block. Everything that was measured has a report, and [a test compares every number](../portal/src/home/home.test.tsx) with it.
- Costs and limits stand on the page, next to what an installation needs.

The portal itself lives under `/app/` and loads only there. Links from before and the answer of the sign-in page still arrive at the root and [are handed on](../portal/src/entry.ts).

## Checks

`npm test` covers the sentence under the service name, the line between two steps and the linked views, next to the contract tests. On December 25, 2026, the automated WCAG 2.2 A and AA rules of axe-core found nothing on any page or dialog in the demo, in both themes at 1440 and at 390 pixels. Automated rules cover only a part of accessibility. A session with a screen reader is still open.

## Code

[Shapes](../portal/src/StepMark.tsx) · [First screen](../portal/src/Journey.tsx) · [Details of a step](../portal/src/StepDetails.tsx) · [Sentence](../portal/src/summary.ts) · [Request form](../portal/src/RequestDialog.tsx) · [Styles](../portal/src/style.css) · [Home page](../portal/src/home/Home.tsx) · [Drawings](../portal/src/home/sheets.tsx)
