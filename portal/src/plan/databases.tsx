import type { Refusal, Scene } from "./scene";

const closed: Refusal[] = [
  {
    mark: "A",
    what: "Read the data of another app",
    answer: "Its user may enter only its own room",
    way: [
      [470, 330],
      [470, 262],
      [330, 262],
      [330, 216],
    ],
    tag: [330, 200, 60],
  },
  {
    mark: "B",
    what: "Reach it from the internet",
    answer: "It has no public address",
    way: [
      [660, 420],
      [660, 120],
      [598, 120],
    ],
    tag: [590, 110, 60],
  },
  {
    mark: "C",
    what: "Connect without encryption",
    answer: "Refused",
    way: [
      [250, 330],
      [250, 262],
      [270, 262],
      [270, 216],
    ],
    tag: [246, 206, 60],
  },
  {
    mark: "D",
    what: "Delete it while an app uses it",
    answer: "The answer names the app",
    way: [
      [160, 100],
      [212, 100],
    ],
    tag: [222, 96, 46],
  },
];

/** One server with a room for each app, and one key for each room. */
export const databases: Scene = {
  no: "D-601",
  title: "A ROOM FOR EVERY APP",
  name: "An app gets its database",
  summary:
    "A PostgreSQL server as a building with three rooms. Two apps stand in front of it. Each has a way to a room of its own and one key, which lies in a small safe next to the app. No way leads from one room to another, and none from outside.",
  site: {
    outline: [
      [60, 420, -9],
      [60, 20],
      [220, 20, 60],
      [640, 20, 40],
      [680, 440, -9],
      [60, 440, -9],
    ],
    scale: 0.95,
    flat: 0.76,
    middle: 303,
  },
  steps: [
    {
      title: "You choose one",
      text: "In the portal, next to the name of your app. Several apps can share one server.",
      says: "Database: guestbook-db",
      look: [240, 370],
      track: [[250, 384, 60]],
    },
    {
      title: "A room of its own",
      text: "The platform makes a user and a database for this app. It cannot look into the others.",
      says: "CREATE ROLE app_…",
      look: [290, 160],
      track: [
        [250, 384, 60],
        [250, 262, 60],
        [290, 262, 60],
        [290, 130, 40],
      ],
      vanishes: true,
    },
    {
      title: "One safe for the key",
      text: "The password lies in one Secret in the cluster. Git, the catalog, the portal and the logs never see it.",
      says: "DATABASE_URL",
      look: [300, 330],
      track: [
        [290, 130, 40],
        [290, 262, 60],
        [318, 262, 60],
        [318, 366, 40],
      ],
      load: "proof",
      vanishes: true,
    },
    {
      title: "The app starts again",
      text: "The same version, next to the running one. Now it finds its database, 52 seconds after your click.",
      says: "sslmode=verify-full",
      look: [270, 260],
    },
    {
      title: "Everybody else stays out",
      text: "Another app has another room and another key. At most 20 connections each, so nobody takes them all.",
      says: "permission denied",
      look: [460, 260],
    },
    {
      title: "When it ends",
      text: "Its user is locked, and the data stays. Connect the app again, and it finds everything.",
      says: "--none",
      look: [290, 180],
    },
  ],
  stations: [
    {
      at: [250, 384, 50],
      to: 500,
      name: "YOUR APP",
      note: "chooses in the portal",
    },
    {
      at: [290, 110, 10],
      to: 90,
      name: "ITS ROOM",
      note: "one user, one database",
    },
    {
      at: [318, 372, 10],
      to: 536,
      name: "ONE SAFE",
      note: "a Secret in the cluster",
    },
    { at: [270, 236, 0], to: 132, name: "THE WAY", note: "encrypted, checked" },
    {
      at: [480, 384, 50],
      to: 547,
      name: "ANOTHER APP",
      note: "has a room of its own",
      right: true,
    },
    {
      at: [530, 80, 20],
      to: 78,
      name: "THE DATA STAYS",
      note: "until you delete the server",
      right: true,
    },
  ],
  refusals: {
    title: "What is closed",
    hint: "Choose one and see where it ends.",
    all: closed,
  },
  draw: (k) => {
    const { on, block, ground, wall, room, text } = k;
    const has = k.step >= 2 || !!k.denied;
    const uses = (k.step >= 4 && k.step < 6) || !!k.denied;
    return (
      <>
        {ground([140, 20, 640, 440], {
          text: "YOUR AWS ACCOUNT",
          side: "y",
          from: 60,
        })}
        {room([228, 48, 344, 192], on(2, 3, 4, 6))}
        {room([352, 48, 468, 192], on(5))}
        {k.way(on(4), [290, 324], [290, 262], [290, 206])}
        {k.way(on(5), [480, 330], [480, 262], [410, 262], [410, 206])}

        {/* The server: three rooms, and no door between them */}
        {wall(220, 40, 592, 48)}
        {wall(220, 48, 228, 200)}
        {has
          ? k.cylinder([286, 112, 26, 34], on(2, 6))
          : k.cylinder([286, 112, 26, 34], "planned")}
        {wall(344, 48, 352, 192)}
        {k.cylinder([410, 112, 26, 34], on(5))}
        {wall(468, 48, 476, 192)}
        {k.cylinder([534, 112, 26, 34], "planned")}
        {wall(584, 48, 592, 192)}
        {wall(228, 192, 270, 200)}
        {k.leaf(
          [310, 196],
          uses ? [310, 156] : [270, 196],
          uses ? "open" : "shut",
          k.step === 6 && "on",
        )}
        {wall(310, 192, 390, 200)}
        {k.leaf([430, 196], [430, 156], "open")}
        {wall(430, 192, 514, 200)}
        {k.leaf([554, 196], [514, 196], "shut")}
        {wall(554, 192, 592, 200)}
        {text("GUESTBOOK", [232, 214], "x")}
        {text("SHOP", [362, 214], "x")}
        {text("FREE", [486, 214], "x")}

        {/* The apps in front of it, and the safe */}
        <g className={"group " + (on(1, 4) || "")}>
          {k.house([216, 336, 284, 400, 50])}
          {text("GUESTBOOK", [219, 400, 40], "left")}
        </g>
        <g className={"group " + (on(3) || "")}>
          {block(
            [304, 356, 332, 384, 26],
            has && k.step < 3 && !k.denied ? "planned" : "",
          )}
          {text("KEY", [308, 384, 10], "left")}
        </g>
        <g className={"group " + (on(5) || "")}>
          {k.house([446, 336, 514, 400, 50])}
          {text("SHOP", [450, 400, 40], "left")}
        </g>
      </>
    );
  },
};
