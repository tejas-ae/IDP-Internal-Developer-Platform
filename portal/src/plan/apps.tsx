import type { Scene } from "./scene";

/** A push goes online next to the version that runs, or it goes back. */
export const apps: Scene = {
  no: "D-501",
  title: "FROM PUSH TO VISITOR",
  name: "A new version of your app",
  summary:
    "On the left, a closed hall at GitHub without a door to the cloud, where a new version is built and started once as a test. On the right, two houses next to each other in your AWS account: the version that runs and the new one. Visitors come from the street to the load balancer, which leads them to the old house first and to the new one when it is healthy. If it is not, they never notice.",
  site: {
    outline: [
      [0, 520, -9],
      [0, 330, 60],
      [340, -20, 60],
      [660, -20, 60],
      [660, 340],
      [210, 520, -9],
    ],
    scale: 0.98,
    flat: 0.75,
    middle: 303,
  },
  steps: [
    {
      title: "You push",
      text: "To the branch that you have named. The platform looks at it once a minute, so nothing gets lost.",
      says: "git push",
      look: [90, 440],
      track: [
        [34, 490, 20],
        [60, 480, 50],
        [104, 430, 74],
      ],
      vanishes: true,
    },
    {
      title: "It is tried out",
      text: "In a hall without a door to the cloud. If it does not answer, you read why, and nothing has changed.",
      says: "GET / 200",
      look: [100, 420],
    },
    {
      title: "It starts next door",
      text: "Exactly the tested image. The old version goes on answering until the new one is healthy.",
      says: "healthy for 10 seconds",
      look: [470, 130],
      track: [
        [190, 420, 40],
        [290, 420, 60],
        [290, 150, 60],
        [500, 150, 60],
        [540, 150, 40],
      ],
      load: "box",
      vanishes: true,
    },
    {
      title: "The visitors move over",
      text: "The load balancer leads them to the new house. The old one finishes what it has begun.",
      says: "1,309 of 1,309 answered",
      look: [480, 220],
    },
    {
      title: "It is checked from outside",
      text: "The right image has to run, and the public address has to answer. Then it counts as online.",
      says: "released",
      look: [460, 240],
    },
    {
      title: "Or it goes back",
      text: "Not healthy after two minutes? The last good version stays, without a build, 34 seconds later.",
      says: "taken back",
      look: [470, 150],
    },
  ],
  stations: [
    { at: [34, 500, 10], to: 506, name: "YOU", note: "one push", right: true },
    {
      at: [110, 390, 72],
      to: 118,
      name: "A CLOSED HALL",
      note: "no way to the cloud",
    },
    {
      at: [560, 124, 66],
      to: 90,
      name: "THE NEW VERSION",
      note: "started next to the old one",
      right: true,
    },
    {
      at: [470, 232, 34],
      to: 520,
      name: "THE LOAD BALANCER",
      note: "one address for both",
    },
    {
      at: [380, 322, 10],
      to: 470,
      name: "A CHECK FROM OUTSIDE",
      note: "like a visitor",
    },
    {
      at: [420, 124, 66],
      to: 62,
      name: "THE OLD VERSION",
      note: "goes last, or stays",
    },
  ],
  draw: (k) => {
    const { on, block, ground, text } = k;
    const { step } = k;
    // The old house stands until the visitors have moved, and again when the new one was not good enough.
    const old = step < 5 || step === 6;
    const fresh = step >= 3 && step < 6;
    const toNew = step === 4 || step === 5;
    return (
      <>
        {ground([0, 330, 210, 520], { text: "GITHUB", side: "x" }, on(1, 2))}
        {ground(
          [340, -20, 660, 270],
          { text: "YOUR AWS ACCOUNT", side: "y", from: 10 },
          on(3, 4),
        )}
        {k.street([300, 290, 660, 334])}
        {k.way(on(3), [196, 420], [290, 420], [290, 150], [336, 150])}

        {/* A hall without a door to the right */}
        {block([56, 346, 164, 446, 72], "hall", on(2))}
        {text("BUILD", [64, 446, 52], "left", "bright")}
        {text(step >= 2 ? "AND TRY" : "", [64, 446, 38], "left", "bright")}
        {k.panel("left", [128, 150, 0, 34, 446])}
        {k.person(34, 500, on(1))}

        {/* Two houses, and the balancer in front of them */}
        <g className={"group " + (on(6) || "")}>
          {old
            ? k.house([384, 90, 454, 160, 58])
            : block([384, 90, 454, 160, 58], "planned")}
          {text("VERSION 1", [388, 160, 48], "left")}
        </g>
        <g style={k.delay(3, 2)}>
          {fresh ? (
            <g className="rising built">
              {k.house([524, 90, 594, 160, 58], on(3, 4, 5))}
            </g>
          ) : (
            block([524, 90, 594, 160, 58], "planned")
          )}
          {text(
            step === 6 ? "NOT HEALTHY" : "VERSION 2",
            [527, 160, 48],
            "left",
            step === 6 && "bad",
          )}
        </g>
        {k.way(on(6), [470, 226], [419, 226], [419, 168])}
        {k.way(toNew && on(4, 5), [492, 226], [559, 226], [559, 168])}
        {block([440, 220, 524, 238, 30], "machine", on(4))}
        {text("BALANCER", [446, 238, 12], "left")}

        {/* The street */}
        {k.level(380, 312, on(5))}
        {k.sight(on(5), [398, 306, 60], [456, 240, 24])}
        {k.way(on(4), [600, 312], [482, 312], [482, 246])}
        {k.person(604, 312)}
        {k.person(630, 318)}
      </>
    );
  },
};
