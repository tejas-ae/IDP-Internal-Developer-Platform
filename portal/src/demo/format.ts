import type { Run } from "./run";

/** 4:07, or 1:04:07 when somebody took a long time to read a plan. */
export function clockOf(milliseconds: number) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  const two = (value: number) => `${value}`.padStart(2, "0");
  const [h, m, s] = [
    Math.floor(seconds / 3600),
    Math.floor(seconds / 60) % 60,
    seconds % 60,
  ];
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}
/** How long somebody still has to wait, in the words of a person. */
export function waitOf(seconds: number) {
  if (seconds < 10) return "a few seconds";
  if (seconds < 90) return `about ${Math.round(seconds / 10) * 10} seconds`;
  return `about ${Math.round(seconds / 60)} minutes`;
}
/** What a finished request has changed. */
export function outcomeOf({ request, service: { name } }: Run) {
  const { kind, broken, trigger, versionOf } = request;
  if (broken === "late")
    return `The new version of ${name} is not healthy. The last good one is coming back.`;
  if (broken)
    return `${name} was not released. The version from before keeps running.`;
  if (kind === "delete") return `${name} is deleted. Nothing of it is left.`;
  if (kind === "create") return `${name} is ready.`;
  if (!versionOf) return `The new version of ${name} is online.`;
  return `The ${trigger ? "last good" : "earlier"} version of ${name} is online again.`;
}
