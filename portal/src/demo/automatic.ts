import { isApplication } from "../templates";
import { readClock, runsOf, stageAt } from "./run";
import type { Run } from "./run";
import { madeUp } from "./script";
import type { DemoRequest, Push, World } from "./world";

/**
 * What the platform asks for by itself: the release of a push, and the way back from a version that is not healthy.
 *
 * It is worked out for any stretch of time at once. So a hidden tab finds everything that somebody would have seen,
 * and in the same order.
 */
const LOOK = 60_000;

/** What has come to the branch of a service since the platform built it for the last time. */
function openPushes(world: World, runs: Run[], service: string) {
  const built = runs.map(({ request, taken }) =>
    request.service === service &&
    request.kind === "release" &&
    !request.versionOf
      ? (taken ?? -Infinity)
      : -Infinity,
  );
  const last = Math.max(-Infinity, ...built);
  return world.pushes.filter((p) => p.service === service && p.at >= last);
}
/** The newest of them. The next release takes this one and leaves out the others. */
export const openPush = (world: World, service: string): Push | undefined =>
  openPushes(world, runsOf(world), service).at(-1);

/** The program looks at the branches only when nothing else is to do. Only a new service can wait for that. */
function idleFrom(runs: Run[], from: number) {
  let at = from;
  let behind: string | undefined;
  for (;;) {
    const busy = runs.find(
      ({ request, taken, left }) =>
        taken !== null &&
        (request.kind === "create" ? taken < at : taken <= at) &&
        at < left,
    );
    if (!busy) return { at, behind };
    at = busy.left;
    behind = busy.service.name;
  }
}

export type WaitingPush = {
  push: Push;
  /** When the platform releases it. Null as long as nothing leads there. */
  at: number | null;
  /** The name of the service that is worked on first. */
  behind?: string;
};
/** The newest push that is not released yet. */
export function waitingPush(
  world: World,
  runs: Run[],
  service: string,
): WaitingPush | null {
  const { everyPush } = world.services.find((one) => one.id === service)!;
  const open = openPushes(world, runs, service);
  const last = runs
    .filter((run) => run.service.id === service)
    .reduce((a, b) => (b.request.generation > a.request.generation ? b : a));
  const { kind, broken, cancelled } = last.request;
  if (!open.length || kind === "delete" || cancelled !== undefined) return null;
  // One change after the other. After a version that is not healthy, the way back comes first.
  if (everyPush === undefined || last.end === null || broken === "late")
    return { push: open.at(-1)!, at: null };
  const from = Math.max(open[0].at, last.end, everyPush);
  // What comes in the same moment as a look is seen by the next one.
  const next = (Math.floor(from / LOOK) + 1) * LOOK;
  const { at, behind } = idleFrom(runs, next);
  return { push: open.filter((push) => push.at < at).at(-1)!, at, behind };
}

/** The version that runs when nothing is at work: the newest one that was not given up. */
export function runningVersion(runs: Run[], service: string) {
  const { id, generation, versionOf } = runs
    .map((run) => run.request)
    .filter((r) => r.service === service && !r.broken)
    .reduce((a, b) => (b.generation > a.generation ? b : a));
  return versionOf ?? { id, generation };
}

/** An ID that is the same every time, since nobody was there to draw one. */
function idOf(service: string, generation: number) {
  const hex = madeUp(`request ${service} ${generation}`, 32);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-4${hex.slice(13, 16)}-8${hex.slice(17, 20)}-${hex.slice(20)}`;
}

/** The next request that nobody has to send. */
export function nextByItself(world: World, runs: Run[]): DemoRequest | null {
  const found: DemoRequest[] = [];
  for (const service of world.services) {
    const [last] = runs
      .filter((run) => run.service.id === service.id)
      .sort((a, b) => b.request.generation - a.request.generation);
    const generation = last.request.generation + 1;
    const next = {
      id: idOf(service.id, generation),
      service: service.id,
      kind: "release" as const,
      generation,
    };
    if (last.request.broken === "late" && last.end !== null)
      // It is asked for in the moment in which the bad release is closed, so one of the two is always on record.
      found.push({
        ...next,
        accepted: last.end,
        trigger: "return",
        versionOf: runningVersion(runs, service.id),
      });
    const at = waitingPush(world, runs, service.id)?.at;
    if (typeof at === "number")
      found.push({ ...next, accepted: at, trigger: "push" });
  }
  return found.sort((a, b) => a.accepted - b.accepted)[0] ?? null;
}

/** The demo at one moment, with everything that the platform has asked for by itself until then. */
export function settle(start: World, real: number) {
  let world = start;
  for (;;) {
    const runs = runsOf(world);
    const next = nextByItself(world, runs);
    const now = readClock(world, runs, real, next?.accepted);
    if (!next || next.accepted > now) return { world, runs, now };
    world = { ...world, requests: [...world.requests, next] };
  }
}
