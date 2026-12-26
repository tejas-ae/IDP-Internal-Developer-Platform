import type { ReactNode } from "react";
import { maker } from "../titles";

/** The few parts every drawing is made of. All sizes are in the units of one sheet, 960 by 600. */
type Lit = { at: number | number[]; step: number };
const lit = ({ at, step }: Lit) =>
  (Array.isArray(at) ? at : [at]).includes(step) ? " on" : "";

export function Box({
  x,
  y,
  w = 122,
  h = 50,
  name,
  note,
  ...rest
}: Lit & {
  x: number;
  y: number;
  w?: number;
  h?: number;
  name: string;
  note?: string;
}) {
  return (
    <g className={"part" + lit(rest)}>
      <rect x={x} y={y} width={w} height={h} />
      <text
        className="name"
        x={x + 11}
        y={note ? y + h / 2 - 3 : y + h / 2 + 4}
      >
        {name}
      </text>
      {note && (
        <text className="note" x={x + 11} y={y + h / 2 + 13}>
          {note}
        </text>
      )}
    </g>
  );
}

export function Wire({
  d,
  end = true,
  dashed,
  tone,
  ...rest
}: Lit & { d: string; end?: boolean; dashed?: boolean; tone?: "stop" }) {
  const active = lit(rest);
  return (
    <path
      className={
        "wire" + active + (dashed ? " dashed" : "") + (tone ? " " + tone : "")
      }
      d={d}
      markerEnd={end ? `url(#tip${active ? "-on" : ""})` : undefined}
    />
  );
}

export function Pin({
  x,
  y,
  n,
  ...rest
}: Lit & { x: number; y: number; n: number }) {
  return (
    <g className={"pin" + lit(rest)}>
      <circle cx={x} cy={y} r={9} />
      <text x={x} y={y + 3.5} textAnchor="middle">
        {n}
      </text>
    </g>
  );
}

/** A border between owners: whose machine, account or service is this? */
export function Zone({
  d,
  label,
  x,
  y,
  end,
}: {
  d: string;
  label: string;
  x: number;
  y: number;
  end?: boolean;
}) {
  return (
    <g className="zone">
      <path d={d} />
      <text x={x} y={y} textAnchor={end ? "end" : "start"}>
        {label}
      </text>
    </g>
  );
}

export function Label({
  x,
  y,
  children,
  end,
  ...rest
}: Lit & { x: number; y: number; children: ReactNode; end?: boolean }) {
  return (
    <text
      className={"label" + lit(rest)}
      x={x}
      y={y}
      textAnchor={end ? "end" : "start"}
    >
      {children}
    </text>
  );
}

const columns = [1, 2, 3, 4, 5, 6, 7, 8];
const rows = ["A", "B", "C", "D"];

/** The border of a technical drawing, with its grid and the title block. */
export function Frame({
  no,
  title,
  children,
}: {
  no: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <>
      <defs>
        {["tip", "tip-on"].map((id) => (
          <marker
            key={id}
            id={id}
            className={id}
            viewBox="0 0 8 8"
            refX="7"
            refY="4"
            markerWidth="8"
            markerHeight="8"
            markerUnits="userSpaceOnUse"
            orient="auto"
          >
            <path d="M0 0.8 L7.4 4 L0 7.2 Z" />
          </marker>
        ))}
      </defs>
      <g className="frame">
        <rect className="outer" x="8" y="8" width="944" height="584" />
        <rect className="inner" x="28" y="28" width="904" height="544" />
        {columns.map((c, i) => (
          <g key={c}>
            {i > 0 && (
              <path d={`M${28 + i * 113} 8 V28 M${28 + i * 113} 572 V592`} />
            )}
            <text x={84.5 + i * 113} y="22" textAnchor="middle">
              {c}
            </text>
            <text x={84.5 + i * 113} y="586" textAnchor="middle">
              {c}
            </text>
          </g>
        ))}
        {rows.map((r, i) => (
          <g key={r}>
            {i > 0 && (
              <path d={`M8 ${28 + i * 136} H28 M932 ${28 + i * 136} H952`} />
            )}
            <text x="18" y={100 + i * 136} textAnchor="middle">
              {r}
            </text>
            <text x="942" y={100 + i * 136} textAnchor="middle">
              {r}
            </text>
          </g>
        ))}
        <path d="M28 526 H932 M150 526 V572 M446 526 V572 M610 526 V572 M812 526 V572 M446 549 H812" />
        <text className="mark" x="89" y="555" textAnchor="middle">
          IDP
        </text>
        <text className="key" x="162" y="540">
          THIS DRAWING SHOWS THE DESIGN,
        </text>
        <text className="key" x="162" y="554">
          NOT THE CURRENT STATE OF AN INSTALLATION.
        </text>
        <text className="key" x="454" y="541">
          DRAWN BY
        </text>
        <text className="value" x="602" y="541" textAnchor="end">
          {maker.name.toUpperCase()}
        </text>
        <text className="key" x="454" y="564">
          LICENSE
        </text>
        <text className="value" x="602" y="564" textAnchor="end">
          APACHE
        </text>
        <text className="key" x="618" y="541">
          PROJECT
        </text>
        <text className="value" x="804" y="541" textAnchor="end">
          DEVELOPER PLATFORM
        </text>
        <text className="key" x="618" y="564">
          TITLE
        </text>
        <text className="value" x="804" y="564" textAnchor="end">
          {title}
        </text>
        <text className="number" x="872" y="556" textAnchor="middle">
          {no}
        </text>
      </g>
      {children}
    </>
  );
}
