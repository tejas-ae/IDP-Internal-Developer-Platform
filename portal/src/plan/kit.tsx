import type { CSSProperties, ReactNode } from "react";
import type { Pen, Place } from "./axo";

/** How high walls are cut, so that everybody can look into the rooms. */
export const CUT = 24;
/** Two corners on the ground, how high it is, and where it begins. */
export type Box = [
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  top: number,
  floor?: number,
];
/** Lettering lies on the ground along one of two directions, or hangs on one of the two visible walls. */
type Lie = "x" | "y" | "left" | "right";
const lies: Record<Lie, [Place, Place]> = {
  x: [
    [1, 0],
    [0, 1],
  ],
  y: [
    [0, -1],
    [1, 0],
  ],
  left: [
    [1, 0],
    [0, 0, -1],
  ],
  right: [
    [0, -1],
    [0, 0, -1],
  ],
};
const names = (...parts: (string | false | undefined)[]) =>
  parts.filter(Boolean).join(" ").trim();

/**
 * The parts that every drawing is made of. A scene calls them from the back to the front, so that whatever
 * stands in front covers the rest. What is drawn with dashes is planned or gone, and solid lines are there.
 */
export function kit(ink: Pen, step: number, denied: string | null) {
  const { at, line, lettering, turning } = ink;
  const shape = (...places: Place[]) => line(...places) + "Z";
  /** Lit while the story is at one of these steps. */
  const on = (...steps: number[]) => !denied && steps.includes(step) && "on";
  /** From this step on. A closed door is looked at as if nothing had happened yet. */
  const since = (first: number) => !denied && step >= first;

  const block = (box: Box, ...look: (string | false | undefined)[]) => {
    const [x0, y0, x1, y1, top, floor = 0] = box;
    return (
      <g className={names("block", ...look)}>
        <path
          className="left"
          pathLength={1}
          d={shape(
            [x0, y1, floor],
            [x1, y1, floor],
            [x1, y1, top],
            [x0, y1, top],
          )}
        />
        <path
          className="right"
          pathLength={1}
          d={shape(
            [x1, y0, floor],
            [x1, y1, floor],
            [x1, y1, top],
            [x1, y0, top],
          )}
        />
        <path
          className="top"
          pathLength={1}
          d={shape([x0, y0, top], [x1, y0, top], [x1, y1, top], [x0, y1, top])}
        />
      </g>
    );
  };
  const rows = (count: number, place: (i: number) => Place) =>
    Array.from({ length: count }, (_, i) => place(i));
  /** Whoever comes to a later step finds it there at once. */
  const delay = (first: number, seconds: number) =>
    ({ "--late": step === first ? `${seconds}s` : "0s" }) as CSSProperties;

  return {
    ...ink,
    step,
    denied,
    on,
    since,
    delay,
    block,
    /** The street in front of everything. Whoever is not from here comes along it. */
    street: ([x0, y0, x1, y1]: [number, number, number, number]) => (
      <>
        {block([x0, y0, x1, y1, 0, -4], "road")}
        <path
          className="tiles middle"
          d={line([x0, (y0 + y1) / 2], [x1, (y0 + y1) / 2])}
        />
      </>
    ),
    /** Something that is built during the story. Until then there is only its outline. */
    made: (
      first: number,
      box: Box,
      late = 0.3,
      ...look: (string | false | undefined)[]
    ) => (
      <g style={delay(first, late)}>
        {!since(first) && block(box, "planned")}
        {block(box, "rising", since(first) && "built", on(first), ...look)}
      </g>
    ),
    /** The same with storeys that come down from a crane, one after the other. `late` is when the first one comes. */
    tower: (
      first: number,
      [x0, y0, x1, y1]: [number, number, number, number],
      storeys: number,
      height: number,
      late: number,
      ...look: (string | false | undefined)[]
    ) => (
      <>
        {!since(first) && block([x0, y0, x1, y1, storeys * height], "planned")}
        {rows(storeys, (i) => [i * height, 0]).map(([floor], i) => (
          <g key={i} style={delay(first, late + i * 0.5)}>
            {block(
              [x0, y0, x1, y1, floor + height, floor],
              "rising",
              since(first) && "built",
              on(first),
              ...look,
            )}
          </g>
        ))}
      </>
    ),
    /** Something that is taken away during the story. Its outline stays. */
    gone: (last: number, box: Box, ...look: (string | false | undefined)[]) => (
      <>
        {since(last) && block(box, "planned")}
        {block(box, "leaving", since(last) && "left-behind", on(last), ...look)}
      </>
    ),
    /** A piece of ground that belongs to somebody, with its tiles and its name in front of it. */
    ground: (
      [x0, y0, x1, y1]: [number, number, number, number],
      name?: { text: string; side: "x" | "y"; from?: number },
      ...look: (string | false | undefined)[]
    ) => {
      const tiles = [];
      for (let x = x0 + 40; x < x1; x += 40) tiles.push(line([x, y0], [x, y1]));
      for (let y = y0 + 40; y < y1; y += 40) tiles.push(line([x0, y], [x1, y]));
      return (
        <>
          {block([x0, y0, x1, y1, 0, -9], "slab", ...look)}
          <path className="tiles" d={tiles.join("")} />
          {name && (
            <text
              className="ground"
              transform={
                name.side === "x"
                  ? lettering([x0 + (name.from ?? 4), y1 + 26], ...lies.x)
                  : lettering([x1 + 26, y1 - (name.from ?? 4)], ...lies.y)
              }
            >
              {name.text}
            </text>
          )}
        </>
      );
    },
    /** The floor of one room, which lights up while something happens there. */
    room: (
      [x0, y0, x1, y1]: [number, number, number, number],
      ...look: (string | false | undefined)[]
    ) => (
      <path
        className={names("room", ...look)}
        d={shape([x0, y0], [x1, y0], [x1, y1], [x0, y1])}
      />
    ),
    wall: (x0: number, y0: number, x1: number, y1: number, top = CUT) =>
      block([x0, y0, x1, y1, top], "wall"),
    text: (
      words: ReactNode,
      place: Place,
      lie: Lie,
      ...look: (string | false | undefined)[]
    ) => (
      <text
        className={names("lettering", ...look)}
        transform={lettering(place, ...lies[lie])}
      >
        {words}
      </text>
    ),
    /** A way on the ground. It has an arrow at its end and moves while something goes along it. */
    way: (lit: string | false, ...places: Place[]) => (
      <path
        className={names("wire way", lit)}
        d={line(...places)}
        markerEnd={`url(#plan-tip${lit ? "-on" : ""})`}
      />
    ),
    /** A line of sight. Whoever looks along it touches nothing. */
    sight: (lit: string | false, ...places: Place[]) => (
      <path
        className={names("wire way sight", lit)}
        d={line(...places)}
        markerEnd={`url(#plan-tip${lit ? "-on" : ""})`}
      />
    ),
    /** Thin lines without an inside. */
    lines: (d: string[], ...look: (string | false | undefined)[]) => (
      <path className={names("thin", ...look)} d={d.join("")} />
    ),
    /** A door leaf, with the quarter circle that it draws on the ground when it is given a radius. */
    leaf: (
      hinge: Place,
      tip: Place,
      ...look: (string | false | undefined)[]
    ) => (
      <path
        className={names("leaf", ...look)}
        d={shape(
          [hinge[0], hinge[1], 0],
          [tip[0], tip[1], 0],
          [tip[0], tip[1], CUT - 2],
          [hinge[0], hinge[1], CUT - 2],
        )}
      />
    ),
    swing: ([x, y]: Place, radius: number, from: number) => (
      <path
        className="swing"
        d={line(
          ...rows(10, (i) => {
            const angle = ((from + i * 10) * Math.PI) / 180;
            return [x + radius * Math.cos(angle), y + radius * Math.sin(angle)];
          }),
        )}
      />
    ),
    /** A flat area on one of the two visible walls: a door, a window, a sign. */
    panel: (
      side: "left" | "right",
      [a0, a1, low, high, wall]: [number, number, number, number, number],
      ...look: (string | false | undefined)[]
    ) => {
      const place = (a: number, z: number): Place =>
        side === "left" ? [a, wall, z] : [wall, a, z];
      return (
        <path
          className={names("panel", ...look)}
          d={shape(
            place(a0, low),
            place(a1, low),
            place(a1, high),
            place(a0, high),
          )}
        />
      );
    },
    cylinder: (
      [x, y, radius, top, floor = 0]: [number, number, number, number, number?],
      ...look: (string | false | undefined)[]
    ) => {
      const edge = (angle: number, z: number): Place => [
        x + radius * Math.cos(angle),
        y + radius * Math.sin(angle),
        z,
      ];
      const half = (z: number, back = false) =>
        rows(17, (i) =>
          edge(turning + ((back ? 16 - i : i) * Math.PI) / 16, z),
        );
      return (
        <g className={names("block round", ...look)}>
          <path
            className="left"
            pathLength={1}
            d={shape(...half(floor), ...half(top, true))}
          />
          <path
            className="top"
            pathLength={1}
            d={shape(
              ...rows(32, (i) => edge(turning + (i * Math.PI) / 16, top)),
            )}
          />
        </g>
      );
    },
    /** A figure for scale, as architects draw it. It always faces the reader. */
    person: (x: number, y: number, ...look: (string | false | undefined)[]) => (
      <g
        className={names("person", ...look)}
        transform={`translate(${at(x, y).join(" ")})`}
      >
        <path d="M-10 -24C-11 -42 -8 -48 0 -48C8 -48 11 -42 10 -24L6 -24L5 0H1L0 -20L-1 0H-5L-6 -24Z" />
        <circle cy="-56" r="6" />
      </g>
    ),
    /** The instrument of a surveyor: it looks, and it touches nothing. */
    level: (x: number, y: number, ...look: (string | false | undefined)[]) => (
      <g className={names("level", ...look)}>
        <path
          d={
            line([x, y, 54], [x - 16, y + 14]) +
            line([x, y, 54], [x + 18, y + 12]) +
            line([x, y, 54], [x - 2, y - 20])
          }
        />
        {block([x - 14, y - 5, x + 16, y + 5, 66, 54])}
      </g>
    ),
    /** A desk with a screen. */
    desk: (
      [x0, y0]: [number, number],
      words: ReactNode[],
      ...look: (string | false | undefined)[]
    ) => (
      <g className={names("seat", ...look)}>
        {block([x0, y0, x0 + 88, y0 + 48, 18], "desk")}
        {block([x0 + 8, y0 + 2, x0 + 80, y0 + 7, 64, 18], "screen")}
        {words.map((word, i) => (
          <text
            key={i}
            className="lettering"
            transform={lettering([x0 + 14, y0 + 7, 48 - 16 * i], ...lies.left)}
          >
            {word}
          </text>
        ))}
      </g>
    ),
    /** A tower crane, seen from the side. Its arm ends above the middle of what it builds. */
    crane: (x: number, y: number, ...look: (string | false | undefined)[]) => {
      const [top, tip, middle] = [168, 77, 55];
      const reach = (far: number, z: number): Place => [x - far, y + far, z];
      return (
        <g className={names("crane", ...look)}>
          <path
            d={
              line(reach(3, 0), reach(3, 196), reach(-3, 196), reach(-3, 0)) +
              line(...rows(15, (i) => reach(i % 2 ? -3 : 3, 12 * i))) +
              line(reach(-30, top), reach(tip, top), reach(tip, top + 9)) +
              line(reach(tip, top + 9), reach(-30, top + 9), reach(-30, top)) +
              line(
                ...rows(11, (i) => reach(3 + 7 * i, i % 2 ? top + 9 : top)),
              ) +
              line(
                reach(-30, top + 9),
                reach(0, 196),
                reach(tip - 8, top + 9),
              ) +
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
    },
    /** A barrier across a way. It is up when somebody may pass. */
    barrier: (
      [x, y]: [number, number],
      along: "x" | "y",
      open: boolean,
      ...look: (string | false | undefined)[]
    ) => {
      const end = (far: number, z: number): Place =>
        along === "x" ? [x + far, y, z] : [x, y + far, z];
      return (
        <g className={names("barrier", open ? "up" : "down", ...look)}>
          {block([x - 5, y - 5, x + 5, y + 5, 26])}
          <path
            d={
              open
                ? line(end(0, 24), end(14, 66))
                : line(end(0, 20), end(48, 20))
            }
          />
        </g>
      );
    },
    /** Here it ends. */
    cross: (place: Place) => {
      const [x, y] = at(...place);
      return (
        <path className="end" d={`M${x - 6} ${y - 6}l12 12m0 -12l-12 12`} />
      );
    },
    /** A key, always seen from the front. */
    key: (place: Place, ...look: (string | false | undefined)[]) => (
      <g
        className={names("key", ...look)}
        transform={`translate(${at(...place).join(" ")})`}
      >
        <circle r="4.5" />
        <path d="M4.5 0H18M13 0V5M17 0V5" />
      </g>
    ),
    /** A house with a door to the lower left and two windows. */
    house: (
      [x0, y0, x1, y1, top]: [number, number, number, number, number],
      ...look: (string | false | undefined)[]
    ) => {
      const half = (x0 + x1) / 2;
      return (
        <g className={names("house", ...look)}>
          {block([x0, y0, x1, y1, top])}
          <path
            className="panel"
            d={
              shape(
                [half - 9, y1, 0],
                [half + 9, y1, 0],
                [half + 9, y1, 26],
                [half - 9, y1, 26],
              ) +
              [0.3, 0.7]
                .map((part) => {
                  const y = y0 + (y1 - y0) * part;
                  return shape(
                    [x1, y - 6, top * 0.45],
                    [x1, y + 6, top * 0.45],
                    [x1, y + 6, top * 0.72],
                    [x1, y - 6, top * 0.72],
                  );
                })
                .join("")
            }
          />
        </g>
      );
    },
  };
}
export type Kit = ReturnType<typeof kit>;
