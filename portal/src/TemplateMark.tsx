import type { ReactNode } from "react";

/** One flat shape for each kind of service, in the same 96 by 96 square as the steps. */
const marks: Record<string, ReactNode> = {
  // A browser window.
  "python-http": (
    <path
      fillRule="evenodd"
      d="M20 12h56a11 11 0 0 1 11 11v50a11 11 0 0 1-11 11H20A11 11 0 0 1 9 73V23a11 11 0 0 1 11-11ZM9 34v6h78v-6ZM22 19a4 4 0 1 0 0 8a4 4 0 1 0 0-8ZM36 19a4 4 0 1 0 0 8a4 4 0 1 0 0-8Z"
    />
  ),
  // A bucket and its lid.
  "storage-bucket": (
    <>
      <ellipse cx="48" cy="19" rx="39" ry="11" />
      <path d="M9 32c10 11 68 11 78 0l-8 46c-1 6-15 10-31 10s-30-4-31-10Z" />
    </>
  ),
  // Two messages wait, the next one leaves.
  "message-queue": (
    <>
      <rect x="6" y="31" width="22" height="34" rx="6" />
      <rect x="35" y="31" width="22" height="34" rx="6" />
      <path d="M64 35a4 4 0 0 1 6-3l20 13a4 4 0 0 1 0 6L70 64a4 4 0 0 1-6-3Z" />
    </>
  ),
  // A screen with a prompt.
  "virtual-machine": (
    <>
      <path
        fillRule="evenodd"
        d="M19 11h58a11 11 0 0 1 11 11v38a11 11 0 0 1-11 11H19A11 11 0 0 1 8 60V22a11 11 0 0 1 11-11ZM27 28l-5 5l8 8l-8 8l5 5l13-13ZM46 49v6h24v-6Z"
      />
      <rect x="28" y="79" width="40" height="8" rx="4" />
    </>
  ),
  // The usual sign for a database.
  "postgres-database": (
    <>
      <ellipse cx="48" cy="18" rx="37" ry="11" />
      <path d="M11 29c8 12 66 12 74 0v18c-8 12-66 12-74 0Z" />
      <path d="M11 57c8 12 66 12 74 0v18c0 7-17 12-37 12S11 82 11 75Z" />
    </>
  ),
};
// A new kind works without a drawing.
const other = <path d="M48 7l36 20.500v41L48 89L12 68.500v-41Z" />;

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
