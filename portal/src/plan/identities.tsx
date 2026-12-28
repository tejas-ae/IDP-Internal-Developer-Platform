import type { Refusal, Scene } from "./scene";

const doors = [
  { who: "TEAM", room: "API" },
  { who: "TERRAFORM", room: "SERVICE" },
  { who: "GITHUB", room: "SHELF" },
  { who: "BRANCH", room: "BRANCH" },
  { who: "ARGO CD", room: "SPACE" },
  { who: "CHECK", room: "CLUSTER" },
];
const WIDE = 98;
const closed: Refusal[] = [
  {
    mark: "A",
    what: "Steal the key from GitHub",
    answer: "There is none, each run signs in for itself",
    way: [
      [245, 330],
      [245, 300],
    ],
    tag: [200, 300, 34],
  },
  {
    mark: "B",
    what: "Use a key for another service",
    answer: "Each role names one service",
    way: [
      [147, 330],
      [147, 284],
      [245, 284],
      [245, 262],
    ],
    tag: [262, 246, 60],
  },
  {
    mark: "C",
    what: "Bring foreign code into the cloud",
    answer: "Its build has no identity at all",
    way: [
      [343, 380],
      [343, 340],
      [300, 340],
      [300, 262],
    ],
    tag: [300, 246, 60],
  },
  {
    mark: "D",
    what: "Check its own work",
    answer: "The check is somebody else",
    way: [
      [441, 330],
      [441, 290],
      [539, 290],
      [539, 262],
    ],
    tag: [556, 246, 60],
  },
];

/** Six identities, six doors. None of them opens a second one. */
export const identities: Scene = {
  no: "D-901",
  title: "EVERY KEY OPENS ONE DOOR",
  name: "Who may do what",
  summary:
    "A long building with six rooms and six doors, and in front of each door somebody with one key. Your team reaches the API, the Terraform job reaches one service, a GitHub run one shelf of images, the publisher one branch, Argo CD one space in the cluster, and the check may look and change nothing. There is no door between the rooms.",
  site: {
    outline: [
      [0, 380, -9],
      [0, 90, 60],
      [600, 90, 60],
      [600, 380, -9],
    ],
    scale: 0.98,
    flat: 0.8,
    middle: 303,
  },
  steps: [
    {
      title: "Your team",
      text: "Signs in with Keycloak. The API looks into the catalog: which team, and may it read or write?",
      says: "platform:write",
      look: [60, 240],
    },
    {
      title: "Terraform",
      text: "A job in the cluster with a role of its own. It reaches the state and the resources of one service.",
      says: "EKS Pod Identity",
      look: [150, 240],
    },
    {
      title: "GitHub",
      text: "Each run shows who it is. AWS trusts only your main branch, for one repository of images.",
      says: "OIDC, no key",
      look: [250, 240],
    },
    {
      title: "The branch",
      text: "Writes the wanted version, and only on top of the commit that it has read before.",
      says: "expected parent",
      look: [340, 240],
    },
    {
      title: "Argo CD",
      text: "Reads one branch and starts what stands there, in one space of the cluster.",
      says: "read only on Git",
      look: [440, 240],
    },
    {
      title: "The check",
      text: "Looks at the cluster and asks the public address. It changes nothing, and it never checks its own work.",
      says: "reads only",
      look: [540, 240],
    },
  ],
  stations: [
    {
      at: [52, 330, 40],
      to: 116,
      name: "YOUR TEAM",
      note: "asks, nothing more",
    },
    { at: [150, 330, 20], to: 440, name: "TERRAFORM", note: "one service" },
    {
      at: [246, 140, 40],
      to: 86,
      name: "GITHUB",
      note: "one shelf of images",
      right: true,
    },
    { at: [344, 330, 20], to: 490, name: "THE PUBLISHER", note: "one branch" },
    {
      at: [444, 140, 66],
      to: 104,
      name: "ARGO CD",
      note: "one space in the cluster",
      right: true,
    },
    { at: [542, 330, 10], to: 528, name: "THE CHECK", note: "may only look" },
  ],
  refusals: {
    title: "What is closed",
    hint: "Choose one and see where it ends.",
    all: closed,
  },
  draw: (k) => {
    const { on, block, ground, wall, text } = k;
    return (
      <>
        {ground([0, 90, 6 * WIDE + 8, 260])}
        {wall(0, 90, 6 * WIDE + 8, 98)}
        {doors.map(({ room }, i) => {
          const x = WIDE * i;
          const lit = on(i + 1);
          return (
            <g key={room}>
              {k.room([x + 8, 98, x + WIDE, 252], lit)}
              {wall(x, 98, x + 8, 252)}
              {i === 0 && block([x + 28, 122, x + 80, 158, 34], "machine", lit)}
              {i === 1 && k.house([x + 30, 120, x + 78, 168, 38], lit)}
              {i === 2 &&
                [0, 1].map((n) => (
                  <g key={n}>
                    {block(
                      [x + 26, 118 + 30 * n, x + 82, 136 + 30 * n, 40 - 12 * n],
                      "machine",
                      lit,
                    )}
                  </g>
                ))}
              {i === 3 && k.cylinder([x + 54, 144, 20, 26], lit)}
              {i === 4 && block([x + 38, 124, x + 68, 154, 66], "machine", lit)}
              {i === 5 && k.level(x + 52, 150, lit)}
              {text(room, [x + 16, 194], "x", lit && "bright")}
            </g>
          );
        })}
        {wall(6 * WIDE, 98, 6 * WIDE + 8, 252)}
        {doors.map(({ room }, i) => {
          const x = WIDE * i;
          const open = !k.denied && k.step === i + 1;
          return (
            <g key={room}>
              {wall(x, 252, x + 32, 260)}
              {k.leaf(
                [x + 72, 256],
                open ? [x + 72, 216] : [x + 32, 256],
                open ? "open on" : "shut",
              )}
              {wall(x + 72, 252, x + WIDE + (i === 5 ? 8 : 0), 260)}
            </g>
          );
        })}
        {doors.map(({ who }, i) => {
          const x = WIDE * i + 52;
          const lit = on(i + 1);
          return (
            <g key={who}>
              {k.way(lit, [x, 312], [x, 268])}
              {who === "TEAM" || who === "CHECK"
                ? k.person(x, 330, lit)
                : block([x - 16, 314, x + 16, 346, 34], "machine", lit)}
              {k.key([x + 24, 330, 30], lit)}
            </g>
          );
        })}
      </>
    );
  },
};
