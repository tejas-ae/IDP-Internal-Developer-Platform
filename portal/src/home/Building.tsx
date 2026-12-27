import type { ReactNode } from "react";
import { pen } from "./axo";
import type { Pen, Place } from "./axo";

/** How high the walls are cut, so that everybody can look into the rooms. */
const CUT = 24;

/** What the agent sees on its screen while the story goes on. */
const answers = [
  "SIGNED IN",
  "ASKED",
  "WAITS",
  "CONFIRMED",
  "NOT PROVEN",
  "PROVEN",
];

/**
 * What an agent cannot do, and where in the building that ends: the way from its desk to the place that stops
 * it, and what its screen says then.
 */
export const refusals: {
  mark: string;
  what: string;
  answer: string;
  says: string;
  way: Place[];
  tag: Place;
}[] = [
  {
    mark: "A",
    what: "Confirm its own proposal",
    answer: "There is no tool for it",
    says: "NO TOOL",
    way: [
      [110, 478],
      [110, 332],
      [178, 332],
      [178, 290],
      [192, 290],
    ],
    tag: [200, 250, 44],
  },
  {
    mark: "B",
    what: "Delete a service",
    answer: "Only a person can",
    says: "NO TOOL",
    way: [
      [110, 478],
      [110, 432],
      [432, 432],
      [432, 206],
    ],
    tag: [474, 200, 30],
  },
  {
    mark: "C",
    what: "Use its sign-in anywhere else",
    answer: "Refused",
    says: "REFUSED",
    way: [
      [110, 478],
      [110, 432],
      [300, 432],
      [300, 406],
    ],
    tag: [258, 400, 40],
  },
  {
    mark: "D",
    what: "See an AWS key or a password",
    answer: "There is none to see",
    says: "NO KEYS",
    way: [
      [110, 478],
      [110, 332],
      [44, 332],
      [44, 238],
      [34, 238],
    ],
    tag: [20, 238, 60],
  },
  {
    mark: "E",
    what: "Go on after you switch it off",
    answer: "It stops at once",
    says: "STOPPED",
    way: [
      [110, 478],
      [110, 408],
    ],
    tag: [366, 236, 58],
  },
];

/** The names of the rooms stand on poles, in front of or behind the building. */
const stations: {
  at: Place;
  to: number;
  name: string;
  note: string;
  right?: boolean;
}[] = [
  {
    at: [110, 400],
    to: 200,
    name: "ITS OWN DOOR",
    note: "a sign-in for this one address",
  },
  {
    at: [110, 290, 22],
    to: 142,
    name: "THE COUNTER",
    note: "five open at most, 24 hours each",
  },
  {
    at: [280, 314, 10],
    to: 540,
    name: "YOUR DESK",
    note: "you read every line",
  },
  {
    at: [300, 200],
    to: 540,
    name: "YOUR YES",
    note: "opens the workshop",
    right: true,
  },
  {
    at: [300, 42, 56],
    to: 110,
    name: "THE WORKSHOP",
    note: "Terraform, GitHub, Argo CD",
    right: true,
  },
  {
    at: [110, 100, 66],
    to: 54,
    name: "A SEPARATE CHECK",
    note: "reads only, changes nothing",
  },
];

function Block({
  ink,
  at: [x0, y0, x1, y1, top, floor = 0],
  className = "",
}: {
  ink: Pen;
  at: [number, number, number, number, number, number?];
  className?: string;
}) {
  const face = (...places: Place[]) => ink.line(...places) + "Z";
  return (
    <g className={("block " + className).trim()}>
      <path
        className="left"
        pathLength={1}
        d={face([x0, y1, floor], [x1, y1, floor], [x1, y1, top], [x0, y1, top])}
      />
      <path
        className="right"
        pathLength={1}
        d={face([x1, y0, floor], [x1, y1, floor], [x1, y1, top], [x1, y0, top])}
      />
      <path
        className="top"
        pathLength={1}
        d={face([x0, y0, top], [x1, y0, top], [x1, y1, top], [x0, y1, top])}
      />
    </g>
  );
}

/** A tower crane, seen from the side. Its arm ends above the middle of the new house. */
function Crane({ ink: { line }, lit }: { ink: Pen; lit: string }) {
  const [top, tip, middle] = [168, 77, 55];
  const reach = (far: number, z: number): Place => [560 - far, 50 + far, z];
  const lattice = (count: number, place: (i: number) => Place) =>
    line(...Array.from({ length: count }, (_, i) => place(i)));
  return (
    <g className={"crane" + lit}>
      <path
        d={
          line(reach(3, 0), reach(3, 196), reach(-3, 196), reach(-3, 0)) +
          lattice(15, (i) => reach(i % 2 ? -3 : 3, 12 * i)) +
          line(reach(-30, top), reach(tip, top), reach(tip, top + 9)) +
          line(reach(tip, top + 9), reach(-30, top + 9), reach(-30, top)) +
          lattice(11, (i) => reach(3 + 7 * i, i % 2 ? top + 9 : top)) +
          line(reach(-30, top + 9), reach(0, 196), reach(tip - 8, top + 9)) +
          line(
            reach(-30, top),
            reach(-30, top - 16),
            reach(-18, top - 16),
            reach(-18, top),
          )
        }
      />
      <path d={line(reach(middle, top), reach(middle, top - 26))} />
    </g>
  );
}

/** The agent tries it, and the drawing shows where that ends. */
function Refused({
  ink,
  mark,
  answer,
  way,
  tag,
}: { ink: Pen } & (typeof refusals)[number]) {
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

/** A house, seen from above with its walls cut open. Every rule of the platform is a wall, a door or a counter. */
export function Building({
  turn,
  step,
  refusal,
  children,
}: {
  turn: number;
  step: number;
  refusal: string | null;
  children?: ReactNode;
}) {
  const ink = pen(turn);
  const { at, line, lettering } = ink;
  const on = (...steps: number[]) =>
    !refusal && steps.includes(step) ? " on" : "";
  const denied = refusals.find(({ mark }) => mark === refusal);
  const wall = (x0: number, y0: number, x1: number, y1: number, top = CUT) => (
    <Block ink={ink} at={[x0, y0, x1, y1, top]} className="wall" />
  );
  const slab = (
    x0: number,
    y0: number,
    x1: number,
    y1: number,
    lit: string,
  ) => (
    <Block ink={ink} at={[x0, y0, x1, y1, 0, -9]} className={"slab" + lit} />
  );
  /** The floor of one room, which lights up while something happens there. */
  const room = (
    x0: number,
    y0: number,
    x1: number,
    y1: number,
    lit: string,
  ) => (
    <path
      className={"room" + lit}
      d={line([x0, y0], [x1, y0], [x1, y1], [x0, y1]) + "Z"}
    />
  );
  const tiles = (x0: number, y0: number, x1: number, y1: number) => {
    const lines = [];
    for (let x = x0 + 40; x < x1; x += 40) lines.push(line([x, y0], [x, y1]));
    for (let y = y0 + 40; y < y1; y += 40) lines.push(line([x0, y], [x1, y]));
    return <path className="tiles" d={lines.join("")} />;
  };
  /** A door leaf with the quarter circle that it draws on the floor. */
  const leaf = (hinge: Place, tip: Place, className: string) => (
    <path
      className={"leaf " + className}
      d={
        line(
          [hinge[0], hinge[1], 0],
          [tip[0], tip[1], 0],
          [tip[0], tip[1], CUT - 2],
          [hinge[0], hinge[1], CUT - 2],
        ) + "Z"
      }
    />
  );
  const swing = ([x, y]: Place, radius: number, from: number) => (
    <path
      className="swing"
      d={line(
        ...Array.from({ length: 10 }, (_, i): Place => {
          const angle = ((from + i * 10) * Math.PI) / 180;
          return [x + radius * Math.cos(angle), y + radius * Math.sin(angle)];
        }),
      )}
    />
  );
  const way = (lit: string, ...places: Place[]) => (
    <path
      className={"wire way" + lit}
      d={line(...places)}
      markerEnd={`url(#plan-tip${lit ? "-on" : ""})`}
    />
  );
  // The yes opens the door to the workshop. Without it, everything in the yard is only planned.
  const built = !refusal && step >= 5;
  const off = refusal === "E";
  const [px, py] = at(300, 352);
  return (
    <g className="building">
      {/* The ground: three places that belong to somebody. */}
      {slab(0, 424, 200, 600, on(1))}
      {slab(88, 400, 132, 424, on(1))}
      {slab(0, 0, 400, 400, "")}
      {slab(400, 76, 424, 124, on(5))}
      {slab(424, 0, 600, 200, on(5))}
      {tiles(0, 424, 200, 600)}
      {tiles(0, 0, 400, 400)}
      {tiles(424, 0, 600, 200)}
      {room(8, 204, 196, 392, on(2))}
      {room(204, 204, 392, 392, on(3, 4))}
      {room(204, 8, 392, 196, on(5))}
      {room(8, 8, 196, 196, on(6))}
      <g className="ground">
        <text transform={lettering([4, 626], [1, 0], [0, 1])}>
          YOUR CODING AGENT
        </text>
        <text transform={lettering([214, 426], [1, 0], [0, 1])}>
          YOUR SERVER
        </text>
        <text transform={lettering([626, 190], [0, -1], [1, 0])}>
          YOUR AWS ACCOUNT
        </text>
      </g>

      {/* The way of a proposal, and the way of the answer. */}
      {way(on(1, 2), [110, 478], [110, 308])}
      {way(on(3), [164, 290], [258, 290])}
      {way(on(5), [300, 258], [300, 100], [464, 100])}
      {way(on(6), [84, 124], [84, 272])}
      {way(on(6), [84, 306], [84, 478])}
      {swing([88, 396], 44, 270)}
      {swing([322, 200], 44, 180)}

      {/* From the back to the front, so that whatever stands in front covers the rest. */}
      {wall(0, 0, 8, 400)}
      {wall(8, 0, 400, 8)}
      <g className={"level" + on(6)}>
        <path
          d={
            line([110, 100, 54], [94, 114]) +
            line([110, 100, 54], [128, 112]) +
            line([110, 100, 54], [108, 80])
          }
        />
        <Block ink={ink} at={[96, 95, 126, 105, 66, 54]} />
      </g>
      {wall(8, 196, 66, 204)}
      <Block ink={ink} at={[66, 196, 104, 204, 10]} className="sill" />
      {wall(104, 196, 204, 204)}
      {wall(196, 8, 204, 196)}

      <Block
        ink={ink}
        at={[218, 22, 258, 62, 40]}
        className={"machine" + on(5)}
      />
      <Block
        ink={ink}
        at={[276, 22, 324, 62, 56]}
        className={"machine" + on(5)}
      />
      <Block
        ink={ink}
        at={[342, 22, 382, 62, 32]}
        className={"machine" + on(5)}
      />

      <Block
        ink={ink}
        at={[12, 212, 28, 264, 42]}
        className={"empty" + (refusal === "D" ? " no" : "")}
      />
      <Block
        ink={ink}
        at={[60, 276, 160, 304, 22]}
        className={"desk" + on(2)}
      />

      {wall(204, 196, 278, 204)}
      {leaf(
        [322, 200],
        built ? [322, 156] : [278, 200],
        built ? "open" : "shut",
      )}
      {wall(322, 196, 400, 204)}
      {wall(196, 204, 204, 268)}
      <Block ink={ink} at={[196, 268, 204, 312, 14]} className="sill" />
      {wall(196, 312, 204, 392)}
      {wall(0, 392, 88, 400)}
      {leaf([88, 396], off ? [132, 396] : [88, 352], off ? "shut no" : "open")}
      {wall(132, 392, 278, 400)}
      {wall(392, 8, 400, 76)}
      {wall(392, 124, 400, 392)}

      <g className={"seat" + on(3, 4)}>
        <Block ink={ink} at={[256, 262, 344, 314, 20]} className="desk" />
        <Block ink={ink} at={[268, 265, 332, 270, 54, 20]} className="screen" />
        <text transform={lettering([275, 270, 40], [1, 0], [0, 0, -1])}>
          PORTAL
        </text>
      </g>
      <g className={"switch" + (off ? " no" : "")}>
        <Block ink={ink} at={[356, 226, 376, 246, 30]} />
        <path d={line([366, 236, 30], [off ? 378 : 354, 236, 46])} />
      </g>
      <g className={"person" + on(3, 4)} transform={`translate(${px} ${py})`}>
        <path d="M-10 -24C-11 -42 -8 -48 0 -48C8 -48 11 -42 10 -24L6 -24L5 0H1L0 -20L-1 0H-5L-6 -24Z" />
        <circle cy="-56" r="6" />
      </g>
      <Block
        ink={ink}
        at={[278, 394, 322, 398, CUT - 2]}
        className={"shut" + (refusal === "C" ? " no" : "")}
      />
      {wall(322, 392, 400, 400)}

      <g className={"terminal" + on(1, 2, 6) + (denied ? " no" : "")}>
        <Block ink={ink} at={[66, 486, 154, 532, 18]} className="desk" />
        <Block ink={ink} at={[74, 488, 146, 493, 64, 18]} className="screen" />
        <text transform={lettering([80, 493, 48], [1, 0], [0, 0, -1])}>
          &gt;<tspan className="cursor">_</tspan>
        </text>
        <text transform={lettering([80, 493, 32], [1, 0], [0, 0, -1])}>
          {denied?.says ?? answers[step - 1]}
        </text>
      </g>

      {/* The yard: what runs already, and what is only planned until it is built. */}
      <Block ink={ink} at={[562, 18, 590, 46, 44]} className="service" />
      <Crane ink={ink} lit={on(5)} />
      <Block ink={ink} at={[470, 70, 540, 140, 84]} className="planned" />
      {[0, 1, 2].map((storey) => (
        <Block
          key={storey}
          ink={ink}
          at={[470, 70, 540, 140, 28 * storey + 28, 28 * storey]}
          className={`storey s${storey}` + (built ? " built" : "") + on(5, 6)}
        />
      ))}
      <text transform={lettering([479, 140, 66], [1, 0], [0, 0, -1])}>
        MY-APP
      </text>
      <text transform={lettering([540, 130, 66], [0, -1], [0, 0, -1])}>
        {!built ? "PLANNED" : step === 5 ? "BUILT" : "CHECKED"}
      </text>
      <Block ink={ink} at={[568, 158, 592, 182, 18]} className="service" />
      <path
        className={"fence" + (refusal === "B" ? " no" : "")}
        d={
          line([424, 200, 14], [600, 200, 14], [600, 0, 14]) +
          [424, 468, 512, 556, 600]
            .map((x) => line([x, 200], [x, 200, 18]))
            .join("") +
          [150, 100, 50, 0].map((y) => line([600, y], [600, y, 18])).join("")
        }
      />
      {way(" sight" + on(6), [128, 100, 61], [470, 105, 84])}

      {/* What only makes sense in the finished view. */}
      <g className="notes">
        {stations.map(({ at: place, to, name, note, right }, index) => {
          const [x, y] = at(...place);
          const side = right ? 1 : -1;
          return (
            <g key={name} className={"station" + on(index + 1)}>
              <path className="pole" d={`M${x} ${y}V${to}`} />
              <circle cx={x} cy={to} r="10" />
              <text className="n" x={x} y={to + 4} textAnchor="middle">
                {index + 1}
              </text>
              <text
                className="name"
                x={x + 17 * side}
                y={to}
                textAnchor={right ? "start" : "end"}
              >
                {name}
              </text>
              <text
                className="note"
                x={x + 17 * side}
                y={to + 14}
                textAnchor={right ? "start" : "end"}
              >
                {note}
              </text>
            </g>
          );
        })}
        {refusals.map(({ mark, tag }) => {
          const [x, y] = at(...tag);
          return (
            <g key={mark} className="tag" transform={`translate(${x} ${y})`}>
              <rect x="-8" y="-8" width="16" height="16" />
              <text y="4" textAnchor="middle">
                {mark}
              </text>
            </g>
          );
        })}
        {denied && <Refused key={denied.mark} ink={ink} {...denied} />}
        {children}
      </g>
    </g>
  );
}
