import type { Neighbour } from "../domain";
import { DATABASE, isApplication, isOwnApp } from "../templates";
import type { Settings } from "../templates";
import { openPush, runningVersion, settle } from "./automatic";
import { runsOf } from "./run";
import { madeUp } from "./script";

/**
 * What somebody did in the demo, and when.
 *
 * Everything on the screen is worked out from this list and from one clock: how far a request is, what is in
 * the log, what exists on AWS, and what the platform asks for by itself. So a reload, a hidden tab or another
 * speed never lose a step.
 */
export type Kind = "create" | "release" | "delete";
export type DemoService = {
  id: string;
  name: string;
  team: string;
  template: string;
  settings: Settings;
  /** Since when every push is released by itself. Missing while the switch is off. */
  everyPush?: number;
};
/** Early: it fails when it is built or tested, and nothing is touched. Late: only the cluster shows that it does not work. */
export type Broken = "early" | "late";
/** A commit that somebody pushed to the branch of an own app. It exists only in the demo. */
export type Push = {
  service: string;
  at: number;
  commit: string;
  broken?: Broken;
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
  /** This version was broken on purpose. */
  broken?: Broken;
  /** The commit of the push that it builds. It is not stored, and neither is what the push says about `broken`:
   * the platform takes the newest one in the moment in which it begins. */
  commit?: string;
  /** The platform asked for it itself: after a push, or because the version after this one was not healthy. */
  trigger?: "push" | "return";
  /** An earlier version comes back: the request that brought it online the first time, and its generation. */
  versionOf?: { id: string; generation: number };
  /** The database that the app uses from here on. Null if it stops using one, missing if nothing changes. */
  database?: Neighbour | null;
  /** When the program was stopped on purpose, and when it went on. */
  stops?: { at: number; on?: number }[];
};
/** What an agent has asked for, and what the visitor said to it. */
export type DemoProposal = {
  id: string;
  at: number;
  reason: string;
  draft: Draft;
  decision?: { at: number; yes: boolean };
  /** The service that came out of a yes. */
  service?: string;
};
export const speeds = [1, 10, 60] as const;
export type Speed = (typeof speeds)[number];
export type World = {
  version: 2;
  /** What is older was there before the visitor came. */
  began: number;
  clock: { base: number; since: number; speed: Speed };
  services: DemoService[];
  /** Those of the platform join them with the next action of the visitor. */
  requests: DemoRequest[];
  /** In the order in which they happened. */
  pushes: Push[];
  /** The newest one is the last of the list. */
  proposals?: DemoProposal[];
  /** The IDs of deleted services that somebody has taken out of the lists. */
  archived?: string[];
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
    asked: [kind: Kind, before: number, broken?: Broken][],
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
        ...(isApplication(template)
          ? {}
          : { approved: accepted + 120 * second }),
        ...(broken ? { broken } : {}),
      });
    });
  };
  add(1, "inventory-api", "python-http", [["create", HEAD_START]]);
  add(6, "guestbook", "own-app", [["create", 31 * hour]], {
    repository: "tejas-ae/idp-example-app",
    branch: "main",
    health_path: "/healthz",
    memory: "256",
    internet: false,
  });
  // Its team has a database, and the guestbook does not use it yet.
  add(7, "team-database", DATABASE, [["create", 30 * hour]], {
    size: "db.t4g.micro",
    storage_gb: 20,
    backup_days: 7,
  });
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
    ["release", 2 * hour, "early"],
  ]);
  add(3, "notifications", "python-http", [
    ["create", 9 * day],
    ["delete", 4 * day],
  ]);
  const bare: World = {
    version: 2,
    began: real,
    clock: { base: real, since: real, speed: 1 },
    services,
    requests,
    pushes: [],
    opened: false,
    guide: true,
  };
  // The guestbook follows its branch. One push was good, and one came back.
  const app = exampleId(6);
  const followed = everyPush(bare, real - 30 * hour, app, true);
  const good = push(followed, real - 28 * hour, app);
  return settle(push(good, real - 5 * hour, app, "late"), real).world;
}
export const isExample = (world: World, request: DemoRequest) =>
  request.accepted < world.began;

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

/** What somebody fills in. An app can begin with a database. */
export type Draft = Omit<DemoService, "id"> & { database?: Neighbour | null };
export function create(
  world: World,
  now: number,
  { database, ...draft }: Draft,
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
        ...(database ? { database } : {}),
      },
    ],
  };
}
/** Somebody has written a new version. What happens to it is up to the switch, or to whoever releases it. */
export const push = (
  world: World,
  now: number,
  service: string,
  broken?: Broken,
): World => ({
  ...world,
  pushes: [
    ...world.pushes,
    {
      service,
      at: now,
      commit: madeUp(`push ${service} ${world.pushes.length}`, 40),
      ...(broken ? { broken } : {}),
    },
  ],
});
export function change(
  before: World,
  now: number,
  service: string,
  kind: "release" | "delete",
  { broken, versionOf }: Pick<DemoRequest, "broken" | "versionOf"> = {},
): World {
  const { template } = before.services.find((s) => s.id === service)!;
  const builds = kind === "release" && !versionOf && isOwnApp(template);
  // A new version of an own app is a commit. If nobody has pushed one since the last release, the demo does.
  const world =
    builds && !openPush(before, service)
      ? push(before, now, service, broken)
      : before;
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
        ...(broken && !builds ? { broken } : {}),
        ...(versionOf ? { versionOf } : {}),
      },
    ],
  };
}
/** The running version starts once more, connected to this database or to none. */
export function chooseDatabase(
  world: World,
  now: number,
  service: string,
  database: Neighbour | null,
): World {
  const versionOf = runningVersion(runsOf(world), service);
  const next = change(world, now, service, "release", { versionOf });
  return {
    ...next,
    requests: next.requests.map((r, i, all) =>
      i === all.length - 1 ? { ...r, database } : r,
    ),
  };
}
export const everyPush = (
  world: World,
  now: number,
  service: string,
  on: boolean,
): World => ({
  ...world,
  services: world.services.map((one) => {
    if (one.id !== service) return one;
    const { everyPush: since = now, ...rest } = one;
    return on ? { ...rest, everyPush: since } : rest;
  }),
});
/** An agent has finished an app and wants it online. It may ask, and nothing more. */
export function agentAsks(world: World, now: number, id = newId()): World {
  const taken = world.services.map((s) => s.name);
  let name = "release-notes";
  for (let i = 2; taken.includes(name); i++) name = `release-notes-${i}`;
  const store = world.services.find(
    (s) => s.template === DATABASE && latest(world, s.id).kind !== "delete",
  );
  return {
    ...world,
    proposals: [
      ...(world.proposals ?? []),
      {
        id,
        at: now,
        reason:
          "The app is ready: it has a Dockerfile, answers at /healthz and keeps its entries in PostgreSQL. I tried it in a container with the limits of the platform.",
        draft: {
          name,
          team: TEAM,
          template: "own-app",
          settings: {
            repository: "tejas-ae/idp-example-app",
            branch: "main",
            health_path: "/healthz",
            memory: "256",
            internet: false,
          },
          ...(store ? { database: { id: store.id, name: store.name } } : {}),
        },
      },
    ],
  };
}
/** With a yes, exactly what was proposed becomes a request. */
export function decideProposal(
  world: World,
  now: number,
  id: string,
  yes: boolean,
  service = newId(),
): World {
  const one = world.proposals?.find((p) => p.id === id);
  if (!one || one.decision) return world;
  const next = yes ? create(world, now, one.draft, service) : world;
  return {
    ...next,
    proposals: next.proposals!.map((p) =>
      p.id === id
        ? { ...p, decision: { at: now, yes }, ...(yes ? { service } : {}) }
        : p,
    ),
  };
}
/** Take deleted services out of the lists, or bring them back. Nothing about them is lost. */
export function archive(world: World, ids: string[], into: boolean): World {
  const others = (world.archived ?? []).filter((id) => !ids.includes(id));
  return { ...world, archived: into ? [...others, ...ids] : others };
}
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
