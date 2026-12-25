import { dateLabel, operationStatus } from "./domain";
import type { Operation, Status } from "./domain";
import type { StageView } from "./scene/stage";

/** One plain sentence about a request. It repeats the record and adds nothing to it. */
export function requestSentence(
  operation: Operation | null,
  states: Status[],
  titles: string[],
) {
  if (!operation) return "No request is loaded for this service.";
  const label = operationStatus(operation).label;
  const active = states.indexOf("active"),
    failed = states.indexOf("failed");
  switch (label) {
    case "Completed":
      return `This ${operation.kind} request finished on ${dateLabel(operation.finished_at)}.`;
    case "Failed":
      return failed >= 0
        ? `This request stopped. “${titles[failed]}” needs attention.`
        : "This request stopped and needs attention.";
    case "Cancelled":
      return "This request was cancelled.";
    case "Awaiting operator":
      return "The request is saved. An operator has to start the work.";
    case "Needs reconciliation":
      return "The result of a step is unclear. An operator has to look at it first.";
    case "Running":
      return active >= 0
        ? `“${titles[active]}” is in progress.`
        : "The workflow is running. This view does not know the exact step.";
    case "Accepted":
      return "The request is saved. Work has not started yet.";
    default:
      return "The catalog reports a state that this view does not know.";
  }
}

/** What the picture behind a page shows. Steps and states are the same ones the page lists in words. */
export function stageView({
  page,
  narrow,
  short,
  replaying,
  visible,
  states,
  selected,
  theme,
  still,
}: {
  page: string | null;
  narrow: boolean;
  short: boolean;
  replaying: boolean;
  visible: number[];
  states: Status[];
  selected: number;
  theme: string;
  still: boolean;
}): StageView {
  const overview = page === "Overview";
  return {
    steps: visible.map((index) => ({ index, status: states[index] })),
    selected,
    theme: theme === "light" ? "light" : "dark",
    still,
    layout: overview ? "line" : "ring",
    // Next to the text on a wide screen, above or below it on a narrow one.
    shift: overview
      ? narrow
        ? [0, 0.055]
        : [-0.085, short ? (replaying ? 0.035 : 0.08) : 0.095]
      : narrow
        ? [0, -0.29]
        : [0.255, -0.2],
    distance: overview
      ? narrow
        ? 1.12
        : short
          ? 1.52
          : 1.16
      : narrow
        ? 1.95
        : 1.4,
  };
}
