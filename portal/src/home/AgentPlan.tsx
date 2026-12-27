import { ArrowRight, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { still, useOnScreen } from "../motion";
import { guide, isPublic } from "../repository";
import { pen } from "./axo";
import type { Place } from "./axo";
import { Building, refusals } from "./Building";
import { Frame } from "./drawing";
import "./plan.css";

const PACE = 5200;
const view = pen(1);

/** What happens at each station, where the eye rests on a small screen, and how the paper travels. */
const steps: {
  title: string;
  text: string;
  /** What goes back and forth between the agent and the platform, in its own words. */
  says: string;
  look: Place;
  track: Place[];
}[] = [
  {
    title: "It has its own door",
    says: "platform-agent",
    text: "It connects through MCP, an open protocol, with a sign-in of its own. You allow it in your browser.",
    look: [110, 450],
    track: [[110, 512, 20]],
  },
  {
    title: "It asks",
    says: "propose_service",
    text: "A new service, a release, a database for your app. It says why, and nothing starts.",
    look: [110, 330],
    track: [
      [110, 512, 20],
      [110, 480, 64],
      [110, 320, 64],
      [110, 290, 24],
    ],
  },
  {
    title: "You read",
    says: "state: open",
    text: "Line by line what would happen, what it costs, and the code that would go online.",
    look: [280, 300],
    track: [
      [110, 290, 24],
      [140, 290, 60],
      [270, 290, 60],
      [300, 294, 22],
    ],
  },
  {
    title: "You decide",
    says: "state: confirmed",
    text: "In the portal, with one click. Your yes counts for exactly what you have read.",
    look: [300, 260],
    track: [[300, 294, 22]],
  },
  {
    title: "The platform builds",
    says: "proven: false",
    text: "The same way as for every other request, and only what you have confirmed.",
    look: [420, 90],
    track: [
      [300, 294, 22],
      [300, 262, 60],
      [300, 100, 60],
      [440, 100, 60],
      [476, 100, 40],
    ],
  },
  {
    title: "It learns the truth",
    says: "proven: true",
    text: "It may call something done only after a separate check has said so.",
    look: [110, 295],
    track: [
      [84, 124, 50],
      [84, 480, 50],
      [96, 512, 20],
    ],
  },
];

/** The proposal on its way from room to room. At the last station it is the answer that travels back. */
function Paper({ step }: { step: number }) {
  const paper = useRef<SVGGElement>(null);
  const points = steps[step - 1].track.map((place) => view.at(...place));
  const [x, y] = points[points.length - 1];
  const [ox, oy] = view.at(0, 0);
  // What was confirmed has become the new house.
  const gone = step === 5;
  const sheet = (...places: Place[]) =>
    "M" +
    places
      .map((place) => {
        const [px, py] = view.at(...place);
        return `${px - ox} ${py - oy}`;
      })
      .join("L");
  useEffect(() => {
    if (!paper.current || points.length < 2 || still()) return;
    const far = [0];
    for (let i = 1; i < points.length; i++)
      far.push(
        far[i - 1] +
          Math.hypot(
            points[i][0] - points[i - 1][0],
            points[i][1] - points[i - 1][1],
          ),
      );
    const all = far[far.length - 1];
    const walk = paper.current.animate(
      points.map(([px, py], i) => ({
        transform: `translate(${px}px, ${py}px)`,
        opacity: gone && i === points.length - 1 ? 0 : 1,
        offset: far[i] / all,
      })),
      {
        duration: 700 + all * 4.5,
        delay: step === 6 ? 900 : 250,
        easing: "cubic-bezier(0.45, 0, 0.2, 1)",
        fill: "backwards",
      },
    );
    return () => walk.cancel();
    // The way belongs to the step. Nothing else starts it again.
  }, [step]);
  return (
    <g
      ref={paper}
      className="paper-sheet"
      style={{
        transform: `translate(${x}px, ${y}px)`,
        opacity: gone ? 0 : 1,
      }}
    >
      <path
        className="page"
        d={sheet([-14, -19], [14, -19], [14, 19], [-14, 19]) + "Z"}
      />
      {step < 6 && (
        <path
          className="text"
          d={
            sheet([-9, -12], [9, -12]) +
            sheet([-9, -5], [9, -5]) +
            sheet([-9, 2], [3, 2])
          }
        />
      )}
      {step > 3 && (
        <path
          key={step === 6 ? "proof" : "yes"}
          className="yes"
          pathLength={1}
          d={
            step === 6
              ? sheet([-7, 0], [-1, 7], [8, -8])
              : sheet([-3, 10], [1, 14], [9, 5])
          }
        />
      )}
    </g>
  );
}

/** The plan is drawn first. Then the eye comes down, and the walls stand up. */
function useTurn(seen: boolean) {
  const [turn, setTurn] = useState(() => (still() ? 1 : 0));
  useEffect(() => {
    if (!seen || still()) return;
    let frame = 0;
    let began = 0;
    const move = (now: number) => {
      began ||= now;
      const part = Math.min(Math.max((now - began - 900) / 1500, 0), 1);
      setTurn(part < 0.5 ? 4 * part ** 3 : 1 - (2 - 2 * part) ** 3 / 2);
      if (part < 1) frame = requestAnimationFrame(move);
    };
    frame = requestAnimationFrame(move);
    return () => cancelAnimationFrame(frame);
  }, [seen]);
  return turn;
}

/** How a coding agent puts an app online, drawn as a building. It explains itself until somebody takes over. */
export function AgentPlan() {
  const [sheet, visible, seen] = useOnScreen<HTMLDivElement>(0.3);
  const turn = useTurn(seen);
  const ready = turn === 1;
  const [step, setStep] = useState(1);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [wanted, setWanted] = useState(() => !still());
  // Whoever looks at a closed door has stopped the story for that long.
  const playing = wanted && !refusal;
  useEffect(() => {
    if (!playing || !visible || !ready) return;
    const next = setTimeout(() => setStep((step % steps.length) + 1), PACE);
    return () => clearTimeout(next);
  }, [playing, visible, ready, step]);

  const denied = refusals.find(({ mark }) => mark === refusal);
  const [x, y] = ready
    ? view.at(...(denied ? denied.tag : steps[step - 1].look))
    : [600, 300];
  return (
    <div
      className={
        "studio plan" +
        (seen ? " drawn" : "") +
        (ready ? " ready" : "") +
        (playing && ready && visible ? " playing" : "")
      }
    >
      <div className="studio-bar">
        <p>
          <b>A-601</b>
          An agent puts your app online
        </p>
        <button
          className="play"
          onClick={() => {
            setRefusal(null);
            setWanted(!playing);
          }}
        >
          {playing ? <Pause size={13} /> : <Play size={13} />}
          {playing ? "Pause" : "Play"}
        </button>
      </div>
      <div
        ref={sheet}
        className="blueprint"
        style={{ "--x": x / 1200, "--y": y / 640 } as CSSProperties}
      >
        <svg
          className="drawing"
          viewBox="0 0 1200 640"
          role="img"
          aria-label="A building with cut walls. A coding agent sits outside and has one door, to a counter. Its proposal goes over the counter to your desk. Only your yes opens the workshop, which builds the service in your AWS account. A separate check looks at the result and gives the answer back to the agent."
        >
          <Frame
            no="A-601"
            title="A DOOR FOR AGENTS"
            w={1200}
            h={640}
            tip="plan-tip"
          >
            <Building turn={turn} step={step} refusal={refusal}>
              {ready && !refusal && <Paper step={step} />}
            </Building>
          </Frame>
        </svg>
      </div>
      <ol className="stations">
        {steps.map(({ title, text, says }, index) => {
          const current = !refusal && index + 1 === step;
          return (
            <li
              key={title}
              className={
                current ? "open current" : index + 1 === step ? "open" : ""
              }
            >
              <button
                aria-current={current ? "step" : undefined}
                onClick={() => {
                  setWanted(false);
                  setRefusal(null);
                  setStep(index + 1);
                }}
              >
                <b>{index + 1}</b>
                {title}
              </button>
              <p>
                {text}
                <code>{says}</code>
              </p>
            </li>
          );
        })}
      </ol>
      <div className="refusals">
        <h3>What it cannot do</h3>
        <p>Choose one and see where it ends.</p>
        {isPublic && (
          <a href={guide("docs/CODING_AGENTS.md")}>
            Connect your own agent <ArrowRight size={14} />
          </a>
        )}
        <ul>
          {refusals.map(({ mark, what, answer }) => (
            <li key={mark}>
              <button
                aria-pressed={mark === refusal}
                onClick={() => setRefusal(mark === refusal ? null : mark)}
              >
                <b>{mark}</b>
                <span>{what}</span>
                <em>{answer}</em>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
