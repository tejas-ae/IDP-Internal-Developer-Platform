import { created, released } from "../facts";

const total = created.steps.reduce((sum, step) => sum + step.seconds, 0);

/** Signals over time, one line for each step. A raised line means that the step was running. */
export function Timeline() {
  const width = 640;
  const scale = width / total;
  let start = 0;
  return (
    <svg
      viewBox="0 0 680 446"
      role="img"
      aria-label={
        `The six steps of creating ${created.service}, one after another: ` +
        created.steps.map((s) => `${s.name} ${s.seconds} seconds`).join(", ")
      }
    >
      <g className="grid">
        {[0, 60, 120, 180, 240, 300, 360, 420].map((second) => (
          <g key={second}>
            <path d={`M${20 + Math.min(second * scale, width)} 8 V404`} />
            <text
              x={20 + Math.min(second * scale, width)}
              y="424"
              textAnchor={
                second === 0 ? "start" : second === 420 ? "end" : "middle"
              }
            >
              {second === 0 ? "0" : second / 60 + " MIN"}
            </text>
          </g>
        ))}
      </g>
      {created.steps.map((step, i) => {
        const from = 20 + start * scale;
        const to = from + step.seconds * scale;
        const low = 58 + i * 66;
        const high = low - 24;
        start += step.seconds;
        // The number stands behind its pulse, or before it where the sheet ends.
        const before = to > 560;
        return (
          <g key={step.name} className="signal">
            <rect x={from} y={high} width={to - from} height="24" />
            <path d={`M20 ${low} H${from} V${high} H${to} V${low} H660`} />
            <text className="name" x="20" y={high - 6}>
              {step.name.toUpperCase()}
            </text>
            <text
              className="value"
              x={before ? from - 8 : to + 8}
              y={low - 7}
              textAnchor={before ? "end" : "start"}
            >
              {step.seconds} S
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** What happened when the worker was stopped on purpose. The break stands for time that was not measured. */
export function Trace() {
  const lanes = [
    { name: "REQUEST", y: 28, d: "M20 60 H40 V36 H560 V60 H660" },
    { name: "FIRST WORKER", y: 94, d: "M20 126 H40 V102 H330 V126 H660" },
    { name: "RESULT IN THE CATALOG", y: 160, d: "M20 192 H318 V168 H660" },
    { name: "SECOND WORKER", y: 226, d: "M20 258 H440 V234 H560 V258 H660" },
    { name: "ANYTHING DONE TWICE", y: 310, d: "M20 324 H660" },
  ];
  return (
    <svg
      viewBox="0 0 680 392"
      role="img"
      aria-label={
        `The request ran for ${released.seconds} seconds until its result was saved. ` +
        "Then the first worker was stopped on purpose. A second worker finished the same request in " +
        `${released.recovery} seconds. Nothing was done twice.`
      }
    >
      <g className="grid">
        <path d="M40 8 V346 M318 8 V346 M440 8 V346 M560 8 V346" />
      </g>
      {lanes.map((lane) => (
        <g key={lane.name} className="signal">
          <path d={lane.d} />
          <text className="name" x="48" y={lane.y}>
            {lane.name}
          </text>
        </g>
      ))}
      <g className="fault">
        <circle cx="330" cy="114" r="6" />
        <text x="344" y="118">
          STOPPED ON PURPOSE
        </text>
      </g>
      <g className="never">
        <text x="660" y="310" textAnchor="end">
          NO
        </text>
      </g>
      <g className="break">
        <path d="M374 40 l10 -12 M382 40 l10 -12" />
      </g>
      <g className="grid">
        <path className="span" d="M40 360 H318 M440 360 H560" />
        <path
          className="ticks"
          d="M40 354 V366 M318 354 V366 M440 354 V366 M560 354 V366"
        />
        <text x="179" y="382" textAnchor="middle">
          {released.seconds} S
        </text>
        <text x="500" y="382" textAnchor="middle">
          {released.recovery} S
        </text>
      </g>
    </svg>
  );
}
