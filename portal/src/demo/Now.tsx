import type { ReactNode } from "react";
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

/** What the visitor can or has to do next with the request on the page. */
export function NextAction({
  run,
  played,
  onPlan,
  onOpen,
}: {
  run: Run;
  played: Demo;
  onPlan: () => void;
  onOpen: () => void;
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
  return (
    !!answerAt(played.runs, run.service.id, played.now) && (
      <button
        className={stage === "done" ? "primary" : undefined}
        onClick={onOpen}
      >
        Open it
      </button>
    )
  );
}
