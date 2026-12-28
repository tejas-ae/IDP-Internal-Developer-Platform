import { answered, created, removed } from "../facts";
import type { Scene } from "./scene";

/** Three measured runs. Each step is a tower, and its height is the time that it took. */
const HIGH = 0.52;
const rows = [
  { name: "CREATE", parts: created.steps.map(({ seconds }) => seconds) },
  { name: "RELEASE", parts: answered.steps },
  { name: "DELETE", parts: removed.parts.map(({ seconds }) => seconds) },
];
const total = (parts: number[]) => {
  const all = Math.round(parts.reduce((sum, one) => sum + one, 0));
  return all < 120 ? `${all} s` : `${Math.floor(all / 60)} min ${all % 60} s`;
};

export const times: Scene = {
  no: "D-1001",
  title: "MEASURED ON AWS",
  name: "How long it takes",
  summary: `Three rows of towers, one tower for each step, as high as the seconds it took. Creating a web service took ${total(rows[0].parts)}, with the start of the load balancer as the highest tower. The steps of a release took ${total(rows[1].parts)}, and all of its towers are low. Deleting took ${total(rows[2].parts)}, and the highest tower there is the proof that nobody can write any more.`,
  site: {
    outline: [
      [0, 60, 40],
      [300, 82, 100],
      [560, 60],
      [560, 376, -9],
      [0, 376, -9],
    ],
    scale: 0.93,
    flat: 0.8,
    middle: 306,
  },
  steps: [
    {
      title: "A new web service",
      text: "Almost half of it is waiting until AWS has started the load balancer. Nobody can make that faster.",
      says: total(rows[0].parts),
      look: [240, 110],
    },
    {
      title: "The next version",
      text: "Only the image changes. The address, the roles and the repository stay, so all of the towers are low.",
      says: total(rows[1].parts),
      look: [240, 220],
    },
    {
      title: "Deleting",
      text: "Most of the time goes into the proof that nobody can bring anything back, before the first thing goes.",
      says: total(rows[2].parts),
      look: [240, 330],
    },
  ],
  stations: [
    {
      at: [30, 104, 60],
      to: 90,
      name: "CREATE",
      note: `six steps, ${total(rows[0].parts)}`,
    },
    {
      at: [500, 208, 6],
      to: 130,
      name: "RELEASE",
      note: `${total(rows[1].parts)} of work`,
      right: true,
    },
    {
      at: [60, 340, 0],
      to: 500,
      name: "DELETE",
      note: `${rows[2].parts.length} parts, ${total(rows[2].parts)}`,
    },
  ],
  draw: (k) => (
    <>
      {rows.map(({ name, parts }, row) => {
        const y = 60 + 112 * row;
        const lit = k.on(row + 1);
        const each = 560 / parts.length;
        return (
          <g key={name}>
            {k.ground([0, y, 560, y + 92], undefined, lit)}
            {parts.map((seconds, i) => (
              <g key={i}>
                {k.block(
                  [
                    each * i + 14,
                    y + 16,
                    each * i + Math.min(each - 14, 66),
                    y + 66,
                    Math.max(seconds * HIGH, 3),
                  ],
                  "machine",
                  lit,
                )}
                {k.text(
                  `${Math.round(seconds)} s`,
                  [each * i + 16, y + 84],
                  "x",
                  lit && "bright",
                )}
              </g>
            ))}
          </g>
        );
      })}
    </>
  ),
};
