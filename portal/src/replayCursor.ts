import type { JourneyEvent } from "./domain";
import type { WorkflowEvents } from "./workflowEvents";

export const replaySpeeds = [0.5, 1, 2, 4] as const;
export type ReplaySpeed = (typeof replaySpeeds)[number];

export function eventNumber(event: JourneyEvent): number | null {
  const suffix = event.id.slice(event.id.lastIndexOf(":") + 1);
  return event.source === "saved_history" && /^[1-9][0-9]{0,3}$/.test(suffix)
    ? Number(suffix)
    : null;
}

export function replayFrame(history: WorkflowEvents, index: number) {
  if (
    history.coverage !== "saved_workflow_history" ||
    !Number.isSafeInteger(index) ||
    index < 0 ||
    index >= history.events.length
  )
    return null;
  const event = history.events[index];
  const number = eventNumber(event);
  if (number === null || number < index + 1) return null;
  return {
    event,
    number,
    included: history.events.slice(0, index + 1),
    omittedThroughCursor: number - index - 1,
    first: index === 0,
    last: index === history.events.length - 1,
  };
}

export function replayDelay(speed: ReplaySpeed) {
  return 1200 / speed;
}
