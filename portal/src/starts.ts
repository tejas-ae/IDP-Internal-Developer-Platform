/**
 * How a request for a kind of service starts here. Only the program that takes the requests knows that, and it
 * writes it down. Null means that nobody has said anything, for example in local development.
 */
export type Starts = "by itself" | "by hand" | "not now" | null;
export const startsFrom = (value: unknown): Starts =>
  value === "by itself" || value === "by hand" || value === "not now"
    ? value
    : null;

/** What a dialog may promise before somebody asks for something. Without knowledge, it promises nothing. */
export function promise(starts: Starts | undefined, it = "It"): string {
  switch (starts) {
    case "by itself":
      return `${it} starts by itself.`;
    case "by hand":
      return `${it} does not start by itself. Somebody who runs the platform has to start this kind.`;
    case "not now":
      return `Nobody is looking for requests right now. ${it} will wait until then.`;
    default:
      return "";
  }
}

/** What the program said about a request that nobody has started, and whether it is still looking. */
export type Waits = {
  by_itself: boolean;
  because: string | null;
  watched: boolean;
  looked_at: string;
};
export function waitsFrom(value: unknown): Waits | null {
  const x = value as Partial<Waits> | null;
  return typeof x === "object" &&
    x !== null &&
    typeof x.by_itself === "boolean" &&
    typeof x.watched === "boolean" &&
    typeof x.looked_at === "string"
    ? {
        by_itself: x.by_itself,
        because: typeof x.because === "string" ? x.because : null,
        watched: x.watched,
        looked_at: x.looked_at,
      }
    : null;
}
