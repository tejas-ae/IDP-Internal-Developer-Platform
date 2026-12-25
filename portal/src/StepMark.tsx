import type { ReactNode } from "react";
import type { Status } from "./domain";

const dots = Array.from({ length: 7 }, (_, i) => {
  const angle = (i / 7) * Math.PI * 2 - Math.PI / 2;
  return [48 + Math.cos(angle) * 32, 48 + Math.sin(angle) * 32] as const;
});

/** One flat shape per step, in the order of the journey. All of them fit the same 96 by 96 square. */
const marks: ReactNode[] = [
  // Request accepted: a seal.
  <circle cx="48" cy="48" r="40" />,
  // Coordinate work: two parties that share one middle.
  <path
    fillRule="evenodd"
    d="M34 21a27 27 0 1 0 0 54a27 27 0 1 0 0-54ZM62 21a27 27 0 1 0 0 54a27 27 0 1 0 0-54Z"
  />,
  // Provision infrastructure: foundations.
  <>
    <rect x="30" y="12" width="36" height="20" rx="4" />
    <rect x="19" y="38" width="58" height="20" rx="4" />
    <rect x="8" y="64" width="80" height="20" rx="4" />
  </>,
  // Publish and promote: a package made of its layers.
  <>
    <rect x="10" y="10" width="35" height="35" rx="5" />
    <rect x="51" y="10" width="35" height="35" rx="5" />
    <rect x="10" y="51" width="35" height="35" rx="5" />
    <rect x="51" y="51" width="35" height="35" rx="5" />
  </>,
  // Reconcile workload: every part around its hub.
  <>
    <circle cx="48" cy="48" r="13" />
    {dots.map(([x, y]) => (
      <circle key={x} cx={x} cy={y} r="8.5" />
    ))}
  </>,
  // Verify outcome: a lens.
  <>
    <path
      fillRule="evenodd"
      d="M48 8a40 40 0 1 0 0 80a40 40 0 1 0 0-80ZM48 23a25 25 0 1 1 0 50a25 25 0 1 1 0-50Z"
    />
    <circle cx="48" cy="48" r="11" />
  </>,
];

/** Filled is recorded, colored is in progress, dotted is not established. The words are next to it. */
export function StepMark({ step, state }: { step: number; state: Status }) {
  return (
    <svg
      className={"mark " + state}
      viewBox="0 0 96 96"
      aria-hidden="true"
      focusable="false"
    >
      {marks[step]}
    </svg>
  );
}
