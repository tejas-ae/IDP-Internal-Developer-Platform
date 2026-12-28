import { Layers2, Pause, Play } from "lucide-react";
import {
  Fragment,
  memo,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { CSSProperties, MouseEvent, PointerEvent } from "react";
import { Frame } from "../home/drawing";
import { still, useOnScreen } from "../motion";
import { penFrom, round } from "./axo";
import { floors, outside } from "./floors";
import { flow, GROUND, SIZE } from "./journey";
import type { Moment, Spotted } from "./journey";
import { kit } from "./kit";
import "./plan.css";
import "./layers.css";

const SHEET = { w: 1200, h: 700 };
/** The eye looks from low above, so that there is room to see between the floors. */
export const [WIDE, DEEP] = [1.08, 0.27];
const [SIDE, FRONT] = [SIZE * WIDE, SIZE * DEEP];
/** The middle of the pile on the sheet. It makes room for the words when it comes apart. */
const MIDDLE = { shut: 600, open: 378, down: 262 };
const GAP = { shut: 13, open: 82, more: 36 };
/** Where the words are. They stay there when the floors make room for one of them. */
const words = floors.map(
  (_, index) => MIDDLE.down + (index - 2.5) * GAP.open + FRONT,
);

const eye = (grow: number) =>
  penFrom(
    (x, y, z = 0) => [round((x - y) * WIDE), round((x + y) * DEEP - z * grow)],
    -Math.PI / 4,
  );
const flat = kit(eye(1), 0, null);
const mix = (from: number, to: number, part: number) =>
  from + (to - from) * part;
const between = (value: number, from: number, to: number) =>
  Math.min(Math.max((value - from) / (to - from), 0), 1);

/** How far somebody has scrolled to the pile: 0 when its sheet comes into the window, 1 when most of it is there. */
export function arrived(top: number, height: number, room: number) {
  const full = Math.min(height, room);
  const from = 0.35 * full;
  return between(room - top, from, from + Math.max(full / 2, 0.35 * room));
}
/** The gaps between the floors. A floor that somebody looks at gets more room, and the others give it. */
export function gapsAt(open: number, chosen: number | null) {
  const more = chosen ? GAP.more * open : 0;
  return floors
    .slice(1)
    .map(
      (_, index) =>
        mix(GAP.shut, GAP.open, open) +
        (index + 1 === chosen ? more : -more / (floors.length - 2)),
    );
}
/** Where every floor begins on the sheet, from above. */
export function topsAt(gaps: number[]) {
  let top = MIDDLE.down - gaps.reduce((sum, gap) => sum + gap, 0) / 2;
  return [top, ...gaps.map((gap) => (top += gap))];
}

/** A place on a floor, or on the way between two of them: how far from the middle of the pile, and how far down. */
export function onSheet(tops: number[], { floor, x, y }: Spotted) {
  const above = Math.floor(floor);
  const below = Math.min(above + 1, GROUND);
  const top = mix(tops[above], tops[below], floor - above);
  return [(x - y) * WIDE, top + (x + y) * DEEP - 5];
}

/** The floor that somebody points at. The air above a floor belongs to it, so there is no gap between two of them. */
export function floorAt(tops: number[], across: number, down: number) {
  const aside = Math.abs(across) / WIDE;
  if (aside > SIZE || down < tops[0] + aside * DEEP - 24) return null;
  const found = tops.findIndex(
    (top) => down <= top + (2 * SIZE - aside) * DEEP + 8,
  );
  return found < 0 ? null : found;
}

type Stage = {
  open: number;
  /** From here on it opens to the end, wherever somebody stops. */
  held: boolean;
  gaps: number[];
  /** Whether there is room for the words next to the pile. */
  wide: boolean;
  time: number;
  moment: Moment;
  step: ReturnType<typeof flow>;
};
/** The moment that somebody sees who does not want things to move: most of it is built, and work goes on. */
const REST = 49_300;

const each = (
  root: HTMLElement,
  name: string,
  what: (one: SVGElement, value: string) => void,
) =>
  root
    .querySelectorAll<SVGElement>(`[data-${name}]`)
    .forEach((one) => what(one, one.dataset[name]!));
/** It is out of the way before the words appear. */
const middleOf = ({ open, wide }: Pick<Stage, "open" | "wide">) => {
  const part = wide ? between(open, 0, 0.7) : 1;
  return mix(MIDDLE.shut, MIDDLE.open, part * part * (3 - 2 * part));
};
/** The styles put the words below the pile on smaller screens. */
const isWide = () =>
  typeof matchMedia !== "function" || matchMedia("(min-width: 1041px)").matches;

/** Puts the floors where they are, with the threads between them and the lines to their names. */
function arrange(root: HTMLElement, stage: Stage) {
  const x = middleOf(stage);
  const tops = topsAt(stage.gaps);
  each(root, "floor", (one, at) =>
    one.setAttribute("transform", `translate(${round(x)} ${round(tops[+at])})`),
  );
  each(root, "cord", (one, at) => {
    const [from, to] = [tops[+at] + 8, tops[+at + 1]];
    one.setAttribute(
      "d",
      [
        [x - SIDE, FRONT],
        [x + SIDE, FRONT],
        [x, 2 * FRONT],
      ]
        .map(([at, y]) => `M${round(at)} ${round(from + y)}V${round(to + y)}`)
        .join(""),
    );
  });
  each(root, "pin", (one, at) =>
    one.setAttribute(
      "transform",
      `translate(${round(x + SIDE + 20)} ${round(tops[+at] + FRONT)})`,
    ),
  );
  each(root, "leader", (one, at) =>
    one.setAttribute(
      "d",
      `M${round(x + SIDE + 31)} ${round(tops[+at] + FRONT)}h8L${round(x + SIDE + 58)} ${words[+at]}H${MIDDLE.open + SIDE + 56}`,
    ),
  );
  root.style.setProperty("--open", String(round(stage.open * 100) / 100));
}

/** Moves the lights, and wakes up what they pass. */
function light(root: HTMLElement, stage: Stage) {
  const { lights, awake, versions } = stage.moment;
  const middle = middleOf(stage);
  const tops = topsAt(stage.gaps);
  const at = (spot: Spotted) => {
    const [x, y] = onSheet(tops, spot);
    return `${round(middle + x)} ${round(y)}`;
  };
  each(root, "light", (one, slot) => {
    const mine = lights.find(({ number }) => number % 4 === +slot);
    one.classList.toggle("out", !mine);
    if (!mine) return;
    one.dataset.shape = mine.shape;
    one
      .querySelector(".body")!
      .setAttribute("transform", `translate(${at(mine.at)})`);
    const points = mine.trail.map(at);
    one
      .querySelectorAll(".trail")
      .forEach((trail, index) =>
        trail.setAttribute(
          "d",
          "M" + points.slice(0, index ? 8 : 18).join("L"),
        ),
      );
  });
  each(root, "part", (one, name) =>
    one.classList.toggle("on", awake.has(name)),
  );
  each(root, "words", (one, floor) =>
    one.classList.toggle("lit", awake.has("floor-" + floor)),
  );
  each(root, "plot", (one, plot) => {
    const version = versions[+plot];
    one.classList.toggle("built", version > 0);
    const sign = one.querySelector(".version")!;
    if (!version || sign.textContent === "V" + version) return;
    sign.textContent = "V" + version;
    // The next version comes down as the first one did.
    if (version > 1 && !still())
      one.animate([{ transform: "translateY(-20px)", opacity: 0.1 }, {}], {
        duration: 700,
        easing: "cubic-bezier(0.2, 0.7, 0.2, 1)",
      });
  });
}

/**
 * The whole platform as a pile of floors. It comes apart when somebody gets there, and then one can see it work.
 * `begin` is for somebody who wants to look at a later moment, in milliseconds.
 */
export function Layers({ begin }: { begin?: number }) {
  const root = useRef<HTMLDivElement>(null);
  const [sheet, visible] = useOnScreen<HTMLDivElement>();
  const [resting] = useState(still);
  const [wanted, setWanted] = useState(!resting);
  const [shut, setShut] = useState(false);
  const [grown, setGrown] = useState(resting ? 1 : 0);
  // The mouse only looks. A click or a tap stays.
  const [over, setOver] = useState<number | null>(null);
  const [kept, setKept] = useState<number | null>(null);
  const chosen = over ?? kept;
  const stage = useRef<Stage>(null);

  useLayoutEffect(() => {
    const step = flow();
    const open = resting ? 1 : 0;
    const start = begin ?? (resting ? REST : 0);
    let moment = step(0);
    for (let time = 0; time <= start; time += 100) moment = step(time);
    stage.current = {
      open,
      held: resting,
      gaps: gapsAt(open, null),
      wide: isWide(),
      time: start,
      moment,
      step,
    };
    arrange(root.current!, stage.current);
    light(root.current!, stage.current);
  }, [resting, begin]);

  useEffect(() => {
    const now = stage.current!;
    const settle = (open: number, gaps: number[], wide: boolean) => {
      const same =
        open === now.open &&
        wide === now.wide &&
        gaps.every((gap, index) => gap === now.gaps[index]);
      Object.assign(now, { open, gaps, wide });
      if (!same) arrange(root.current!, now);
      light(root.current!, now);
      setGrown(Math.round(between(open, 0.35, 1) * 30) / 30);
    };
    if (resting) {
      const open = shut ? 0 : 1;
      settle(open, gapsAt(open, chosen), isWide());
      return;
    }
    if (!visible) return;
    let before = 0;
    let frame = requestAnimationFrame(function move(time) {
      // Whoever comes back after a while finds it where it was.
      const past = before ? Math.min(time - before, 60) : 16;
      before = time;
      const { top, height } = sheet.current!.getBoundingClientRect();
      const there = arrived(top, height, innerHeight);
      now.held = there > (now.held ? 0.3 : 0.6);
      const wish = shut ? 0 : now.held ? 1 : there;
      const near = (from: number, to: number, slack: number) =>
        Math.abs(to - from) < slack
          ? to
          : mix(from, to, 1 - Math.exp(-past / 170));
      const open = near(now.open, wish, 0.001);
      const gaps = gapsAt(open, chosen).map((gap, index) =>
        near(now.gaps[index], gap, 0.05),
      );
      if (wanted && open > 0.9) {
        now.time += past;
        now.moment = now.step(now.time);
      }
      settle(open, gaps, isWide());
      frame = requestAnimationFrame(move);
    });
    return () => cancelAnimationFrame(frame);
  }, [visible, wanted, shut, chosen, resting, sheet]);

  const toggle = (index: number | null) =>
    setKept(kept === index ? null : index);
  // A page that is scrolled moves under the mouse. That is no wish to look at something.
  const looks = ({ pointerType, movementX, movementY }: PointerEvent) =>
    pointerType === "mouse" && (movementX !== 0 || movementY !== 0);
  const pointed = ({ currentTarget, clientX, clientY }: MouseEvent) => {
    const { left, top, width } = currentTarget.getBoundingClientRect();
    const scale = SHEET.w / width;
    return floorAt(
      topsAt(stage.current!.gaps),
      (clientX - left) * scale - middleOf(stage.current!),
      (clientY - top) * scale,
    );
  };
  const seen = (index: number) =>
    chosen === null ? "" : chosen === index ? " chosen" : " dim";
  return (
    <div
      ref={root}
      className={
        "studio plan drawn ready layers" +
        (shut ? " shut" : wanted && visible ? " playing" : "")
      }
    >
      <div className="studio-bar">
        <p>
          <b>A-001</b>
          <span>
            Six floors, one way<i> through</i>
          </span>
        </p>
        <div className="play-group">
          <button className="play pack" onClick={() => setShut(!shut)}>
            <Layers2 size={13} />
            <span>{shut ? "Take apart" : "Put together"}</span>
          </button>
          {!resting && (
            <button className="play" onClick={() => setWanted(!wanted)}>
              {wanted ? <Pause size={13} /> : <Play size={13} />}
              {wanted ? "Pause" : "Play"}
            </button>
          )}
        </div>
      </div>
      <div className="pile">
        <div ref={sheet} className="blueprint">
          <svg
            className={"drawing" + (over === null ? "" : " pointed")}
            viewBox={`0 0 ${SHEET.w} ${SHEET.h}`}
            role="img"
            onPointerMove={(event) => looks(event) && setOver(pointed(event))}
            onPointerLeave={() => setOver(null)}
            onClick={(event) => toggle(pointed(event))}
            aria-label="The platform as a pile of six floors that has come apart. A request starts on the highest floor, in the portal, on the command line or with a coding agent. It passes the sign-in and waits in front of the catalog until it is its turn. A workflow notes every step. Terraform and GitHub make what is needed, a branch and Argo CD say what runs, and on the ground a house stands in your AWS account. A separate check looks at it from outside, and the proof goes back up into the catalog."
          >
            <defs>
              <radialGradient id="layers-glow">
                <stop offset="0.2" stopColor="#fff" stopOpacity="0.4" />
                <stop offset="1" stopColor="#fff" stopOpacity="0" />
              </radialGradient>
              <linearGradient id="layers-shade" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0.3" stopColor="#001a30" stopOpacity="0.5" />
                <stop offset="0.95" stopColor="#001a30" stopOpacity="0" />
              </linearGradient>
            </defs>
            <Frame
              no="A-001"
              title="THE PLATFORM, TAKEN APART"
              {...SHEET}
              tip="layers-tip"
            >
              <g className="building">
                {/* From the ground up: a floor covers what lies behind it. */}
                {floors.map((_, index) => {
                  const at = GROUND - index;
                  return (
                    <Fragment key={at}>
                      {at < GROUND && <path className="cord" data-cord={at} />}
                      <g className={"storey" + seen(at)}>
                        <Storey at={at} grown={grown} />
                      </g>
                    </Fragment>
                  );
                })}
                <g className="names">
                  {floors.map(({ name }, at) => (
                    <g key={name} className={"name-of" + seen(at)}>
                      <path className="leader" data-leader={at} />
                      <g className="pin-of" data-pin={at} data-words={at}>
                        <circle r="11" />
                        <text y="4" textAnchor="middle">
                          {at + 1}
                        </text>
                      </g>
                    </g>
                  ))}
                </g>
                <g className="lights">
                  {[0, 1, 2, 3].map((at) => (
                    <g key={at} className="light out" data-light={at}>
                      <path className="trail" />
                      <path className="trail short" />
                      <Load />
                    </g>
                  ))}
                </g>
              </g>
            </Frame>
          </svg>
        </div>
        <ol className="floors">
          {floors.map(({ name, text }, index) => (
            <li
              key={name}
              className={seen(index).trim()}
              style={{ "--y": words[index] / SHEET.h } as CSSProperties}
              onPointerMove={(event) => looks(event) && setOver(index)}
              onPointerLeave={() => setOver(null)}
              onClick={() => toggle(index)}
            >
              <div data-words={index}>
                <button aria-pressed={kept === index}>
                  <b>{index + 1}</b>
                  {name}
                </button>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

/** One floor: its sheet, the way across it, and what stands on it. Only what stands on it grows. */
const Storey = memo(function Storey({
  at,
  grown,
}: {
  at: number;
  grown: number;
}) {
  const { way, draw } = floors[at];
  const ink = kit(eye(grown), 0, null);
  return (
    <g data-floor={at}>
      {flat.block([0, 0, SIZE, SIZE, 0, -8], "slab")}
      {at > 0 && (
        <path
          className="shade"
          d={flat.line([0, 0], [SIZE, 0], [SIZE, SIZE], [0, SIZE]) + "Z"}
        />
      )}
      {flat.way(false, ...way)}
      {draw(ink)}
      {at === GROUND && outside(ink)}
    </g>
  );
});

/** What travels: a sheet of paper, then a box, and at the end the proof. It always faces the reader. */
function Load() {
  return (
    <g className="body">
      <circle className="glow" cy="-10" r="28" fill="url(#layers-glow)" />
      <g className="as-paper">
        <path className="page" d="M-8 -22H8V0H-8Z" />
        <path className="text" d="M-5 -17H5M-5 -12.5H5M-5 -8H1" />
        <path className="yes" d="M-1 -5L1.5 -2.5L6 -9" />
      </g>
      <g className="as-box">
        <path className="page" d="M0 -22L11 -17V-3L0 2L-11 -3V-17Z" />
        <path className="text" d="M-11 -17L0 -12L11 -17M0 -12V2" />
      </g>
      <g className="as-proof">
        <circle className="page" cy="-10" r="10.5" />
        <path className="yes" d="M-5 -10L-1.5 -6L5.5 -14.5" />
      </g>
    </g>
  );
}
