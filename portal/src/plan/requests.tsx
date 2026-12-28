import type { Refusal, Scene } from "./scene";

const gates = [150, 224, 298, 372];
/** What can be in the way. The portal says exactly this, and the drawing shows where the request stands then. */
const reasons: Refusal[] = [
  {
    mark: "A",
    what: "The AWS login has ended",
    answer: "Sign in again, it goes on by itself",
    way: [
      [60, 300],
      [140, 300],
    ],
    tag: [150, 262, 78],
  },
  {
    mark: "B",
    what: "It would go above the limit",
    answer: "It starts when there is room",
    way: [
      [60, 300],
      [214, 300],
    ],
    tag: [224, 262, 78],
  },
  {
    mark: "C",
    what: "Its kind needs a person",
    answer: "Somebody starts it by hand",
    way: [
      [60, 300],
      [288, 300],
    ],
    tag: [298, 262, 78],
  },
  {
    mark: "D",
    what: "Its code is not checked yet",
    answer: "It waits for the check",
    way: [
      [60, 300],
      [362, 300],
    ],
    tag: [372, 262, 78],
  },
  {
    mark: "E",
    what: "Another one is at work",
    answer: "It is the next one",
    way: [
      [60, 300],
      [430, 300],
    ],
    tag: [470, 250, 60],
  },
];

/** A request on its way to the building site, and the four gates before anything starts. */
export const requests: Scene = {
  no: "D-401",
  title: "WHAT A REQUEST WAITS FOR",
  name: "Four gates before anything starts",
  summary:
    "A road with four gates leads from the place where requests wait to the building site. The gates ask for a valid AWS login, for room under the monthly limit, whether this kind may start by itself, and whether the code was checked. Behind them, one request after the other is carried out.",
  site: {
    outline: [
      [0, 370, -9],
      [0, 230, 40],
      [430, 90, 60],
      [660, 90, 190],
      [660, 370, -9],
      [430, 370, -9],
    ],
    scale: 1.04,
    flat: 0.8,
    middle: 300,
  },
  steps: [
    {
      title: "It is saved",
      text: "The request waits in the catalog. It costs nothing, and you can still cancel it.",
      says: "accepted",
      look: [60, 300],
      track: [[60, 300, 30]],
    },
    {
      title: "Is somebody signed in?",
      text: "The program works with a short AWS login of the person who runs the platform. No key is stored.",
      says: "aws login",
      look: [150, 290],
      track: [
        [60, 300, 30],
        [80, 300, 56],
        [186, 300, 40],
      ],
    },
    {
      title: "Is there room?",
      text: "All services together stay below a monthly limit. A small request may pass a large one.",
      says: "--budget 75",
      look: [220, 290],
      track: [
        [186, 300, 40],
        [260, 300, 40],
      ],
    },
    {
      title: "May it start by itself?",
      text: "Web services may. Other kinds wait for a person, until you allow them.",
      says: "--kinds python-http own-app",
      look: [300, 290],
      track: [
        [260, 300, 40],
        [334, 300, 40],
      ],
    },
    {
      title: "Is the code checked?",
      text: "Your app has to answer in a test run. The platform's own code has to pass all of its checks.",
      says: "passed",
      look: [380, 280],
      track: [
        [334, 300, 40],
        [408, 300, 40],
      ],
    },
    {
      title: "Then it is built",
      text: "One at a time. The portal shows every step, and in the end what you can use.",
      says: "running",
      look: [540, 230],
      track: [
        [408, 300, 40],
        [500, 300, 56],
        [546, 240, 40],
      ],
      vanishes: true,
    },
  ],
  stations: [
    {
      at: [30, 356, 0],
      to: 404,
      name: "THE CATALOG",
      note: "nothing gets lost",
      right: true,
    },
    { at: [150, 254, 62], to: 96, name: "LOGIN", note: "short, never stored" },
    { at: [224, 346, 10], to: 480, name: "LIMIT", note: "for all services" },
    {
      at: [298, 254, 62],
      to: 120,
      name: "KIND",
      note: "by itself or by hand",
      right: true,
    },
    { at: [372, 346, 10], to: 520, name: "CHECK", note: "tested before" },
    {
      at: [580, 150, 90],
      to: 130,
      name: "THE BUILDING SITE",
      note: "one at a time",
      right: true,
    },
  ],
  refusals: {
    title: "Why something waits",
    hint: "Choose a reason. The portal shows the same sentence under the name of the service.",
    all: reasons,
  },
  draw: (k) => {
    const { on, block, ground, text } = k;
    const passed = (gate: number) => {
      const closed = reasons.findIndex(({ mark }) => mark === k.denied);
      return closed >= 0 ? gate < closed : k.step >= gate + 2;
    };
    return (
      <>
        {ground([0, 230, 120, 370], { text: "WAITING", side: "x" }, on(1))}
        {ground(
          [430, 90, 660, 370],
          { text: "YOUR AWS ACCOUNT", side: "y", from: 30 },
          on(6),
        )}
        {k.street([120, 262, 430, 338])}
        {k.way(on(2, 3, 4, 5), [110, 300], [420, 300])}

        {k.cylinder([60, 300, 34, 18], on(1))}

        {gates.map((x, gate) => (
          <g
            key={x}
            className={
              "gate " +
              (on(gate + 2) || (reasons[gate].mark === k.denied && "no") || "")
            }
          >
            {block([x - 5, 250, x + 5, 260, 62])}
            {k.barrier([x, 262], "y", passed(gate))}
            {block([x - 5, 340, x + 5, 350, 62])}
            {block([x - 5, 250, x + 5, 350, 72, 62])}
          </g>
        ))}

        {k.house([446, 100, 490, 144, 34])}
        {k.crane(626, 120, on(6))}
        {k.tower(6, [536, 140, 606, 210], 3, 28, 1.7)}
        {text(k.since(6) ? "BUILT" : "PLANNED", [544, 210, 66], "left")}
        {k.denied === "E" && (
          <g className="no">{block([454, 230, 504, 280, 44])}</g>
        )}
        {k.house([580, 290, 630, 340, 36])}
      </>
    );
  },
};
