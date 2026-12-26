import type { ReactNode } from "react";
import { isOwnApp } from "../templates";
import type { WaitingPush } from "./automatic";
import { waitOf } from "./format";
import { answerAt, isOver, stageAt } from "./run";
import type { Entry, Run } from "./run";
import { demo } from "./store";
import type { Demo } from "./store";

/** What was written last, and how long it still takes at this speed. */
export function Ticker({
  run,
  played,
  shown,
}: {
  run: Run;
  played: Demo;
  /** The line of a replay. Without one, it is what happens right now. */
  shown?: Entry;
}) {
  if (!shown && isOver(stageAt(run, played.now).stage)) return null;
  const entry = shown ?? played.logOf(run).at(-1);
  if (!entry) return null;
  const { speed } = played.world.clock;
  return (
    <p className="ticker">
      <b>{entry.who}</b> {entry.text}
      {!shown && run.end !== null && (
        <span>Done in {waitOf((run.end - played.now) / 1000 / speed)}</span>
      )}
    </p>
  );
}

/** A commit that is on the branch and in no release yet, and what happens to it next. */
export function PushNote({
  run,
  played,
  waiting: { push, at, behind },
}: {
  /** The newest request of this service. */
  run: Run;
  played: Demo;
  waiting: WaitingPush;
}) {
  const { settings, everyPush } = run.service;
  const { speed } = played.world.clock;
  const next = !isOver(stageAt(run, played.now).stage)
    ? "It comes next, after this request."
    : everyPush === undefined
      ? "It waits until you release it."
      : behind
        ? `${behind} is finished first.`
        : "The platform looks there once a minute.";
  return (
    <p className="ticker">
      <b>GitHub</b> Commit {push.commit.slice(0, 7)} is on{" "}
      {`${settings.branch}`}. {next}
      {at !== null && isOver(stageAt(run, played.now).stage) && (
        <span>Seen in {waitOf((at - played.now) / 1000 / speed)}</span>
      )}
    </p>
  );
}

/** What the visitor can or has to do next with the request on the page. */
export function NextAction({
  run,
  played,
  waiting,
  onPlan,
  onOpen,
  onPush,
  onRelease,
}: {
  run: Run;
  played: Demo;
  waiting: WaitingPush | null;
  onPlan: () => void;
  onOpen: () => void;
  onPush: () => void;
  onRelease: () => void;
}): ReactNode {
  const { stage } = stageAt(run, played.now);
  if (stage === "plan")
    return (
      <button className="primary" onClick={onPlan}>
        Read the plan
      </button>
    );
  if (stage === "stopped")
    return (
      <button className="primary" onClick={() => demo.goOn(run.request.id)}>
        Continue
      </button>
    );
  if (!answerAt(played.runs, run.service.id, played.now)) return null;
  const app = isOwnApp(run.service.template);
  // Nothing happens to this commit by itself.
  const release =
    waiting && isOver(stage) && run.service.everyPush === undefined;
  return (
    <div className="next">
      {release && (
        <button className="primary" onClick={onRelease}>
          Release it
        </button>
      )}
      {app && (
        <button
          className={isOver(stage) && !waiting ? "primary" : undefined}
          onClick={onPush}
        >
          Push a commit
        </button>
      )}
      <button
        className={stage === "done" && !app ? "primary" : undefined}
        onClick={onOpen}
      >
        Open it
      </button>
    </div>
  );
}
