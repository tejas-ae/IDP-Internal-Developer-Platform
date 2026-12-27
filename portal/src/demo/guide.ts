import { APPLICATION, isApplication, isOwnApp } from "../templates";
import { waitingPush } from "./automatic";
import { answerAt, isOver, stageAt } from "./run";
import type { Run } from "./run";
import type { Demo } from "./store";
import { isExample } from "./world";
import type { DemoService } from "./world";

export const guideSteps = [
  {
    title: "Request a service",
    text: "Choose what you need and give it a name. That is all a developer has to know.",
  },
  {
    title: "Watch it",
    text: "This takes some minutes, as on AWS. The speed at the top makes it faster.",
  },
  {
    title: "Open it",
    text: "It has an address of its own, and it answers.",
  },
  {
    title: "Release it",
    text: "The old version answers until the new one is ready. You can also break it on purpose.",
  },
  {
    title: "Push a commit",
    text: "An app of your own can follow its branch. You only push, and the platform does the rest. It also takes a bad version back.",
  },
  {
    title: "Give it a database",
    text: "Your team has one already. The app gets a user and a database of its own there, and nobody has to copy a password.",
  },
  {
    title: "Let an agent ask",
    text: "A coding agent may ask for everything and decide nothing. Read what it wants, and say yes or no.",
  },
  {
    title: "Delete it",
    text: "It counts as deleted when a separate search finds nothing any more.",
  },
] as const;

/** How far somebody has come, and which service the next step is about. It is read from what they did. */
export function guideOf({ runs, world, now }: Demo): {
  step: number;
  target?: DemoService;
  /** The step has begun, so there is nothing to press. */
  underWay: boolean;
} {
  const sent = runs.filter((run) => !isExample(world, run.request));
  const ended = (run: Run) =>
    ["done", "failed"].includes(stageAt(run, now).stage);
  const alive = (service: DemoService) =>
    !runs.some(
      (run) =>
        run.service.id === service.id &&
        (run.request.kind === "delete" ||
          ["cancelled", "refused"].includes(stageAt(run, now).stage)),
    );
  const created = sent.filter(
    (run) =>
      run.request.kind === "create" &&
      !["cancelled", "refused"].includes(stageAt(run, now).stage),
  );
  // The newest web service of the visitor. Without one, an example that is running does as well.
  const target =
    created.find((r) => isApplication(r.service.template) && alive(r.service))
      ?.service ??
    // The demo cannot show the page of somebody's own app, so it takes one that comes with the platform.
    world.services.find(
      (s) =>
        s.template === APPLICATION && alive(s) && answerAt(runs, s.id, now),
    );
  // The newest app stands first, so an app of the visitor goes before the example.
  const app = world.services.find(
    (s) => isOwnApp(s.template) && alive(s) && answerAt(runs, s.id, now),
  );
  const steps: ((run: Run) => boolean)[] = [
    () => false,
    ({ request }) => request.kind === "create",
    () => false,
    ({ request }) =>
      request.kind === "release" &&
      !request.trigger &&
      request.database === undefined,
    ({ request }) => !!request.trigger,
    // An app that begins with a database, as the one of the agent does, is not what this step shows.
    ({ request }) => request.kind === "release" && !!request.database,
    () => false,
    ({ request }) => request.kind === "delete",
  ];
  const done = [
    created.length > 0,
    created.some(ended),
    world.opened,
    sent.some((run) => steps[3](run) && ended(run)),
    sent.some((run) => steps[4](run) && ended(run)),
    sent.some((run) => steps[5](run) && ended(run)),
    !!world.proposals?.some((proposal) => proposal.decision),
    sent.some((run) => steps[7](run) && ended(run)),
  ];
  // What is done stays done, but the steps are shown in their order.
  const open = done.indexOf(false);
  const step = open < 0 ? done.length : open;
  const pushing = step === 4;
  const connecting = step === 5;
  const underWay =
    sent.some(
      (run) => steps[step]?.(run) && !isOver(stageAt(run, now).stage),
    ) ||
    (pushing && !!app && !!waitingPush(world, runs, app.id)?.at);
  return { step, target: pushing || connecting ? app : target, underWay };
}
