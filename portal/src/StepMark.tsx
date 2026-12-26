import type { ReactNode } from "react";
import type { Status } from "./domain";
import "./marks.css";

/**
 * What each step does, in the order of the journey, drawn with one line in the same square.
 *
 * The solid part stands for the record. The classes say which part moves while the step is at work.
 */
const marks: ReactNode[] = [
  // Request accepted: a written request gets its seal.
  <>
    <path d="M46 84H19a7 7 0 0 1-7-7V19a7 7 0 0 1 7-7h28l19 19v20" />
    <path d="M47 12v19h19" />
    <path className="write" pathLength="1" d="M25 45h26" />
    <path className="write next" pathLength="1" d="M25 59h14" />
    <circle className="solid stamp" cx="62" cy="71" r="13" />
  </>,
  // Coordinate work: one hands over, and nobody is asked twice.
  <>
    <path d="M32 48h6c17 0 11-25 28-25M38 48c17 0 11 25 28 25" />
    <path
      className="run"
      pathLength="1"
      d="M32 48h6c17 0 11-25 28-25"
      stroke="none"
    />
    <path
      className="run next"
      pathLength="1"
      d="M32 48h6c17 0 11 25 28 25"
      stroke="none"
    />
    <circle className="solid" cx="20" cy="48" r="11" />
    <circle className="solid" cx="77" cy="23" r="10" />
    <circle className="solid" cx="77" cy="73" r="10" />
  </>,
  // Provision infrastructure: one layer carries the next.
  <>
    <path className="layer" d="M12 65l36 19l36-19" />
    <path className="layer next" d="M12 49l36 19l36-19" />
    <path className="solid layer last" d="M48 12l36 19l-36 19l-36-19Z" />
  </>,
  // Publish and promote: the image leaves for the registry.
  <>
    <path d="M14 57v18a8 8 0 0 0 8 8h52a8 8 0 0 0 8-8V57" />
    <g className="lift">
      <path d="M48 66V38" />
      <path className="solid" d="M48 13l20 24H28Z" />
    </g>
  </>,
  // Reconcile workload: what runs is turned until it fits what Git says.
  <>
    <g className="turn">
      <path d="M15 42a34 34 0 0 1 61-14M77 11v18H59" />
      <path d="M81 54a34 34 0 0 1-61 14M19 85V67h18" />
    </g>
    <rect className="solid" x="37" y="37" width="22" height="22" rx="4" />
  </>,
  // Verify outcome: somebody looks before it counts.
  <g className="look">
    <circle cx="42" cy="42" r="29" />
    <path d="M63.5 63.5L84 84" />
    <circle className="solid" cx="42" cy="42" r="11" />
  </g>,
];

/** Solid is recorded, colored is in progress, dotted is not established. The words are next to it. */
export function StepMark({ step, state }: { step: number; state: Status }) {
  return (
    <svg
      className={"mark " + state}
      viewBox="9 8 80 80"
      aria-hidden="true"
      focusable="false"
    >
      {marks[step]}
    </svg>
  );
}
