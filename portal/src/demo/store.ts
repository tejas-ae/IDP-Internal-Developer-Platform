import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { logAt, operationAt, readClock, runsOf, serviceAt } from "./run";
import type { Entry, Run } from "./run";
import * as actions from "./world";
import type { DemoRequest, DemoService, Speed, World } from "./world";

/**
 * The demo lives in this browser tab. It survives a reload and a look at the home page, and it ends with the tab.
 * Nothing of it is ever sent anywhere.
 */
const key = "idp.demo";
const listeners = new Set<() => void>();
let world: World | null = null;

function read(): World {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) ?? "null") as World;
    // Something that cannot be worked out any more, for example from an older version, starts again.
    if (saved?.version === 1 && runsOf(saved).length) return saved;
  } catch {
    /* A private window without storage still has a demo. It only forgets it sooner. */
  }
  return actions.newWorld(Date.now());
}
const get = () => (world ??= read());
function set(next: World) {
  world = next;
  try {
    sessionStorage.setItem(key, JSON.stringify(next));
  } catch {
    /* See above. */
  }
  listeners.forEach((listener) => listener());
}
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}
/** Every action happens at a moment of the demo's own clock, which goes on from there. */
function act(update: (world: World, now: number) => World) {
  const real = Date.now();
  const before = get();
  const now = readClock(before, runsOf(before), real);
  const next = update(before, now);
  set({ ...next, clock: { ...next.clock, base: now, since: real } });
}

export const demo = {
  create(draft: Omit<DemoService, "id">) {
    const id = actions.newId();
    act((w, now) => actions.create(w, now, draft, id));
    return id;
  },
  release: (
    service: string,
    more: Pick<DemoRequest, "broken" | "versionOf"> = {},
  ) => act((w, now) => actions.change(w, now, service, "release", more)),
  everyPush: (service: string, on: boolean) =>
    act((w) => actions.everyPush(w, service, on)),
  remove: (service: string) =>
    act((w, now) => actions.change(w, now, service, "delete")),
  cancel: (request: string) =>
    act((w, now) => actions.decide(w, now, request, "cancelled")),
  approve: (request: string) =>
    act((w, now) => actions.decide(w, now, request, "approved")),
  refuse: (request: string) =>
    act((w, now) => actions.decide(w, now, request, "refused")),
  stop: (request: string) => act((w, now) => actions.stop(w, now, request)),
  goOn: (request: string) => act((w, now) => actions.goOn(w, now, request)),
  speed: (speed: Speed) => act((w) => ({ ...w, clock: { ...w.clock, speed } })),
  opened: () => act((w) => ({ ...w, opened: true })),
  guide: (guide: boolean) => act((w) => ({ ...w, guide })),
  startOver: () => set(actions.newWorld(Date.now())),
};

export type Demo = {
  now: number;
  world: World;
  /** The newest request first. */
  runs: Run[];
  /** What has been written about a request until now. */
  logOf: (run: Run) => Entry[];
};
/** The demo at this moment. It looks at the clock again and again, as long as somebody looks at it. */
export function useDemo(active: boolean): Demo {
  const current = useSyncExternalStore(subscribe, get, get);
  const [real, setReal] = useState(() => Date.now());
  const { speed } = current.clock;
  useEffect(() => {
    if (!active) return;
    setReal(Date.now());
    const id = setInterval(() => setReal(Date.now()), speed === 1 ? 500 : 200);
    return () => clearInterval(id);
  }, [active, speed, current]);
  const runs = useMemo(
    () =>
      runsOf(current).sort((a, b) => b.request.accepted - a.request.accepted),
    [current],
  );
  // An action can be newer than the last look at the clock.
  const now = readClock(current, runs, Math.max(real, current.clock.since));
  return {
    now,
    world: current,
    runs,
    logOf: (run) => logAt(run, now),
  };
}
export const servicesOf = ({ world: w, runs, now }: Demo) =>
  w.services.map((service) => serviceAt(runs, service, now));
export const operationsOf = ({ runs, now }: Demo) =>
  runs.map((run) => operationAt(run, now));
