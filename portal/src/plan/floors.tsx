import type { ReactNode } from "react";
import type { Kit } from "./kit";
import { lookout, marks, plots, seats } from "./journey";

/** Something that a light can wake up on its way. */
const part = (name: string, look: string, ...what: ReactNode[]) => (
  <g data-part={name} className={look}>
    {what.map((one, index) => (
      <g key={index}>{one}</g>
    ))}
  </g>
);

export type Floor = {
  name: string;
  text: string;
  /** The way of a request on this floor. */
  way: [number, number][];
  /** From the back to the front, like every drawing. */
  draw: (kit: Kit) => ReactNode;
};

/** The platform from above: what somebody touches, down to what runs. */
export const floors: Floor[] = [
  {
    name: "Ask",
    text: "In the portal or on the command line. A coding agent may ask as well, and it needs your yes.",
    way: [
      [38, 226],
      [226, 226],
      [226, 24],
    ],
    draw: ({ block, text, person, line, lines }) => (
      <>
        {part(
          "api",
          "gateway",
          block([204, 70, 210, 77, 36]),
          block([242, 70, 248, 77, 36]),
          block([204, 70, 248, 77, 50, 36]),
          text("API", [217, 77, 39], "left", "bright"),
        )}
        {seats.map(([x], index) => (
          <g key={x}>
            {part(
              "seat-" + index,
              "seat",
              <>
                {block([x - 30, 116, x + 30, 150, 13], "desk")}
                {block([x - 25, 118, x + 25, 122, 47, 13], "screen")}
                {text(
                  ["PORTAL", "$ idp", "AGENT"][index],
                  [x - 20, 122, 33],
                  "left",
                  "bright",
                )}
                {lines([
                  line([x - 20, 122, 24], [x + 12, 122, 24]),
                  line([x - 20, 122, 19], [x + 2, 122, 19]),
                ])}
              </>,
              index < 2 && person(x + 14, 172),
            )}
          </g>
        ))}
      </>
    ),
  },
  {
    name: "Check in",
    text: "Who asks, and for which team? Then the catalog saves the request, and it waits its turn.",
    way: [
      [226, 24],
      [226, 226],
      [24, 226],
    ],
    draw: ({ block, text, cylinder, barrier, key }) => (
      <>
        {part(
          "gate",
          "machine",
          block([146, 52, 200, 116, 40]),
          text("SIGN-IN", [200, 110, 23], "right"),
          key([164, 90, 50]),
        )}
        {part(
          "catalog",
          "",
          block([12, 172, 62, 175, 15]),
          text("CATALOG", [17, 175, 5], "left"),
          cylinder([98, 156, 32, 13]),
          cylinder([98, 156, 32, 27, 14]),
          cylinder([98, 156, 32, 41, 28]),
        )}
        <g data-part="gate" className="passage">
          {barrier([206, 142], "x", false)}
          {barrier([206, 142], "x", true)}
        </g>
      </>
    ),
  },
  {
    name: "Remember",
    text: "A workflow notes every step. If the program is killed, a new one goes on where the notes end.",
    way: [
      [24, 226],
      [226, 226],
      [226, 24],
    ],
    draw: ({ block, text, line, lines }) => (
      <>
        <g data-part="crash" className="program">
          {part(
            "program",
            "machine",
            block([112, 112, 182, 182, 36]),
            text("WORKFLOW", [120, 182, 23], "left"),
          )}
          {text("KILLED", [120, 182, 23], "left", "bad")}
        </g>
        {marks.map(([x, y], index) => {
          const along = index < 3;
          return (
            <g key={index}>
              {part(
                "mark-" + index,
                "card",
                along
                  ? block([x - 11, 203, x + 11, 207, 23])
                  : block([203, y - 11, 207, y + 11, 23]),
                <g className="tick">
                  {lines([
                    along
                      ? line(
                          [x - 5, 207, 12],
                          [x - 1, 207, 6],
                          [x + 6, 207, 18],
                        )
                      : line(
                          [207, y + 5, 12],
                          [207, y + 1, 6],
                          [207, y - 6, 18],
                        ),
                  ])}
                </g>,
              )}
            </g>
          );
        })}
      </>
    ),
  },
  {
    name: "Make",
    text: "Terraform prepares what the checked plan lists. GitHub builds your code and tests the image.",
    way: [
      [226, 24],
      [226, 226],
      [24, 226],
    ],
    draw: ({ block, text, line, lines }) => (
      <>
        {part(
          "terraform",
          "machine",
          block([140, 66, 200, 130, 42]),
          text("TERRAFORM", [200, 126, 26], "right"),
          lines([
            line([150, 76, 42], [190, 76, 42], [190, 120, 42], [150, 120, 42]) +
              "Z",
            line([170, 76, 42], [170, 120, 42]),
            line([150, 98, 42], [190, 98, 42]),
          ]),
        )}
        {part(
          "build",
          "machine",
          block([54, 132, 110, 196, 44]),
          text("GITHUB", [60, 196, 28], "left"),
          block([110, 142, 158, 190, 10]),
          block([122, 154, 146, 178, 30, 10], "crate"),
        )}
      </>
    ),
  },
  {
    name: "Declare",
    text: "The exact image goes into a branch. Argo CD reads it and starts this one, and nothing else.",
    way: [
      [24, 226],
      [226, 226],
      [226, 24],
    ],
    draw: ({ block, text, line, lines, cylinder, panel }) => (
      <>
        {part(
          "branch",
          "",
          block([40, 134, 134, 200, 13], "desk"),
          lines([
            line([50, 180, 13], [124, 180, 13]),
            line([66, 180, 13], [82, 154, 13], [124, 154, 13]),
          ]),
          [
            [52, 180],
            [86, 180],
            [122, 180],
            [86, 154],
            [122, 154],
          ].map(([x, y]) => (
            <g key={x + "-" + y}>{cylinder([x, y, 6, 18, 13])}</g>
          )),
          text("BRANCH", [46, 200, 3], "left"),
        )}
        {part(
          "argo",
          "machine",
          block([150, 90, 200, 162, 44]),
          panel("right", [132, 156, 6, 25, 200], "wanted"),
          panel("right", [96, 120, 6, 25, 200], "real"),
          text("=", [200, 129, 12], "right", "bright"),
          text("ARGO CD", [200, 156, 32], "right"),
        )}
      </>
    ),
  },
  {
    name: "Run",
    text: "In your own AWS account. A separate check asks the address, and the proof goes into the catalog.",
    way: [
      [226, 24],
      [226, 226],
      [52, 226],
    ],
    draw: (k) => (
      <>
        {plots.map(([x, y], index) => {
          // The front of a house looks at the way, so it is one wall or the other.
          const side = y === 226 ? "left" : "right";
          const from = (side === "left" ? x : y) - 24;
          const box: [number, number, number, number] =
            side === "left"
              ? [from, 158, from + 48, 206]
              : [158, from, 206, from + 48];
          const tall = [38, 46, 54, 32][index];
          const window = (at: number, low: number) => (
            <g key={at + "-" + low}>
              {k.panel(side, [from + at, from + at + 9, low, low + 9, 206])}
            </g>
          );
          return (
            <g key={index}>
              {k.block([...box, tall], "planned")}
              <g data-plot={index} className="rising">
                {/* Whoever uses the service comes from outside, also while a new version starts. */}
                <path
                  className="visits"
                  d={
                    side === "left"
                      ? k.line([x + 6, 292], [x + 6, 210])
                      : k.line([292, y + 6], [210, y + 6])
                  }
                />
                {k.block([...box, tall])}
                {k.panel(side, [from + 19, from + 29, 0, 14, 206])}
                {window(5, 6)}
                {window(34, 6)}
                {tall > 45 && [5, 19.5, 34].map((at) => window(at, 21))}
                {k.text(
                  <tspan className="version">V1</tspan>,
                  side === "left"
                    ? [from + 6, 206, tall - 10]
                    : [206, from + 42, tall - 10],
                  side,
                  "bright",
                )}
              </g>
            </g>
          );
        })}
      </>
    ),
  },
];

/** What stands outside: the check. It changes nothing, and it comes to a house like every visitor. */
export const outside = (k: Kit) => {
  const [x, y] = lookout;
  return (
    <>
      {plots.map(([px, py], index) => (
        <g key={index} data-part={"calls-" + index} className="calls">
          {py === 226
            ? k.way("on", [x, 270], [px + 6, 270], [px + 6, 208])
            : k.way("on", [x, 270], [270, 270], [270, py + 6], [208, py + 6])}
        </g>
      ))}
      {k.block([x - 20, y - 20, x + 20, y + 20, 0, -8], "slab")}
      <g data-part="check">{k.level(x, y, "small")}</g>
    </>
  );
};
