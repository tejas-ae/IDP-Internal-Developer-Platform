import type { Scene } from "./scene";

/** Six reviewed kinds of services, each on a plot of its own. */
export const kinds: Scene = {
  no: "D-301",
  title: "SIX KINDS OF SERVICES",
  name: "What you can ask for",
  summary:
    "Six pieces of ground side by side. A web service is a house with a door to the street, your own app is a house made of the boxes that you bring. A virtual machine is a tower without a door to the street, a database is a stack of round stores, a bucket is an open store full of files, and a queue is a belt with messages and a second one for those that failed.",
  site: {
    outline: [
      [0, 470, -9],
      [0, 330, 60],
      [165, 165, 110],
      [330, 0, 60],
      [635, 0],
      [635, 140, -9],
      [305, 470, -9],
      [470, 305, -9],
    ],
    scale: 1.08,
    flat: 0.8,
    middle: 303,
  },
  steps: [
    {
      title: "Web service",
      text: "The example that comes with the platform, with a public address. About $24 a month for its load balancer.",
      says: "python-http",
      look: [70, 400],
    },
    {
      title: "Your own app",
      text: "Name a public repository with a Dockerfile. It is built and tried out before anything exists on AWS.",
      says: "own-app",
      look: [235, 400],
    },
    {
      title: "Virtual machine",
      text: "Private, without a key and without an open port. You choose size and disk. From about $13 a month.",
      says: "virtual-machine",
      look: [235, 235],
    },
    {
      title: "PostgreSQL",
      text: "Private and encrypted, with backups. AWS keeps the password. From about $14 a month.",
      says: "postgres-database",
      look: [400, 235],
    },
    {
      title: "Storage bucket",
      text: "Private files, with their earlier versions if you like. A few cents for each GB and month.",
      says: "storage-bucket",
      look: [400, 70],
    },
    {
      title: "Message queue",
      text: "Messages wait for their reader. What fails too often goes to a second queue. The first million a month is free.",
      says: "message-queue",
      look: [560, 70],
    },
  ],
  stations: [
    {
      at: [70, 392, 58],
      to: 150,
      name: "WEB SERVICE",
      note: "with a public address",
    },
    { at: [235, 420, 40], to: 520, name: "YOUR OWN APP", note: "from GitHub" },
    {
      at: [235, 225, 112],
      to: 76,
      name: "VIRTUAL MACHINE",
      note: "no key, no open port",
    },
    {
      at: [400, 260, 40],
      to: 520,
      name: "POSTGRESQL",
      note: "backups included",
    },
    {
      at: [400, 66, 40],
      to: 86,
      name: "STORAGE BUCKET",
      note: "private files",
    },
    {
      at: [580, 96, 20],
      to: 520,
      name: "MESSAGE QUEUE",
      note: "and one for failures",
      right: false,
    },
  ],
  draw: (k) => {
    const { on, block, ground, text, lines, line } = k;
    const file = (x: number, y: number, z: number) =>
      block([x, y, x + 16, y + 3, z + 22, z], "file");
    return (
      <>
        {ground([165, 165, 305, 305], undefined, on(3))}
        {ground([330, 0, 470, 140], undefined, on(5))}
        {ground([0, 330, 140, 470], undefined, on(1))}
        {ground([165, 330, 305, 470], undefined, on(2))}
        {ground([330, 165, 470, 305], undefined, on(4))}
        {ground([495, 0, 635, 140], undefined, on(6))}

        {/* 1: a house with a door to the street */}
        <g className={"group " + (on(1) || "")}>
          {k.house([34, 356, 106, 424, 58])}
          {text("PYTHON", [40, 424, 46], "left")}
          {block([44, 440, 96, 448, 26])}
        </g>

        {/* 3: a tower with slots, and a shell */}
        <g className={"group " + (on(3) || "")}>
          {block([204, 196, 264, 256, 112])}
          {lines(
            [20, 36, 52, 68].map((z) => line([210, 256, z], [258, 256, z])),
          )}
          {text(">_", [212, 256, 86], "left", "bright")}
        </g>

        {/* 5: an open store with files */}
        <g className={"group " + (on(5) || "")}>
          {block([356, 26, 444, 32, 44])}
          {block([356, 32, 362, 114, 44])}
          {[0, 1, 2, 3].map((i) => (
            <g key={i}>
              {file(368, 44 + 16 * i, 6)}
              {file(392, 44 + 16 * i, 10)}
              {file(416, 44 + 16 * i, 4)}
            </g>
          ))}
          {block([438, 32, 444, 114, 30])}
          {block([356, 108, 444, 114, 24])}
        </g>

        {/* 2: a house of the boxes that somebody brings */}
        <g className={"group " + (on(2) || "")}>
          {block([196, 356, 236, 396, 30])}
          {block([238, 356, 278, 396, 30])}
          {block([196, 398, 236, 438, 30])}
          {block([238, 398, 278, 438, 30])}
          {block([204, 364, 270, 430, 62, 30])}
          {text("YOUR", [208, 430, 50], "left", "bright")}
          {text("CODE", [208, 430, 38], "left", "bright")}
        </g>

        {/* 4: round stores */}
        <g className={"group " + (on(4) || "")}>
          {k.cylinder([400, 235, 42, 24])}
          {k.cylinder([400, 235, 42, 52, 28])}
          {k.cylinder([400, 235, 42, 80, 56])}
        </g>

        {/* 6: a belt with messages, and a second one for those that failed */}
        <g className={"group " + (on(6) || "")}>
          {block([510, 24, 622, 58, 16])}
          {[0, 1, 2, 3].map((i) => (
            <g key={i} className="message">
              {block([516 + 27 * i, 32, 532 + 27 * i, 50, 32, 16])}
            </g>
          ))}
          {block([562, 88, 622, 116, 12], "small")}
          {block([572, 95, 586, 110, 25, 12], "failed")}
        </g>
      </>
    );
  },
};
