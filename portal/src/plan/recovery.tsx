import type { Scene } from "./scene";

/** What happens when the answer of the cloud gets lost: look first, then go on. */
export const recovery: Scene = {
  no: "D-701",
  title: "A LOST ANSWER",
  name: "The program is killed halfway",
  summary:
    "On the left, an office with a journal on the desk. On the right, the building site in your AWS account, with a road between them. The order goes out and the house is built, but the answer never arrives, because the program was killed. A new one reads the journal, looks at the building site and finds the house. It writes that down and builds nothing twice.",
  site: {
    outline: [
      [0, 520, -9],
      [0, 330, 40],
      [360, 0, 60],
      [640, 0, 110],
      [640, 260, -9],
      [200, 520, -9],
    ],
    scale: 1.02,
    flat: 0.78,
    middle: 303,
  },
  steps: [
    {
      title: "Write it down first",
      text: "Before anything changes outside, the order goes into the journal, with a number of its own.",
      says: "intent recorded",
      look: [90, 430],
      track: [[64, 446, 20]],
    },
    {
      title: "Send the order",
      text: "Once. The cloud begins to build, and that can take minutes.",
      says: "terraform apply",
      look: [300, 330],
      track: [
        [150, 400, 50],
        [280, 400, 60],
        [280, 150, 60],
        [480, 150, 60],
      ],
      vanishes: true,
    },
    {
      title: "The answer gets lost",
      text: "The house stands. But the program was killed, or the line broke, and nobody has heard of it.",
      says: "no answer",
      look: [280, 280],
    },
    {
      title: "Look before you build",
      text: "A new program reads the journal and looks at what really exists. It does not trust its memory.",
      says: "read, compare",
      look: [230, 330],
    },
    {
      title: "Then go on",
      text: "Number and content match what was written down. The work goes on, and nothing was done twice.",
      says: "recovered after 15.8 s",
      look: [150, 420],
      track: [
        [470, 176, 50],
        [280, 176, 60],
        [280, 424, 60],
        [150, 424, 60],
        [70, 446, 20],
      ],
      load: "proof",
    },
    {
      title: "Unclear means stop",
      text: "If it cannot tell what happened, it changes nothing more, says why, and calls a person.",
      says: "needs reconciliation",
      look: [110, 480],
    },
  ],
  stations: [
    {
      at: [54, 440, 20],
      to: 120,
      name: "THE JOURNAL",
      note: "before every step",
    },
    { at: [280, 330, 0], to: 90, name: "THE ORDER", note: "sent once" },
    {
      at: [280, 214, 0],
      to: 500,
      name: "THE LINE BREAKS",
      note: "the house stands anyway",
      right: true,
    },
    {
      at: [160, 382, 52],
      to: 164,
      name: "A NEW PROGRAM",
      note: "reads first",
      right: true,
    },
    {
      at: [500, 180, 80],
      to: 96,
      name: "WHAT REALLY EXISTS",
      note: "it counts, not the memory",
      right: true,
    },
    {
      at: [172, 494, 10],
      to: 526,
      name: "A PERSON",
      note: "decides what is unclear",
      right: true,
    },
  ],
  draw: (k) => {
    const { on, block, ground, wall, room, text } = k;
    const { step } = k;
    const broken = step === 3;
    return (
      <>
        {ground(
          [360, 0, 640, 260],
          { text: "YOUR AWS ACCOUNT", side: "y", from: 10 },
          on(2, 5),
        )}
        {ground([0, 330, 200, 520], { text: "YOUR SERVER", side: "x" })}
        {room([8, 338, 192, 512], on(1, 4, 5))}

        {/* The way of the order, and of the answer */}
        {k.way(on(2), [200, 400], [280, 400], [280, 150], [470, 150])}
        {step === 3 ? (
          <g className="no">
            {k.lines([k.line([470, 176], [300, 176], [300, 214])])}
            {k.lines([k.line([300, 268], [300, 424], [206, 424])], "faded")}
            {k.cross([300, 222])}
          </g>
        ) : (
          k.way(on(5), [470, 176], [300, 176], [300, 424], [206, 424])
        )}

        {/* The office */}
        {wall(0, 330, 8, 520)}
        {wall(8, 330, 200, 338)}
        {k.desk([18, 420], [step >= 5 ? "DONE" : "JOURNAL"], on(1, 5))}
        <g className={broken ? "no" : ""}>
          {broken
            ? block([136, 358, 180, 402, 52], "planned")
            : block([136, 358, 180, 402, 52], "machine", on(2, 4))}
          {text(
            broken ? "KILLED" : step >= 4 ? "AGAIN" : "PROGRAM",
            [139, 402, 32],
            "left",
            broken && "bad",
          )}
        </g>
        {wall(192, 338, 200, 386)}
        {block([192, 386, 200, 440, 10], "sill")}
        {wall(192, 440, 200, 520)}
        {k.person(160, 490, on(6))}
        {wall(0, 512, 192, 520)}

        {/* The building site */}
        {k.house([400, 24, 446, 70, 34])}
        {k.crane(606, 100, on(2))}
        {k.tower(2, [482, 120, 552, 190], 3, 28, 2, on(5))}
        {text(k.since(2) ? "MY-APP" : "PLANNED", [490, 190, 66], "left")}
        {k.sight(on(4), [184, 376, 50], [482, 150, 80])}
      </>
    );
  },
};
