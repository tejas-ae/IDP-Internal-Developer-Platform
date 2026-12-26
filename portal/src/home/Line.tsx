import { RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { still } from "../motion";
import { StepMark } from "../StepMark";

/** The same six steps as in the portal, in the shortest words. */
const steps = [
  [
    "Ask",
    "A developer asks in the portal. The team decides what they may ask for.",
  ],
  [
    "Hand over",
    "A workflow takes the request and remembers every step, also after a crash.",
  ],
  ["Prepare", "Terraform creates what the checked plan lists, nothing else."],
  ["Build", "GitHub builds the image and publishes it."],
  ["Start", "Argo CD starts exactly this image in your cluster."],
  ["Check", "The public address has to answer. Only then does it count."],
];
const PACE = 750;

/** One request, from left to right. It runs once and then rests. A step explains itself on request. */
export function Line({ minutes }: { minutes: number }) {
  const [at, setAt] = useState(() => (still() ? steps.length : 0));
  const [open, setOpen] = useState<number | null>(null);
  const done = at >= steps.length;
  useEffect(() => {
    if (done) return;
    const next = setTimeout(() => setAt(at + 1), PACE);
    return () => clearTimeout(next);
  }, [at, done]);
  const text =
    open === null && done
      ? `About ${minutes} minutes later, the service is running.`
      : steps[open ?? at][1];
  return (
    <div className="line">
      <ol aria-label="From the request to the running service">
        {steps.map(([title], order) => (
          <li
            key={title}
            className={order < at ? "passed" : undefined}
            style={{ "--order": order } as CSSProperties}
          >
            <button
              className="tap"
              aria-pressed={open === order}
              onClick={() => setOpen(open === order ? null : order)}
            >
              <StepMark
                step={order}
                state={
                  order < at ? "complete" : order === at ? "active" : "waiting"
                }
              />
              {title}
            </button>
          </li>
        ))}
      </ol>
      <p>
        <span key={text}>{text}</span>
        {done && (
          <button
            className="again"
            onClick={() => {
              setOpen(null);
              setAt(0);
            }}
          >
            <RotateCcw size={14} />
            Play again
          </button>
        )}
      </p>
    </div>
  );
}
