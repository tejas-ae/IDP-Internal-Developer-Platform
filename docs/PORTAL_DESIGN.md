# How the portal looks, and why

The portal has one story to tell: a request goes through six steps, and each step is only as true as its record. The design puts that journey on the first screen and keeps everything else quiet.

![The request journey in the dark theme](images/portal-dark.jpg)

## Six instruments

Every step is a small machine in a 3D scene. A light fibre connects them in the order of the journey.

| Step | Instrument | What it stands for |
| --- | --- | --- |
| Request accepted | A gate with moving blades | Only a valid request gets through |
| Coordinate work | A gyroscope | The workflow keeps its axis when something disturbs it |
| Provision infrastructure | Four slabs on posts | Foundations that settle into place |
| Publish & promote | A cube of eight sealed blocks | An image made of its layers |
| Reconcile workload | A helm with seven arms | Every part is brought back to its place |
| Verify outcome | A lens in a graduated ring | Somebody looks before it counts |

## The material is the state

The scene gets the same steps and states that the page lists in words. It cannot show anything else.

| State | Instrument | Mark next to the words |
| --- | --- | --- |
| Recorded | Polished, with a steady green light | Filled circle |
| In progress | Lit in blue and moving, with light running towards it along the fibre | Filled circle with a halo |
| Waiting | Dark and unlit | Open circle |
| Needs attention | Red light, one part out of place, no motion | Diamond |
| Not established | Only its outline | Dotted circle |

A finished service shows two polished instruments and four outlines, because the catalog records the start and the end and does not claim the steps between them. That is on purpose. A release has five instruments and a removal three, since the others have no part in them.

## Rules

- Color is used for state only. Shape and words always say the same thing.
- The page opens on the step that the record names as the current one.
- Nothing depends on the picture. The rail below it holds the real buttons, and clicking an instrument is a shortcut to them.
- Text that explains a limit stays on the page, in plain words and next to the fact it limits.
- Motion can be paused in the top bar. The system setting for reduced motion always wins, and then every change appears at once.
- The scene loads after the page works. Without WebGL the page has a plain background and loses nothing.

## What it costs

The page itself is 115 kB of compressed script. The scene is another 151 kB, loaded separately, with no models or textures: all shapes and lights are made in code. Two open typefaces are part of the build, so the portal asks no other server for anything.

The scene has a fixed budget of about four million pixels. It stops drawing when it is scrolled away, and lowers its quality by itself when a frame takes longer than 22 milliseconds. On an Apple M3 Pro it runs at 60 frames per second in a window of 1728 by 1050 points at double resolution. That is one machine, not a promise for others.

## Checks

`npm test` covers the sentence under the service name and the mapping from records to the scene, next to the existing contract tests. On December 25, 2026, the automated WCAG 2.2 A and AA rules of axe-core found nothing on any page or dialog in the demo, in both themes at 1440 pixels and at 390 pixels. Automated rules cover only a part of accessibility. A session with a screen reader is still open.

## Code

[Instruments](../portal/src/scene/instruments.ts) · [Stage, light and camera](../portal/src/scene/stage.ts) · [Colors](../portal/src/scene/palette.ts) · [From records to the scene](../portal/src/summary.ts) · [First screen](../portal/src/JourneyHero.tsx) · [Styles](../portal/src/style.css)
