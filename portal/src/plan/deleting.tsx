import type { Scene } from "./scene";

/** A service goes in a fixed order, and at last a search finds nothing of it. */
export const deleting: Scene = {
  no: "D-801",
  title: "DELETED MEANS GONE",
  name: "A service is deleted",
  summary:
    "The ground of one service in your AWS account, with its house, its load balancer, its images and its two keys, between two other services. First two barriers close, so that nobody can bring anything back. Then the branch goes into the archive, the house and the load balancer are taken away, then the images and the keys. At last a surveyor looks over the empty ground, while the other services stand there as before.",
  site: {
    outline: [
      [0, 520, -9],
      [0, 350, 40],
      [260, -10, 60],
      [660, -10, 60],
      [660, 330, -9],
      [170, 520, -9],
    ],
    scale: 0.99,
    flat: 0.76,
    middle: 303,
  },
  steps: [
    {
      title: "You type its name",
      text: "The dialog says what goes and what stays. Until the name is right, there is no button.",
      says: "test-service",
      look: [80, 440],
      track: [[62, 470, 20]],
    },
    {
      title: "The writers are blocked",
      text: "AWS has to refuse both of them, in running and in new sessions. Now nobody can bring anything back.",
      says: "writers_fenced",
      look: [300, 180],
    },
    {
      title: "The branch is archived",
      text: "Argo CD must not start the service again. A tag keeps all of its commits.",
      says: "git_retired",
      look: [200, 380],
      track: [
        [250, 330, 40],
        [180, 330, 60],
        [118, 392, 40],
      ],
      vanishes: true,
    },
    {
      title: "App and load balancer",
      text: "The balancer lets go of the app first, so no visitor reaches a house that is being emptied.",
      says: "application_removed",
      look: [460, 180],
    },
    {
      title: "Images and keys",
      text: "The keys go last. They carried the blocks, and they are never allowed anything again in between.",
      says: "identities_removed",
      look: [480, 60],
    },
    {
      title: "A search finds nothing",
      text: "A second program lists everything in the account and looks for this service. Only then it counts as deleted.",
      says: "absence_verified",
      look: [400, 240],
      track: [
        [330, 292, 50],
        [62, 292, 60],
        [62, 470, 60],
        [62, 470, 20],
      ],
      load: "proof",
      waits: 1,
    },
  ],
  stations: [
    {
      at: [62, 474, 10],
      to: 500,
      name: "YOU",
      note: "type the name",
      right: true,
    },
    {
      at: [286, 130, 50],
      to: 90,
      name: "NOBODY MAY WRITE",
      note: "two barriers, both tested",
    },
    {
      at: [112, 392, 30],
      to: 150,
      name: "THE ARCHIVE",
      note: "history and backups stay",
    },
    {
      at: [452, 226, 30],
      to: 520,
      name: "APP AND BALANCER",
      note: "in this order",
    },
    {
      at: [470, 40, 40],
      to: 66,
      name: "IMAGES AND KEYS",
      note: "the keys go last",
    },
    {
      at: [350, 300, 10],
      to: 480,
      name: "THE SEARCH",
      note: "somebody else looks",
    },
  ],
  draw: (k) => {
    const { on, block, ground, wall, text } = k;
    return (
      <>
        {ground([260, -10, 660, 330], {
          text: "YOUR AWS ACCOUNT",
          side: "y",
          from: 10,
        })}
        {ground([0, 350, 170, 520], { text: "YOUR SERVER", side: "x" }, on(1))}
        {k.room([340, 0, 560, 270], on(4, 5, 6))}
        {k.way(on(6), [322, 296], [62, 296], [62, 356])}

        {/* What stays: a neighbour behind and one in front */}
        {k.house([584, 20, 634, 70, 38])}

        {/* What belongs to the service */}
        {k.gone(6, [364, 20, 412, 68, 34], "machine", on(5))}
        {k.gone(6, [436, 24, 456, 60, 26], "machine", on(5))}
        {k.gone(6, [466, 24, 486, 60, 26], "machine", on(5))}
        {k.since(6) ? "" : text("IMAGES", [367, 68, 16], "left")}
        {k.since(6) ? "" : text("KEYS", [438, 60, 10], "left")}
        {k.since(5) ? (
          <>
            {block([410, 120, 484, 194, 60], "planned")}
            {block([420, 216, 484, 232, 28], "planned")}
          </>
        ) : (
          <>
            {k.house([410, 120, 484, 194, 60], on(4))}
            {block([420, 216, 484, 232, 28], "machine", on(4))}
            {text("BALANCER", [423, 232, 10], "left")}
          </>
        )}
        {text(k.since(5) ? "GONE" : "TEST-SERVICE", [413, 194, 50], "left")}
        {k.barrier([286, 90], "y", !k.since(2), on(2))}
        {k.barrier([286, 170], "y", !k.since(2), on(2))}
        {k.way("", [266, 114], [336, 114])}
        {k.way("", [266, 194], [336, 194])}
        {k.house([584, 250, 634, 300, 38])}

        {/* Your server, with the archive */}
        {wall(0, 350, 8, 520)}
        {wall(8, 350, 40, 358)}
        {block([40, 350, 84, 358, 10], "sill")}
        {wall(84, 350, 170, 358)}
        {block([92, 372, 148, 412, 34], "machine", on(3))}
        {text("ARCHIVE", [96, 412, 16], "left")}
        {k.desk([18, 446], [k.step === 6 ? "DELETED" : "DELETE?"], on(1, 6))}
        {wall(162, 358, 170, 520)}
        {wall(0, 512, 162, 520)}

        {k.level(350, 296, on(6))}
        {k.sight(on(6), [366, 290, 60], [440, 210, 8])}
      </>
    );
  },
};
