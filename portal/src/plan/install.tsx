import type { Scene } from "./scene";

/** From an empty account to a running platform. What is not there yet has dashed lines. */
export const install: Scene = {
  no: "D-201",
  title: "FROM EMPTY TO RUNNING",
  name: "The platform is built",
  summary:
    "An empty piece of ground in your AWS account next to your server. Step by step the parts appear: a vault for the state, the foundation with the cluster, its rules and storage, the gate for GitHub, Argo CD with the road to the public, and at last the first service with a second release.",
  site: {
    outline: [
      [0, 500, -9],
      [0, 330, 24],
      [230, -30, 40],
      [640, -30, 60],
      [660, 330],
      [170, 500, -9],
    ],
    scale: 1,
    flat: 0.76,
    middle: 300,
  },
  steps: [
    {
      title: "Your server",
      text: "The catalog and the sign-in start in containers. Everything else is done from here.",
      says: "make setup",
      look: [90, 420],
    },
    {
      title: "A vault for the state",
      text: "One private bucket. It remembers what Terraform has made, with every earlier version.",
      says: "make cloud-plan",
      look: [250, 60],
    },
    {
      title: "Network and cluster",
      text: "The foundation. It is the slowest part, about 13 minutes.",
      says: "make foundation-plan",
      look: [440, 130],
    },
    {
      title: "Rules, names, storage",
      text: "Traffic is closed by default. Pods find each other, and their disks are encrypted.",
      says: "make system-addons-plan",
      look: [420, 100],
    },
    {
      title: "A gate for GitHub",
      text: "It gets no key. It shows its papers for each run, and only your main branch may pass.",
      says: "make aws-release-images",
      look: [280, 200],
    },
    {
      title: "Argo CD and the road",
      text: "Argo CD starts what Git says. The road leads from the public to the services.",
      says: "make aws-gitops-install",
      look: [470, 220],
    },
    {
      title: "The first service",
      text: "From the accepted request to the checked address, in 5 minutes and 54 seconds.",
      says: "aws_release_check.py create",
      look: [500, 200],
    },
    {
      title: "A second release",
      text: "The same service with new code, 70 seconds later. Now the platform is ready for others.",
      says: "aws_release_check.py release",
      look: [500, 200],
      track: [
        [250, 200, 40],
        [380, 200, 60],
        [500, 200, 70],
      ],
      load: "box",
      vanishes: true,
    },
  ],
  stations: [
    {
      at: [80, 420, 30],
      to: 150,
      name: "YOUR SERVER",
      note: "catalog and sign-in",
    },
    {
      at: [262, 14, 34],
      to: 70,
      name: "THE STATE",
      note: "every version is kept",
    },
    {
      at: [470, 20, 10],
      to: 60,
      name: "THE CLUSTER",
      note: "about 13 minutes",
    },
    {
      at: [600, 70, 40],
      to: 120,
      name: "RULES AND STORAGE",
      note: "closed by default",
      right: true,
    },
    {
      at: [234, 214, 20],
      to: 520,
      name: "THE GATE",
      note: "no stored key",
      right: false,
    },
    {
      at: [356, 76, 84],
      to: 104,
      name: "ARGO CD",
      note: "and the road",
      right: true,
    },
    {
      at: [500, 236, 20],
      to: 516,
      name: "THE FIRST SERVICE",
      note: "5 min 54 s",
    },
    null,
  ],
  draw: (k) => {
    const { on, block, ground, wall, text } = k;
    const there = k.since(1);
    return (
      <>
        {ground([0, 330, 170, 500], { text: "YOUR SERVER", side: "x" }, on(1))}
        {ground(
          [230, -30, 640, 280],
          { text: "YOUR AWS ACCOUNT", side: "y", from: 10 },
          on(2),
        )}
        {k.made(6, [230, 296, 660, 330, 0, -4], 0.8, "road")}

        {/* Your server */}
        {wall(0, 330, 8, 500)}
        {wall(8, 330, 170, 338)}
        {there && k.cylinder([50, 382, 26, 40], on(1))}
        {k.desk([60, 424], ["READY"], on(1))}
        {block([112, 356, 148, 392, 36], "machine", on(1))}
        {wall(162, 338, 170, 500)}
        {wall(0, 492, 162, 500)}

        {/* The account */}
        {k.made(2, [246, -12, 288, 36, 34], 0.4)}
        {text("STATE", [250, 36, 14], "left")}
        {k.made(3, [320, -14, 622, 264, 12], 0.4, "slab")}
        {k.made(4, [560, 0, 606, 40, 44, 12], 0.4)}
        {k.made(4, [560, 52, 606, 92, 32, 12], 0.9)}
        {k.made(6, [340, 60, 372, 92, 84, 12], 0.4)}
        {text("ARGO", [343, 92, 66], "left")}
        {k.made(3, [400, 6, 520, 60, 30, 12], 1.2)}
        {text("MACHINES", [408, 60, 18], "left")}
        {k.made(5, [226, 150, 234, 190, 46], 0.4)}
        {k.made(5, [226, 210, 234, 250, 46], 0.8)}
        {k.barrier([230, 196], "y", !k.since(5) || k.step >= 7)}
        {k.made(7, [452, 146, 540, 234, 17, 12], 0.4)}
        {k.since(7) ? (
          <g className="rising built" style={k.delay(7, 1.4)}>
            {k.house([466, 158, 528, 220, 62], on(7, 8))}
          </g>
        ) : (
          block([466, 158, 528, 220, 62, 17], "planned")
        )}
        {text(
          k.step === 8 ? "VERSION 2" : k.since(7) ? "VERSION 1" : "PLANNED",
          [469, 220, 52],
          "left",
        )}
        {k.made(6, [480, 246, 520, 254, 36, 12], 1.2)}
        {k.since(6) && k.person(560, 312)}
        {k.since(7) && k.way(on(7, 8), [540, 312], [500, 312], [500, 260])}
      </>
    );
  },
};
