import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { Neighbour } from "../domain";
import { settle } from "./automatic";
import { logAt, operationAt, serviceAt } from "./run";
import type { Entry, Run } from "./run";
import * as actions from "./world";
import type { Broken, DemoRequest, Draft, Speed, World } from "./world";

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
    if (saved?.version === 2) return settle(saved, Date.now()).world;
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
/** Every action happens at a moment of the demo's own clock, which goes on from there. What the platform has asked
 * for by itself until then came first. */
function act(update: (world: World, now: number) => World) {
  const real = Date.now();
  const before = settle(get(), real);
  const next = update(before.world, before.now);
  set({ ...next, clock: { ...next.clock, base: before.now, since: real } });
}

export const demo = {
  create(draft: Draft) {
    const id = actions.newId();
    act((w, now) => actions.create(w, now, draft, id));
    return id;
  },
  release: (
    service: string,
    more: Pick<DemoRequest, "broken" | "versionOf"> = {},
  ) => act((w, now) => actions.change(w, now, service, "release", more)),
  chooseDatabase: (service: string, database: Neighbour | null) =>
    act((w, now) => actions.chooseDatabase(w, now, service, database)),
  push: (service: string, broken?: Broken) =>
    act((w, now) => actions.push(w, now, service, broken)),
  everyPush: (service: string, on: boolean) =>
    act((w, now) => actions.everyPush(w, now, service, on)),
  archive: (services: string[], into: boolean) =>
    act((w) => actions.archive(w, services, into)),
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
  const stored = useSyncExternalStore(subscribe, get, get);
  const [real, setReal] = useState(() => Date.now());
  const { speed, since } = stored.clock;
  useEffect(() => {
    if (!active) return;
    setReal(Date.now());
    const id = setInterval(() => setReal(Date.now()), speed === 1 ? 500 : 200);
    return () => clearInterval(id);
  }, [active, speed, stored]);
  // An action can be newer than the last look at the clock.
  const last = Math.max(real, since);
  return useMemo(() => {
    const { world: current, runs, now } = settle(stored, last);
    return {
      now,
      world: current,
      runs: runs.sort((a, b) => b.request.accepted - a.request.accepted),
      logOf: (run) => logAt(run, now),
    };
  }, [stored, last]);
}
const listed = ({ world: w, runs, now }: Demo, archived: boolean) =>
  w.services
    .filter(({ id }) => !!w.archived?.includes(id) === archived)
    .map((service) => serviceAt(runs, service, now));
export const servicesOf = (demo: Demo) => listed(demo, false);
export const archivedOf = (demo: Demo) => listed(demo, true);
export const operationsOf = ({ runs, now }: Demo) =>
  runs.map((run) => operationAt(run, now));
