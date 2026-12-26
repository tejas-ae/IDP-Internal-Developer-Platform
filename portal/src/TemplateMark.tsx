import type { ReactNode } from "react";

/** One line drawing for each kind of service, in the same 96 by 96 square as the steps. */
const marks: Record<string, ReactNode> = {
  // A browser window.
  "python-http": (
    <>
      <rect x="11" y="16" width="74" height="64" rx="8" />
      <path d="M11 36h74" />
      <path className="part" d="M23 26h.1M34 26h.1" />
    </>
  ),
  // A piece of code in a frame.
  "own-app": (
    <>
      <rect x="11" y="16" width="74" height="64" rx="8" />
      <path d="M37 36L25 48l12 12M59 36l12 12l-12 12" />
      <path className="part" d="M52 33l-8 30" />
    </>
  ),
  // A bucket, open at the top.
  "storage-bucket": (
    <>
      <path d="M13 26l8 51c1 6 13 9 27 9s26-3 27-9l8-51" />
      <ellipse className="part" cx="48" cy="24" rx="35" ry="11" />
    </>
  ),
  // Two messages wait, the next one leaves.
  "message-queue": (
    <>
      <rect x="9" y="31" width="17" height="34" rx="4" />
      <rect x="36" y="31" width="17" height="34" rx="4" />
      <path className="part" d="M63 48h24M77 37l11 11l-11 11" />
    </>
  ),
  // A screen with a prompt.
  "virtual-machine": (
    <>
      <rect x="10" y="13" width="76" height="54" rx="8" />
      <path d="M33 84h30M48 67v17" />
      <path className="part" d="M26 30l11 10l-11 10M46 51h15" />
    </>
  ),
  // The usual sign for a database.
  "postgres-database": (
    <>
      <ellipse className="part" cx="48" cy="22" rx="35" ry="11" />
      <path d="M13 22v52c0 7 15 12 35 12s35-5 35-12V22" />
      <path d="M13 48c0 7 15 12 35 12s35-5 35-12" />
    </>
  ),
};
// A new kind works without a drawing.
const other = <path d="M48 11l33 19v37L48 86L15 67V30Z" />;

export function TemplateMark({ name }: { name: string }) {
  return (
    <svg
      className="template-mark"
      viewBox="0 0 96 96"
      aria-hidden="true"
      focusable="false"
    >
      {Object.hasOwn(marks, name) ? marks[name] : other}
    </svg>
  );
}
