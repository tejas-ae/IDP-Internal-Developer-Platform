import type { Refusal, Scene } from "./scene";

/** What the agent sees on its screen while the story goes on. */
const answers = [
  "SIGNED IN",
  "ASKED",
  "WAITS",
  "CONFIRMED",
  "NOT PROVEN",
  "PROVEN",
];

/** What an agent cannot do: the way from its desk to the place that stops it, and what its screen says then. */
const refusals: Refusal[] = [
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

/** How a coding agent puts an app online. Every rule is a wall, a door or a counter. */
export const agents: Scene = {
  no: "A-601",
  title: "A DOOR FOR AGENTS",
  name: "An agent puts your app online",
  summary:
    "A building with cut walls. A coding agent sits outside and has one door, to a counter. Its proposal goes over the counter to your desk. Only your yes opens the workshop, which builds the service in your AWS account. A separate check looks at the result and gives the answer back to the agent.",
  site: {
    outline: [
      [0, 0, 24],
      [600, 0],
      [600, 200, -9],
      [400, 400, -9],
      [200, 600, -9],
      [0, 600],
    ],
    scale: 1,
    flat: 0.78,
    middle: 294.5,
  },
  steps: [
    {
      title: "It has its own door",
      text: "It connects through MCP, an open protocol, with a sign-in of its own. You allow it in your browser.",
      says: "platform-agent",
      look: [110, 450],
      track: [[110, 512, 20]],
    },
    {
      title: "It asks",
      text: "A new service, a release, a database for your app. It says why, and nothing starts.",
      says: "propose_service",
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
      text: "Line by line what would happen, what it costs, and the code that would go online.",
      says: "state: open",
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
      text: "In the portal, with one click. Your yes counts for exactly what you have read.",
      says: "state: confirmed",
      look: [300, 260],
      track: [[300, 294, 22]],
      load: "yes",
    },
    {
      title: "The platform builds",
      text: "The same way as for every other request, and only what you have confirmed.",
      says: "proven: false",
      look: [420, 90],
      track: [
        [300, 294, 22],
        [300, 262, 60],
        [300, 100, 60],
        [440, 100, 60],
        [476, 100, 40],
      ],
      load: "yes",
      vanishes: true,
    },
    {
      title: "It learns the truth",
      text: "It may call something done only after a separate check has said so.",
      says: "proven: true",
      look: [110, 295],
      track: [
        [84, 124, 50],
        [84, 480, 50],
        [96, 512, 20],
      ],
      load: "proof",
      waits: 0.9,
    },
  ],
  stations: [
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
  ],
  refusals: {
    title: "What it cannot do",
    hint: "Choose one and see where it ends.",
    all: refusals,
  },
  draw: (k) => {
    const { on, block, wall, room, ground, text, way, leaf, swing } = k;
    // The yes opens the door to the workshop. Without it, everything in the yard is only planned.
    const built = k.since(5);
    const off = k.denied === "E";
    const denied = refusals.find(({ mark }) => mark === k.denied);
    return (
      <>
        {/* The ground: three places that belong to somebody. */}
        {ground(
          [0, 424, 200, 600],
          { text: "YOUR CODING AGENT", side: "x" },
          on(1),
        )}
        {block([88, 400, 132, 424, 0, -9], "slab", on(1))}
        {ground([0, 0, 400, 400], {
          text: "YOUR SERVER",
          side: "x",
          from: 214,
        })}
        {block([400, 76, 424, 124, 0, -9], "slab", on(5))}
        {ground(
          [424, 0, 600, 200],
          { text: "YOUR AWS ACCOUNT", side: "y", from: 10 },
          on(5),
        )}
        {room([8, 204, 196, 392], on(2))}
        {room([204, 204, 392, 392], on(3, 4))}
        {room([204, 8, 392, 196], on(5))}
        {room([8, 8, 196, 196], on(6))}

        {/* The way of a proposal, and the way of the answer. */}
        {way(on(1, 2), [110, 478], [110, 308])}
        {way(on(3), [164, 290], [258, 290])}
        {way(on(5), [300, 258], [300, 100], [464, 100])}
        {way(on(6), [84, 124], [84, 272])}
        {way(on(6), [84, 306], [84, 478])}
        {swing([88, 396], 44, 270)}
        {swing([322, 200], 44, 180)}

        {/* The rooms, from the back to the front. */}
        {wall(0, 0, 8, 400)}
        {wall(8, 0, 400, 8)}
        {k.level(110, 100, on(6))}
        {wall(8, 196, 66, 204)}
        {block([66, 196, 104, 204, 10], "sill")}
        {wall(104, 196, 204, 204)}
        {wall(196, 8, 204, 196)}
        {block([218, 22, 258, 62, 40], "machine", on(5))}
        {block([276, 22, 324, 62, 56], "machine", on(5))}
        {block([342, 22, 382, 62, 32], "machine", on(5))}
        {block([12, 212, 28, 264, 42], "empty", k.denied === "D" && "no")}
        {block([60, 276, 160, 304, 22], "desk", on(2))}
        {wall(204, 196, 278, 204)}
        {leaf(
          [322, 200],
          built ? [322, 156] : [278, 200],
          built ? "open" : "shut",
        )}
        {wall(322, 196, 400, 204)}
        {wall(196, 204, 204, 268)}
        {block([196, 268, 204, 312, 14], "sill")}
        {wall(196, 312, 204, 392)}
        {wall(0, 392, 88, 400)}
        {leaf(
          [88, 396],
          off ? [132, 396] : [88, 352],
          off ? "shut" : "open",
          off && "no",
        )}
        {wall(132, 392, 278, 400)}
        {wall(392, 8, 400, 76)}
        {wall(392, 124, 400, 392)}
        {k.desk([256, 264], ["PORTAL"], on(3, 4))}
        <g className={"switch" + (off ? " no" : "")}>
          {block([356, 226, 376, 246, 30])}
          {k.lines([k.line([366, 236, 30], [off ? 378 : 354, 236, 46])])}
        </g>
        {k.person(300, 352, on(3, 4))}
        {block([278, 394, 322, 398, 22], "shut", k.denied === "C" && "no")}
        {wall(322, 392, 400, 400)}
        {k.desk(
          [66, 486],
          [
            <>
              &gt;<tspan className="cursor">_</tspan>
            </>,
            denied?.says ?? answers[k.step - 1],
          ],
          "terminal",
          on(1, 2, 6),
          denied && "no",
        )}

        {/* The yard: what runs already, and what is only planned until it is built. */}
        {block([562, 18, 590, 46, 44], "service")}
        {k.crane(560, 50, on(5))}
        {k.tower(5, [470, 70, 540, 140], 3, 28, 1.9, on(6))}
        {text("MY-APP", [479, 140, 66], "left")}
        {text(
          !built ? "PLANNED" : k.step === 5 ? "BUILT" : "CHECKED",
          [540, 130, 66],
          "right",
        )}
        {block([568, 158, 592, 182, 18], "service")}
        <path
          className={"fence" + (k.denied === "B" ? " no" : "")}
          d={
            k.line([424, 200, 14], [600, 200, 14], [600, 0, 14]) +
            [424, 468, 512, 556, 600]
              .map((x) => k.line([x, 200], [x, 200, 18]))
              .join("") +
            [150, 100, 50, 0]
              .map((y) => k.line([600, y], [600, y, 18]))
              .join("")
          }
        />
        {k.sight(on(6), [128, 100, 61], [470, 105, 84])}
      </>
    );
  },
};
