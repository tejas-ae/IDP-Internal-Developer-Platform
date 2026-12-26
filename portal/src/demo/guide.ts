import { isApplication } from "../templates";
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
    title: "Watch it being built",
    text: "This takes some minutes, as on AWS. The speed at the top makes it faster.",
  },
  {
    title: "Open it",
    text: "It has an address of its own, and it answers.",
  },
  {
    title: "Release a new version",
    text: "The old version answers until the new one is ready. You can also break it on purpose.",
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
  const sent = runs.filter((run) => !isExample(run.request));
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
    world.services.find((s) => alive(s) && answerAt(runs, s.id, now));
  const done = [
    created.length > 0,
    created.some(ended),
    world.opened,
    sent.some((run) => run.request.kind === "release" && ended(run)),
    sent.some((run) => run.request.kind === "delete" && ended(run)),
  ];
  // What is done stays done, but the steps are shown in their order.
  const open = done.indexOf(false);
  const step = open < 0 ? done.length : open;
  const kind = [undefined, "create", undefined, "release", "delete"][step];
  const underWay = sent.some(
    (run) => run.request.kind === kind && !isOver(stageAt(run, now).stage),
  );
  return { step, target, underWay };
}
