import type { Settings } from "../templates";

/**
 * What somebody did in the demo, and when. Nothing else is stored.
 *
 * Everything on the screen is worked out from this list and from one clock: how far a request is, what is in
 * the log, what exists on AWS. So a reload, a hidden tab or another speed never lose a step.
 */
export type Kind = "create" | "release" | "delete";
export type DemoService = {
  id: string;
  name: string;
  team: string;
  template: string;
  settings: Settings;
  /** The switch that releases every push. Nobody pushes in the demo, so it only keeps its position. */
  everyPush?: boolean;
};
export type DemoRequest = {
  id: string;
  service: string;
  kind: Kind;
  generation: number;
  /** All moments are milliseconds on the clock of the demo. */
  accepted: number;
  /** The visitor is the operator as well, and has read the plan. */
  approved?: number;
  refused?: number;
  cancelled?: number;
  /** This version was broken on purpose, so its build fails. */
  broken?: boolean;
  /** An earlier version comes back: the request that brought it online the first time, and its generation. */
  versionOf?: { id: string; generation: number };
  /** When the program was stopped on purpose, and when it went on. */
  stops?: { at: number; on?: number }[];
};
export const speeds = [1, 10, 60] as const;
export type Speed = (typeof speeds)[number];
export type World = {
  version: 1;
  clock: { base: number; since: number; speed: Speed };
  services: DemoService[];
  requests: DemoRequest[];
  /** What the guide cannot see in the requests. */
  opened: boolean;
  guide: boolean;
};

const second = 1000;
const hour = 3600 * second;
const day = 24 * hour;
const TEAM = "platform";
const exampleId = (digit: number) =>
  `00000000-0000-4000-8000-00000000000${digit}`;
/** The first thing anybody sees finishes within a minute, so the page is alive and then free for the visitor. */
const HEAD_START = 375 * second;

/** A small platform that has been in use for some days. */
export function newWorld(real: number): World {
  const services: DemoService[] = [];
  const requests: DemoRequest[] = [];
  const add = (
    digit: number,
    name: string,
    template: string,
    asked: [kind: Kind, before: number, broken?: boolean][],
    settings: Settings = {},
  ) => {
    services.push({
      id: exampleId(digit),
      name,
      team: TEAM,
      template,
      settings,
    });
    asked.forEach(([kind, before, broken], i) => {
      const accepted = real - before;
      requests.push({
        id: `1000000${i}-0000-4000-8000-00000000000${digit}`,
        service: exampleId(digit),
        kind,
        generation: i + 1,
        accepted,
        // Somebody read the plan two minutes later. The web services need nobody.
        ...(template === "virtual-machine"
          ? { approved: accepted + 120 * second }
          : {}),
        ...(broken ? { broken } : {}),
      });
    });
  };
  add(1, "inventory-api", "python-http", [["create", HEAD_START]]);
  add(5, "build-machine", "virtual-machine", [["create", 2 * day + 3 * hour]], {
    size: "t4g.small",
    disk_gb: 20,
  });
  add(2, "payments-api", "python-http", [
    ["create", 3 * day],
    ["release", 26 * hour],
  ]);
  add(4, "search-api", "python-http", [
    ["create", 6 * day],
    ["release", 2 * hour, true],
  ]);
  add(3, "notifications", "python-http", [
    ["create", 9 * day],
    ["delete", 4 * day],
  ]);
  return {
    version: 1,
    clock: { base: real, since: real, speed: 1 },
    services,
    requests,
    opened: false,
    guide: true,
  };
}
export const isExample = (request: DemoRequest) =>
  request.id.startsWith("1000000");

/** Works without HTTPS too, where randomUUID does not exist. */
export function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
  return [8, 4, 4, 4, 12]
    .map((length, i, all) => {
      const from = all.slice(0, i).reduce((sum, n) => sum + n, 0);
      return hex.slice(from, from + length);
    })
    .join("-");
}

const latest = (world: World, service: string) =>
  world.requests
    .filter((r) => r.service === service)
    .reduce((a, b) => (b.generation > a.generation ? b : a));

export function create(
  world: World,
  now: number,
  draft: Omit<DemoService, "id">,
  id = newId(),
): World {
  return {
    ...world,
    // The newest one is the first of the list.
    services: [{ ...draft, id }, ...world.services],
    requests: [
      ...world.requests,
      {
        id: newId(),
        service: id,
        kind: "create",
        generation: 1,
        accepted: now,
      },
    ],
  };
}
export function change(
  world: World,
  now: number,
  service: string,
  kind: "release" | "delete",
  more: Pick<DemoRequest, "broken" | "versionOf"> = {},
): World {
  return {
    ...world,
    requests: [
      ...world.requests,
      {
        id: newId(),
        service,
        kind,
        generation: latest(world, service).generation + 1,
        accepted: now,
        ...more,
      },
    ],
  };
}
export const everyPush = (world: World, service: string, on: boolean) => ({
  ...world,
  services: world.services.map((s) =>
    s.id === service ? { ...s, everyPush: on } : s,
  ),
});
const edit = (
  world: World,
  id: string,
  update: (request: DemoRequest) => DemoRequest,
): World => ({
  ...world,
  requests: world.requests.map((r) => (r.id === id ? update(r) : r)),
});
export const decide = (
  world: World,
  now: number,
  id: string,
  decision: "approved" | "refused" | "cancelled",
) => edit(world, id, (r) => ({ ...r, [decision]: now }));
export const stop = (world: World, now: number, id: string) =>
  edit(world, id, (r) => ({ ...r, stops: [...(r.stops ?? []), { at: now }] }));
export const goOn = (world: World, now: number, id: string) =>
  edit(world, id, (r) => ({
    ...r,
    stops: r.stops?.map((s) => (s.on === undefined ? { ...s, on: now } : s)),
  }));
