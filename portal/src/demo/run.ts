import type { JourneyEvent, Operation, Service, Status } from "../domain";
import { visibleSteps } from "../domain";
import { ownApp } from "../facts";
import type { OperationEvidence } from "../history";
import type { Paid } from "../spending";
import {
  bundledTemplates,
  DATABASE,
  isApplication,
  isOwnApp,
  priceOf,
} from "../templates";
import {
  addressOf,
  brokenReason,
  commitOf,
  digestOf,
  outputsOf,
  partsOf,
  scenesOf,
  PICKUP,
  revisionOf,
} from "./script";
import type { Part, Scene } from "./script";
import type { DemoRequest, DemoService, World } from "./world";

/** One request with a moment for everything that happens in it. */
export type Placed = Scene & { from: number; to: number };
export type Run = {
  request: DemoRequest;
  service: DemoService;
  /** Null if the work never begins, because the request was cancelled first. */
  start: number | null;
  /** The scenes that are reached, as far as that is certain today. */
  scenes: Placed[];
  /** All the work there is, in seconds. */
  total: number;
  /** Null as long as somebody has to do something before it can end. */
  end: number | null;
  /** The name of the service that is at work when it could begin. */
  behind?: string;
  /** When the platform's program takes it, and until when it has no time for anything else. Null for what waits for a person. */
  taken: number | null;
  left: number;
};
type Stops = NonNullable<DemoRequest["stops"]>;

/** The moment at which so many more seconds of work are done. While the program is stopped, nothing happens. */
function after(from: number, seconds: number, stops: Stops = []) {
  let moment = from + seconds * 1000;
  for (const { at, on = Infinity } of stops)
    if (at >= from && at < moment) moment += on - at;
  return moment;
}
/** The other way round: how many seconds were worked between two moments. */
function worked(from: number, to: number, stops: Stops = []) {
  let time = to - from;
  for (const { at, on = Infinity } of stops)
    time -= Math.max(0, Math.min(on, to) - Math.max(at, from));
  return Math.max(0, time) / 1000;
}

function place(request: DemoRequest, service: DemoService, start: number) {
  const plan = scenesOf(service, request);
  const scenes: Placed[] = [];
  let at = start;
  for (const scene of plan) {
    if (scene.gate) {
      if (request.approved === undefined) break;
      at = Math.max(at, request.approved);
    }
    const to = after(at, scene.seconds, request.stops);
    scenes.push({ ...scene, from: at, to });
    if (to === Infinity) break;
    at = to;
  }
  const finished = scenes.length === plan.length && at === scenes.at(-1)?.to;
  return {
    scenes,
    total: plan.reduce((sum, scene) => sum + scene.seconds, 0),
    end: finished ? at : null,
  };
}

/** A deletion makes room, so it goes before a release, and both go before something new. */
const order = { delete: 0, release: 1, create: 2 };
/** The way back is part of the release that failed, so nothing comes between the two. */
const rank = ({ kind, trigger }: DemoRequest) =>
  trigger === "return" ? -1 : order[kind];

/**
 * All requests, each with its place in time.
 *
 * The platform's program carries out one web service after the other. Everything else waits for a person who
 * reads its plan, and does not keep the others waiting.
 */
export function runsOf(world: World): Run[] {
  const services = new Map(world.services.map((s) => [s.id, s]));
  const runs: Run[] = [];
  const add = (request: DemoRequest, start: number | null) => {
    const service = services.get(request.service)!;
    const placed =
      start === null
        ? { scenes: [], total: 0, end: null }
        : place(request, service, start);
    const run: Run = {
      request,
      service,
      start,
      taken: null,
      left: 0,
      ...placed,
    };
    runs.push(run);
    return run;
  };
  // What the platform asks for itself does not have to be found first.
  const ready = (request: DemoRequest) =>
    request.accepted + (request.trigger ? 0 : PICKUP * 1000);
  // The newest commit of the branch is built, as good or bad as it is. An earlier version keeps its own.
  const found = (request: DemoRequest, at: number): DemoRequest => {
    const { service, kind, versionOf } = request;
    if (versionOf) {
      const first = runs.find((run) => run.request.id === versionOf.id)!;
      return { ...request, commit: first.request.commit };
    }
    const newest =
      kind === "release" &&
      world.pushes.filter((p) => p.service === service && p.at < at).at(-1);
    return newest
      ? { ...request, commit: newest.commit, broken: newest.broken }
      : request;
  };
  let waiting: DemoRequest[] = [];
  for (const request of world.requests)
    if (request.cancelled !== undefined) add(request, null);
    else if (isApplication(services.get(request.service)!.template))
      waiting.push(request);
    else add(request, ready(request));
  let free = -Infinity;
  while (waiting.length) {
    const at = Math.max(free, Math.min(...waiting.map(ready)));
    const next = waiting
      .filter((request) => ready(request) <= at)
      .sort((a, b) => rank(a) - rank(b) || a.accepted - b.accepted)[0];
    waiting = waiting.filter((request) => request !== next);
    // After a push it first looks whether a release can start.
    const start = at + (next.trigger === "push" ? ownApp.looked * 1000 : 0);
    const run = add(found(next, at), start);
    // A request that stops halfway waits for a person, and the others go on.
    free = Math.min(run.end ?? Infinity, next.stops?.[0]?.at ?? Infinity);
    const wanted = ready(next);
    const first = runs.find(
      ({ taken, left }) => taken !== null && taken <= wanted && wanted < left,
    );
    Object.assign(run, { taken: at, left: free, behind: first?.service.name });
  }
  return runs;
}

/** Until this moment something is at work without a person. After it, the demo has no reason to hurry. */
export function busyUntil(runs: Run[]) {
  return Math.max(
    -Infinity,
    ...runs.map((run) => {
      if (run.start === null || run.request.refused !== undefined)
        return -Infinity;
      const last = run.scenes.at(-1);
      return (
        run.end ??
        (last?.to === Infinity
          ? (run.request.stops?.at(-1)?.at ?? -Infinity)
          : (last?.to ?? run.start))
      );
    }),
  );
}
/** What the clock of the demo says. It runs faster only while there is work to wait for, or a push to be seen. */
export function readClock(
  world: World,
  runs: Run[],
  real: number,
  next = -Infinity,
) {
  const { base, since, speed } = world.clock;
  const passed = Math.max(0, real - since);
  const busy = Math.max(busyUntil(runs), next);
  if (speed === 1 || busy <= base) return base + passed;
  const fast = base + passed * speed;
  return fast <= busy ? fast : busy + passed - (busy - base) / speed;
}

export type Stage =
  | "waiting"
  | "plan"
  | "working"
  | "stopped"
  | "done"
  | "failed"
  | "cancelled"
  | "refused";
/** Where a request is at one moment. It works for every moment, so a finished request can be seen again. */
export function stageAt(
  run: Run,
  at: number,
): { stage: Stage; scene?: Placed } {
  const { request, scenes, start, end } = run;
  if (request.cancelled !== undefined && at >= request.cancelled)
    return { stage: "cancelled" };
  if (request.refused !== undefined && at >= request.refused)
    return { stage: "refused" };
  if (start === null || at < start) return { stage: "waiting" };
  const scene = scenes.filter((p) => p.from <= at).at(-1);
  if (end !== null && at >= end)
    return { stage: request.broken ? "failed" : "done", scene };
  if (request.stops?.some((s) => s.at <= at && at < (s.on ?? Infinity)))
    return { stage: "stopped", scene };
  return { stage: scene && at >= scene.to ? "plan" : "working", scene };
}
export const isOver = (stage: Stage) =>
  ["done", "failed", "cancelled", "refused"].includes(stage);
const endOf = ({ request, end }: Run) =>
  request.cancelled ?? request.refused ?? end;

/** Seconds of work that are done, and how many there are in all. */
export function progressAt(run: Run, at: number) {
  const done = run.scenes.reduce(
    (sum, scene) =>
      at <= scene.from
        ? sum
        : sum +
          Math.min(
            scene.seconds,
            worked(scene.from, Math.min(at, scene.to), run.request.stops),
          ),
    0,
  );
  return { done, total: run.total };
}
/** The platform continues only where every step can look at what is already there. */
export function canStop(run: Run, at: number) {
  const { stage, scene } = stageAt(run, at);
  return stage === "working" && !!scene?.resumes;
}

/** A release that is only about the database. An app can also begin with one. */
const changesDatabase = ({ kind, database }: DemoRequest) =>
  kind === "release" && database !== undefined;
const iso = (moment: number) => new Date(moment).toISOString();
/** Until a plan is approved or a commit has answered, a new service is only a request. */
const before = ({ step }: Scene, { kind }: DemoRequest) =>
  step === "waiting_runner_approval" ||
  (step === "building" && kind === "create");
export function operationAt(run: Run, at: number): Operation {
  const { request, service } = run;
  const { stage, scene } = stageAt(run, at);
  const over = isOver(stage);
  const terraform = !isApplication(service.template);
  const early = stage === "waiting" || (!!scene && before(scene, request));
  const end = endOf(run);
  return {
    id: request.id,
    service_id: service.id,
    kind: request.kind,
    generation: request.generation,
    state: over
      ? ({ done: "succeeded", failed: "failed" }[stage as string] ??
        "cancelled")
      : early || scene?.step === "preparing"
        ? "accepted"
        : "running",
    accepted_at: iso(request.accepted),
    finished_at: over && end !== null ? iso(end) : null,
    execution_step: over
      ? "complete"
      : stage === "waiting"
        ? "accepted"
        : stage === "stopped"
          ? "reconciliation_required"
          : scene!.step,
    delivery_status: early ? (terraform ? "held" : "pending") : "delivered",
    dispatch_state: early && terraform ? "held" : "ready",
    delivery_attempts: early ? 0 : 1,
    delivery_error: null,
    workflow_id: run.start === null || early ? null : `service-${request.id}`,
    workflow_run_id: null,
    requested_source_commit:
      !terraform && scene && request.kind !== "delete"
        ? commitOf(service, request)
        : null,
    trigger: request.trigger ?? (changesDatabase(request) ? "database" : null),
    version_of: request.versionOf?.id ?? null,
    ...(request.database === undefined
      ? {}
      : { chosen_database: request.database?.name ?? null }),
    went_back: over && request.broken === "late",
  };
}

/** The demo makes every step happen, so it may show each of them. A real catalog knows less. */
export function statesAt(run: Run, at: number): Status[] {
  const { stage, scene } = stageAt(run, at);
  const states: Status[] = Array(6).fill("unknown");
  const steps = visibleSteps(run.request.kind, run.service.template);
  const current = scene ? steps.indexOf(scene.node) : 0;
  for (const [index, step] of steps.entries())
    if (index === 0 || stage === "done") states[step] = "complete";
    else if (stage === "cancelled" || stage === "refused") continue;
    else if (stage === "waiting") states[step] = "waiting";
    else if (index < current) states[step] = "complete";
    else if (index === current)
      states[step] =
        stage === "failed"
          ? "failed"
          : stage === "working"
            ? "active"
            : "waiting";
    else if (stage !== "failed") states[step] = "waiting";
  return states;
}

export type Entry = {
  time: number;
  who: string;
  text: string;
  node: number;
  /** The beginning of something, not a detail of it. */
  main?: boolean;
};
const named = (service: DemoService) => `${service.team}/${service.name}`;
function lastWords(run: Run, seconds: number) {
  const { request, service } = run;
  const name = named(service);
  if (request.broken === "late")
    return `${name}: the new version is not healthy. Bringing back the last good one`;
  if (request.broken)
    return `${name} was not released. The version from before keeps running`;
  if (request.kind === "delete")
    return `${name}: deleted after ${seconds} seconds. Its history stays`;
  if (request.kind === "release") {
    const how = !changesDatabase(request)
      ? "online"
      : request.database
        ? "online with its database"
        : "online without a database";
    return `${name}: version ${commitOf(service, request).slice(0, 12)} is ${how} after ${seconds} seconds`;
  }
  const [label, value] = outputsOf(service)[0] ?? [];
  return `${name}: finished after ${seconds} seconds. ${isApplication(service.template) ? value : `${label}: ${value}`}`;
}
/** Everything that was written until this moment, in the order in which it happened. */
export function logAt(run: Run, at: number): Entry[] {
  const { request, service, scenes, start, end } = run;
  const { kind, stops, approved, refused, cancelled } = request;
  const name = named(service);
  const log: Entry[] = [];
  const say = (
    time: number,
    who: string,
    text: string,
    node: number,
    main = false,
  ) => time <= at && log.push({ time, who, text, node, main });
  const asked = {
    create: "New service",
    release: changesDatabase(request)
      ? "Change of its database"
      : request.versionOf
        ? "Way back"
        : "Release",
    delete: "Deletion",
  };
  const commit = commitOf(service, request).slice(0, 12);
  const { trigger } = request;
  say(
    request.accepted,
    "API",
    `${asked[kind]} accepted${trigger === "push" ? ", after a push" : trigger ? ", by itself" : ""}`,
    0,
    true,
  );
  if (trigger === "push") {
    say(
      request.accepted,
      "Platform",
      `${name}: commit ${commit} was pushed to ${service.settings.branch}`,
      0,
    );
    say(request.accepted, "Platform", "Looking whether a release can start", 0);
  } else
    say(
      request.accepted,
      "API",
      trigger
        ? "Asked for in the moment in which the bad release was closed"
        : `Team ${service.team} may do this with ${service.name}`,
      0,
    );
  if (cancelled !== undefined)
    say(cancelled, "You", "Cancelled before anything was created", 0, true);
  if (start === null) return log;
  if (run.behind)
    say(
      request.accepted + PICKUP * 1000,
      "Platform",
      `One request after the other. ${run.behind} is at work`,
      0,
    );
  const source = isOwnApp(service.template)
    ? `commit ${commit} of ${service.settings.repository}`
    : `commit ${commit}`;
  say(
    start,
    "Platform",
    kind === "delete"
      ? `${name}: deleting`
      : kind === "release"
        ? `${name}: releasing ${changesDatabase(request) ? `the running version, ${request.database ? "with a database" : "without its database"}` : request.versionOf ? "an earlier version" : source}`
        : isApplication(service.template)
          ? `${name}: starting, ${service.template}, ${source}`
          : `${name}: starting, ${service.template}`,
    0,
  );
  for (const scene of scenes) {
    if (scene.gate)
      say(approved!, "You", "Plan approved, exactly this one", 2, true);
    say(scene.from, scene.who ?? "Platform", scene.say, scene.node, true);
    for (const [share, who, text] of scene.lines ?? [])
      say(
        after(scene.from, share * scene.seconds, stops),
        who,
        text,
        scene.node,
      );
    if (scene.step === "waiting_runner_approval")
      say(scene.to, "Platform", "Waiting for an operator to read it", 2);
  }
  if (refused !== undefined)
    say(refused, "You", "Plan refused. Nothing was created", 2, true);
  for (const { at: stopped, on } of stops ?? []) {
    const node = scenes.filter((p) => p.from <= stopped).at(-1)?.node ?? 0;
    say(stopped, "You", "Program stopped on purpose", node, true);
    say(
      stopped,
      "Platform",
      "Nothing is removed or repeated. A person has to continue",
      node,
    );
    if (on !== undefined) {
      say(on, "Platform", `${name}: continuing`, node, true);
      say(
        on,
        "Platform",
        "Every step looks first at what is already there",
        node,
      );
    }
  }
  if (end !== null)
    say(
      end,
      "Platform",
      lastWords(run, Math.round((end - start) / 1000)),
      scenes.at(-1)!.node,
      true,
    );
  // The order of things that are written in the same moment stays as it is.
  return log.sort((a, b) => a.time - b.time);
}

export type PartState =
  "planned" | "making" | "there" | "changing" | "removing" | "gone";
/** What exists of this service at one moment. */
export function partsAt(run: Run, at: number): (Part & { state: PartState })[] {
  const { kind, stops } = run.request;
  const [before, during, afterwards] = {
    create: ["planned", "making", "there"],
    release: ["there", "changing", "there"],
    delete: ["there", "removing", "gone"],
  }[kind] as PartState[];
  const states = new Map<string, PartState>();
  for (const scene of run.scenes)
    for (const [part, from, to] of scene.parts ?? [])
      if (at >= after(scene.from, to * scene.seconds, stops))
        states.set(part, afterwards);
      else if (at >= after(scene.from, from * scene.seconds, stops))
        states.set(part, during);
  return (
    partsOf(run.service)
      // A finished build is history. There is nothing to delete.
      .filter((part) => kind !== "delete" || part.id !== "build")
      .map((part) => ({ ...part, state: states.get(part.id) ?? before }))
  );
}

/** What has cost something until this moment: from the first work on AWS until everything is gone again. */
export function paidAt(runs: Run[], at: number): Paid[] {
  return runs.flatMap(({ request, service, scenes }) => {
    const since = scenes.find((scene) => !before(scene, request))?.from;
    if (request.kind !== "create" || since === undefined || since > at)
      return [];
    const end = runs.find(
      (run) => run.service.id === service.id && run.request.kind === "delete",
    )?.end;
    const { id, name, team, template, settings } = service;
    const kind = bundledTemplates.find((t) => t.name === template)!;
    return [
      {
        id,
        name,
        team,
        template,
        monthly: priceOf(kind, settings),
        since,
        until: end != null && end <= at ? end : null,
      },
    ];
  });
}

type Answer = {
  /** The request that brought it online. */
  generation: number;
  /** The version that answers. */
  commit: string;
  since: number;
};
/** Who answers at the address of a service at one moment, and since when. */
export function answerAt(
  runs: Run[],
  service: string,
  at: number,
): Answer | null {
  const changes = runs
    .filter((run) => run.service.id === service)
    .sort((a, b) => a.request.generation - b.request.generation)
    .flatMap(({ request, service: one, scenes }) =>
      scenes.flatMap(({ from, seconds, answers }) =>
        answers
          ? {
              at: after(from, answers[0] * seconds, request.stops),
              on: answers[1],
              generation: request.generation,
              commit: commitOf(one, request),
            }
          : [],
      ),
    )
    .filter((change) => change.at <= at);
  return changes.reduce<Answer | null>(
    (answer, { at: moment, on, ...now }) =>
      on ? { ...now, since: answer?.since ?? moment } : null,
    null,
  );
}

/** The database that an app uses. A request that is still at work, or that failed, has changed nothing. */
export function databaseAt(runs: Run[], service: string, at: number) {
  const chosen = runs
    .filter(
      (run) =>
        run.service.id === service &&
        run.request.database !== undefined &&
        stageAt(run, at).stage === "done",
    )
    .sort((a, b) => b.request.generation - a.request.generation)[0];
  return chosen?.request.database ?? null;
}
/** The apps that use a database, or will as soon as their open request is finished. */
export function usersOf(runs: Run[], database: string, at: number) {
  const apps = new Map(
    runs
      .filter(
        (run) =>
          run.request.database?.id === database &&
          run.request.accepted <= at &&
          !["failed", "cancelled"].includes(stageAt(run, at).stage) &&
          (stageAt(run, at).stage !== "done" ||
            databaseAt(runs, run.service.id, at)?.id === database),
      )
      .map(({ service }) => [service.id, service.name]),
  );
  for (const run of runs)
    if (run.request.kind === "delete" && stageAt(run, at).stage === "done")
      apps.delete(run.service.id);
  return [...apps]
    .map(([id, name]) => ({ id, name }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

const CHECK = 30_000;
export function serviceAt(
  runs: Run[],
  service: DemoService,
  at: number,
): Service {
  const mine = runs
    .filter((run) => run.service.id === service.id)
    .sort((a, b) => a.request.generation - b.request.generation);
  const last = mine.at(-1)!;
  const { stage } = stageAt(last, at);
  const answer = answerAt(runs, service.id, at);
  const end = endOf(last);
  const gone =
    last.request.kind === "delete" || ["cancelled", "refused"].includes(stage);
  const { repository, branch } = service.settings;
  return {
    id: service.id,
    name: service.name,
    team: service.team,
    template: service.template,
    environment: "dev",
    generation: last.request.generation,
    desired_state: gone ? "absent" : "present",
    // The catalog forgets the health when it accepts a new request.
    observed_health:
      stage === "done"
        ? last.request.kind === "delete"
          ? "absent"
          : "healthy"
        : null,
    observed_at: stage === "done" && end !== null ? iso(end) : null,
    health_check: answer
      ? {
          status: "healthy",
          checked_at: iso(
            answer.since + Math.floor((at - answer.since) / CHECK) * CHECK,
          ),
          since: iso(answer.since),
          generation: answer.generation,
        }
      : null,
    created_at: iso(mine[0].request.accepted),
    operation_id: last.request.id,
    source:
      typeof repository === "string" && typeof branch === "string"
        ? { repository, branch }
        : null,
    every_push: isOwnApp(service.template)
      ? service.everyPush !== undefined
      : null,
    ...(isOwnApp(service.template)
      ? { database: databaseAt(runs, service.id, at) }
      : {}),
    ...(service.template === DATABASE
      ? { used_by: usersOf(runs, service.id, at) }
      : {}),
  };
}

/** The larger steps for the timeline. The log has the details. */
export function eventsAt(run: Run, at: number): JourneyEvent[] {
  const { stage } = stageAt(run, at);
  const log = logAt(run, at);
  const main = log.filter((entry) => entry.main);
  return main.map((entry, index) => {
    const next = main[index + 1]?.time ?? Infinity;
    const details = log.filter(
      (e) => !e.main && e.time >= entry.time && e.time < next,
    );
    const newest = index === main.length - 1;
    return {
      id: `${run.request.id}:${index}`,
      time: iso(entry.time),
      title: entry.text,
      detail: details.at(-1)?.text ?? entry.who,
      node: entry.node,
      status: !newest
        ? "complete"
        : stage === "working"
          ? "active"
          : stage === "done"
            ? "complete"
            : stage === "failed"
              ? "failed"
              : stage === "cancelled" || stage === "refused"
                ? "unknown"
                : "waiting",
      source: "demo",
    };
  });
}

/** The same records that the API keeps of a finished request. */
export function evidenceAt(run: Run, at: number): OperationEvidence {
  const { request, service } = run;
  const { stage } = stageAt(run, at);
  const operation = operationAt(run, at);
  const records: OperationEvidence["records"] = [];
  const add = (
    key: string,
    label: string,
    value: string,
    kind: OperationEvidence["records"][number]["kind"],
    node: number | null = null,
    recorded_at: string | null = null,
  ) =>
    records.push({
      id: `${request.id}:${key}`,
      label,
      value,
      kind,
      node,
      recorded_at,
      href: null,
    });
  add(
    "acceptance",
    "Request acceptance",
    "accepted",
    "catalog",
    0,
    operation.accepted_at,
  );
  if (operation.finished_at)
    add(
      "outcome",
      "Recorded outcome",
      operation.state,
      "catalog",
      5,
      operation.finished_at,
    );
  const reason = {
    failed: brokenReason(service, request.broken),
    cancelled: "Cancelled before anything was created.",
    refused: "The plan was refused in the demo.",
  }[stage as string];
  if (reason)
    add("reason", "Reason", reason, "catalog", 5, operation.finished_at);
  // The way back names from the beginning why it is needed.
  else if (request.trigger === "return")
    add(
      "reason",
      "Reason",
      brokenReason(service, "late"),
      "catalog",
      5,
      operation.accepted_at,
    );
  if (stage === "done" && request.kind !== "delete") {
    if (isApplication(service.template)) {
      add(
        "application_revision",
        "Recorded application revision",
        revisionOf(service, request),
        "reference",
      );
      add(
        "image_digest",
        "Recorded image digest",
        digestOf(service, request),
        "reference",
      );
    }
    outputsOf(service).forEach(([label, value], i) =>
      add(`output_${i}`, label, value, "output", 5),
    );
  }
  return {
    operation_id: request.id,
    service_id: service.id,
    generation: request.generation,
    observed_at: iso(at),
    coverage: "catalog_summary",
    records,
  };
}

/** What the example service answers. An own app stays the secret of its developer, since the demo cannot run it. */
export function pageAt(runs: Run[], service: DemoService, at: number) {
  const answer = answerAt(runs, service.id, at);
  if (!answer) return null;
  return {
    version: answer.commit.slice(0, 7),
    body: isOwnApp(service.template)
      ? null
      : JSON.stringify(
          {
            generation: answer.generation,
            service_id: service.id,
            version: answer.commit,
          },
          null,
          2,
        ),
    address: addressOf(service),
  };
}
