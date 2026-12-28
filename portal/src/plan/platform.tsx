import type { Scene } from "./scene";

/** The way of a request through the whole platform: three places, and the street in front of them. */
export const platform: Scene = {
  no: "D-101",
  title: "THE WHOLE PLATFORM",
  name: "The way of a request",
  summary:
    "Three pieces of ground. On your server, a request is saved in the catalog and taken by a program. In your AWS account, Terraform prepares the ground for the service. GitHub builds the image and keeps the branch that says what runs, and Argo CD starts exactly that. From the street in front, a separate check asks the public address, and its answer goes back into the catalog.",
  site: {
    outline: [
      [0, 550, -9],
      [0, 330, 24],
      [120, 70, 60],
      [640, -20, 70],
      [660, 330],
      [220, 550, -9],
    ],
    scale: 1,
    flat: 0.74,
    middle: 305,
  },
  steps: [
    {
      title: "You ask",
      text: "In the portal, on the command line, or through an agent. Your team decides what you may ask for.",
      look: [90, 470],
      track: [[64, 486, 20]],
    },
    {
      title: "It is saved",
      text: "The request and its order go into the catalog together. From here on it cannot get lost.",
      look: [90, 430],
      track: [
        [64, 486, 20],
        [64, 470, 62],
        [60, 385, 62],
        [60, 385, 46],
      ],
    },
    {
      title: "The program takes it",
      text: "One request after the other. A workflow remembers every step, also after a crash.",
      look: [140, 420],
      track: [
        [60, 385, 46],
        [70, 398, 70],
        [168, 398, 70],
        [168, 398, 52],
      ],
    },
    {
      title: "Terraform prepares",
      text: "Only what the checked plan lists: a repository, roles and the load balancer of this one service.",
      look: [500, 170],
      track: [
        [168, 398, 52],
        [230, 398, 60],
        [310, 398, 60],
        [310, 160, 60],
        [530, 160, 40],
      ],
      vanishes: true,
    },
    {
      title: "GitHub builds",
      text: "It tests the image and pushes it. No AWS key is stored there, each run signs in for itself.",
      look: [300, 60],
      track: [
        [165, 115, 58],
        [200, 115, 60],
        [340, 115, 60],
        [340, 24, 60],
        [418, 24, 38],
      ],
      load: "box",
    },
    {
      title: "Git says what runs",
      text: "The exact image goes into a branch. Argo CD reads it and starts this one, and nothing else.",
      look: [470, 100],
      track: [
        [235, 180, 26],
        [250, 180, 60],
        [360, 180, 60],
        [360, 32, 76],
        [495, 32, 74],
      ],
      vanishes: true,
    },
    {
      title: "Somebody else checks",
      text: "A separate check asks the public address. Only the right answer finishes the request.",
      look: [380, 290],
      track: [
        [440, 314, 40],
        [64, 314, 60],
        [60, 385, 60],
        [60, 385, 46],
      ],
      load: "proof",
      waits: 0.9,
    },
  ],
  stations: [
    {
      at: [40, 500, 10],
      to: 512,
      name: "YOU",
      note: "portal, command line or agent",
      right: true,
    },
    {
      at: [52, 378, 44],
      to: 118,
      name: "THE CATALOG",
      note: "every request, saved first",
    },
    {
      at: [178, 412, 30],
      to: 466,
      name: "THE PROGRAM",
      note: "one after the other",
      right: true,
    },
    {
      at: [590, 178, 10],
      to: 512,
      name: "TERRAFORM",
      note: "only the checked plan",
      right: true,
    },
    {
      at: [165, 115, 56],
      to: 56,
      name: "GITHUB BUILDS",
      note: "and tests the image",
    },
    {
      at: [495, 31, 72],
      to: 92,
      name: "ARGO CD",
      note: "starts what Git says",
      right: true,
    },
    {
      at: [470, 312, 10],
      to: 518,
      name: "A SEPARATE CHECK",
      note: "asks the public address",
    },
  ],
  draw: (k) => {
    const { on, block, ground, room, wall, way, text } = k;
    return (
      <>
        {ground([120, 70, 280, 230], { text: "GITHUB", side: "x" }, on(5, 6))}
        {ground([0, 330, 220, 550], { text: "YOUR SERVER", side: "x" })}
        {ground(
          [380, -20, 640, 240],
          { text: "YOUR AWS ACCOUNT", side: "y", from: 10 },
          on(4),
        )}
        {k.street([330, 290, 660, 330])}
        {room([8, 338, 212, 542], on(1, 2, 3))}

        {way(on(2), [64, 452], [64, 424])}
        {way(on(3), [96, 398], [136, 398])}
        {way(on(4), [220, 398], [310, 398], [310, 160], [522, 160])}
        {way(on(5), [196, 115], [340, 115], [340, 24], [390, 24])}
        {way(on(6), [266, 180], [360, 180], [360, 32], [474, 32])}
        {way(on(7), [446, 310], [64, 310], [64, 344])}

        {/* GitHub: a machine that builds, and a shelf with the branch */}
        {block([140, 90, 190, 140, 56], "machine", on(5))}
        {text("BUILD", [146, 140, 34], "left")}
        {block([206, 150, 264, 210, 24], "desk", on(6))}
        {text("BRANCH", [210, 210, 9], "left")}

        {/* Your server */}
        {wall(0, 330, 8, 550)}
        {wall(8, 330, 46, 338)}
        {block([46, 330, 84, 338, 10], "sill")}
        {wall(84, 330, 220, 338)}
        {k.cylinder([60, 385, 30, 44], on(2, 7))}
        {block([140, 370, 196, 426, 50], "machine", on(3))}
        {text("WATCHES", [145, 426, 30], "left")}
        {k.desk([20, 456], ["PORTAL"], on(1))}
        {k.person(34, 528, on(1))}
        {wall(212, 338, 220, 376)}
        {block([212, 376, 220, 420, 10], "sill")}
        {wall(212, 420, 220, 550)}
        {wall(0, 542, 212, 550)}

        {/* Your AWS account */}
        {block([396, -4, 440, 52, 36], "machine", on(5))}
        {text("IMAGES", [399, 52, 18], "left")}
        {block([460, 0, 628, 228, 8], "slab")}
        {block([480, 16, 510, 46, 72], "machine", on(6))}
        {k.house([560, 20, 606, 66, 34])}
        {k.house([472, 80, 512, 120, 30])}
        {k.made(4, [528, 128, 612, 212, 13], 2.4)}
        {k.made(4, [552, 216, 592, 224, 30], 2.8, on(7))}
        {k.since(6) ? (
          <g className="rising built" style={k.delay(6, 2)}>
            {k.house([542, 138, 600, 196, 56], on(6, 7))}
          </g>
        ) : (
          block([542, 138, 600, 196, 56, 13], "planned")
        )}
        {text(k.since(6) ? "MY-APP" : "PLANNED", [546, 196, 46], "left")}

        {/* The street: whoever wants something from the service comes this way. */}
        {k.level(470, 310, on(7))}
        {k.sight(on(7), [488, 306, 60], [560, 226, 26])}
        {k.person(604, 312)}
        {k.person(632, 318)}
      </>
    );
  },
};
