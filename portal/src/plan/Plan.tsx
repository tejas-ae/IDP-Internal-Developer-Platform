import { ArrowRight, Pause, Play } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { Frame } from "../home/drawing";
import { still, useOnScreen } from "../motion";
import { pen, SHEET } from "./axo";
import type { Pen, Place } from "./axo";
import { kit } from "./kit";
import type { Refusal, Scene } from "./scene";
import "./plan.css";

const PACE = 5200;

/** What is on its way from place to place. It is the brightest thing in the drawing. */
function Traveller({
  scene,
  step,
  view,
}: {
  scene: Scene;
  step: number;
  view: Pen;
}) {
  const group = useRef<SVGGElement>(null);
  const {
    track = [],
    load = "paper",
    vanishes,
    waits = 0.25,
  } = scene.steps[step - 1];
  const points = track.map((place) => view.at(...place));
  useEffect(() => {
    if (!group.current || points.length < 2 || still()) return;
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
    const walk = group.current.animate(
      points.map(([x, y], i) => ({
        transform: `translate(${x}px, ${y}px)`,
        opacity: vanishes && i === points.length - 1 ? 0 : 1,
        offset: far[i] / all,
      })),
      {
        duration: Math.min(700 + all * 4.5, 2800),
        delay: waits * 1000,
        easing: "cubic-bezier(0.45, 0, 0.2, 1)",
        fill: "backwards",
      },
    );
    return () => walk.cancel();
    // The way belongs to the step. Nothing else starts it again.
  }, [scene, step]);
  if (!points.length) return null;
  const [x, y] = points[points.length - 1];
  const [ox, oy] = view.at(0, 0);
  const lines = (...places: Place[]) =>
    "M" +
    places
      .map((place) => {
        const [px, py] = view.at(...place);
        return `${px - ox} ${py - oy}`;
      })
      .join("L");
  const page = lines([-14, -19], [14, -19], [14, 19], [-14, 19]) + "Z";
  return (
    <g
      ref={group}
      className="traveller"
      style={{
        transform: `translate(${x}px, ${y}px)`,
        opacity: vanishes ? 0 : 1,
      }}
    >
      {load === "box" ? (
        <>
          <path
            className="page side"
            d={lines([-12, 12], [12, 12], [12, 12, 22], [-12, 12, 22]) + "Z"}
          />
          <path
            className="page side"
            d={lines([12, -12], [12, 12], [12, 12, 22], [12, -12, 22]) + "Z"}
          />
          <path
            className="page"
            d={
              lines(
                [-12, -12, 22],
                [12, -12, 22],
                [12, 12, 22],
                [-12, 12, 22],
              ) + "Z"
            }
          />
        </>
      ) : (
        <path className="page" d={page} />
      )}
      {(load === "paper" || load === "yes") && (
        <path
          className="text"
          d={
            lines([-9, -12], [9, -12]) +
            lines([-9, -5], [9, -5]) +
            lines([-9, 2], [3, 2])
          }
        />
      )}
      {(load === "yes" || load === "proof") && (
        <path
          key={load}
          className="yes"
          pathLength={1}
          d={
            load === "proof"
              ? lines([-7, 0], [-1, 7], [8, -8])
              : lines([-3, 10], [1, 14], [9, 5])
          }
        />
      )}
    </g>
  );
}

/** Somebody tries it, and the drawing shows where that ends. */
function Refused({ ink, mark, answer, way, tag }: { ink: Pen } & Refusal) {
  const [x, y] = ink.at(...tag);
  const [ex, ey] = ink.at(...way[way.length - 1]);
  // The lettering of the drawing is monospaced, so its width is known.
  const wide = answer.length * 6.7 + 34;
  return (
    <g className="refused">
      <path className="denied" pathLength={1} d={ink.line(...way)} />
      <path className="end" d={`M${ex - 6} ${ey - 6}l12 12m0 -12l-12 12`} />
      <g className="reply" transform={`translate(${x} ${y})`}>
        <rect x="-8" y="-11" width={wide} height="22" />
        <text y="4" textAnchor="middle">
          {mark}
        </text>
        <text x="16" y="4">
          {answer}
        </text>
      </g>
    </g>
  );
}

/** One moment of a scene: the site from where the eye is right now, at one step, or in front of a closed door. */
export function Picture({
  scene,
  turn,
  step,
  refusal,
}: {
  scene: Scene;
  turn: number;
  step: number;
  refusal: string | null;
}) {
  const ink = pen(turn, scene.site);
  const denied = scene.refusals?.all.find(({ mark }) => mark === refusal);
  return (
    <g className="building">
      {scene.draw(kit(ink, step, refusal))}
      {/* What only makes sense in the finished view. */}
      <g className="notes">
        {scene.stations.map((station, index) => {
          if (!station) return null;
          const { at: place, to, name, note, right } = station;
          const [x, y] = ink.at(...place);
          const side = right ? 1 : -1;
          const anchor = right ? "start" : "end";
          return (
            <g
              key={index}
              className={
                "station" + (!refusal && index + 1 === step ? " on" : "")
              }
            >
              <path className="pole" d={`M${x} ${y}V${to}`} />
              <circle cx={x} cy={to} r="10" />
              <text className="n" x={x} y={to + 4} textAnchor="middle">
                {index + 1}
              </text>
              <text
                className="name"
                x={x + 17 * side}
                y={to}
                textAnchor={anchor}
              >
                {name}
              </text>
              <text
                className="note"
                x={x + 17 * side}
                y={to + 14}
                textAnchor={anchor}
              >
                {note}
              </text>
            </g>
          );
        })}
        {scene.refusals?.all.map(({ mark, tag }) => (
          <g
            key={mark}
            className="tag"
            transform={`translate(${ink.at(...tag).join(" ")})`}
          >
            <rect x="-8" y="-8" width="16" height="16" />
            <text y="4" textAnchor="middle">
              {mark}
            </text>
          </g>
        ))}
        {denied && <Refused key={denied.mark} ink={ink} {...denied} />}
        {turn === 1 && !refusal && (
          <Traveller scene={scene} step={step} view={ink} />
        )}
      </g>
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

/** A drawing that explains itself step by step, until somebody takes over. */
export function Plan({
  scene,
  more,
  heading: Heading = "h3",
}: {
  scene: Scene;
  more?: { text: string; to: string };
  /** The level of the heading in it, so that it fits into the page around it. */
  heading?: "h2" | "h3";
}) {
  const { steps, refusals } = scene;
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
  }, [playing, visible, ready, step, steps.length]);

  const view = useMemo(() => pen(1, scene.site), [scene]);
  const denied = refusals?.all.find(({ mark }) => mark === refusal);
  const [x, y] = ready
    ? view.at(...(denied ? denied.tag : steps[step - 1].look))
    : [SHEET.w / 2, 300];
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
          <b>{scene.no}</b>
          {scene.name}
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
        style={{ "--x": x / SHEET.w, "--y": y / SHEET.h } as CSSProperties}
      >
        <svg
          className="drawing"
          viewBox={`0 0 ${SHEET.w} ${SHEET.h}`}
          role="img"
          aria-label={scene.summary}
        >
          <Frame no={scene.no} title={scene.title} {...SHEET} tip="plan-tip">
            <Picture scene={scene} turn={turn} step={step} refusal={refusal} />
          </Frame>
        </svg>
      </div>
      <ol
        className="stations"
        style={
          {
            "--columns":
              steps.length > 6 ? Math.ceil(steps.length / 2) : steps.length,
          } as CSSProperties
        }
      >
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
                {says && <code>{says}</code>}
              </p>
            </li>
          );
        })}
      </ol>
      {refusals && (
        <div
          className="refusals"
          style={{ "--closed": refusals.all.length } as CSSProperties}
        >
          <Heading>{refusals.title}</Heading>
          <p>{refusals.hint}</p>
          {more && (
            <a href={more.to}>
              {more.text} <ArrowRight size={14} />
            </a>
          )}
          <ul>
            {refusals.all.map(({ mark, what, answer }) => (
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
      )}
    </div>
  );
}
