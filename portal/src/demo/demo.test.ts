import { afterEach, describe, expect, it, vi } from "vitest";
import creation from "../../../evidence/aws-install/portal-request-check.json";
import another from "../../../evidence/aws-install/portal-release-check.json";
import connection from "../../../evidence/aws-install/app-database-check.json";
import brought from "../../../evidence/aws-install/push-check.json";
import others from "../../../evidence/aws-install/other-kinds-check.json";
import queued from "../../../evidence/aws-install/queue-check.json";
import {
  isCancellable,
  isChangeable,
  isGone,
  operationStatus,
  visibleSteps,
} from "../domain";
import { entrance } from "../entry";
import { ownApp, removed } from "../facts";
import { seemsHealthy } from "../health";
import { requestSentence } from "../summary";
import { bundledTemplates, startingDraft, readSettings } from "../templates";
import {
  answerAt,
  canStop,
  databaseAt,
  eventsAt,
  evidenceAt,
  logAt,
  operationAt,
  pageAt,
  partsAt,
  progressAt,
  readClock,
  runsOf,
  serviceAt,
  stageAt,
  statesAt,
  usersOf,
} from "./run";
import { settle, waitingPush } from "./automatic";
import { outputsOf, scenesOf, PICKUP, timingOf } from "./script";
import { outcomeOf } from "./format";
import { guideOf } from "./guide";
import {
  agentAsks,
  change,
  create,
  decide,
  decideProposal,
  everyPush,
  goOn,
  isExample,
  newId,
  newWorld,
  push,
  stop,
  chooseDatabase,
} from "./world";
import type { World } from "./world";

const T = Date.parse("2026-12-26T12:00:00Z");
const s = (seconds: number) => T + seconds * 1000;
const settingsOf = (template: string) => {
  const kind = bundledTemplates.find((t) => t.name === template)!;
  return readSettings(kind, {
    ...startingDraft(kind),
    ...(template === "own-app"
      ? { repository: "tejas-ae/idp-example-app", health_path: "/healthz" }
      : {}),
  })!;
};
/** Nothing but the one service that a test is about. */
const empty: World = {
  ...newWorld(T),
  services: [],
  requests: [],
  pushes: [],
};
const asked = (template: string, from = empty, now = T, name = "hello") =>
  create(from, now, {
    name,
    team: "platform",
    template,
    settings: settingsOf(template),
  });
const own = (world: World) => world.services[0].id;
const run = (world: World, kind?: string) =>
  runsOf(world)
    .filter(
      (r) => r.service.id === own(world) && (!kind || r.request.kind === kind),
    )
    .at(-1)!;
const approve = (world: World, seconds: number) =>
  decide(world, s(seconds), world.requests.at(-1)!.id, "approved");
/** A finished service, and the moment from which something else can happen to it. */
function finished(template: string) {
  let world = asked(template);
  if (run(world).end === null) world = approve(world, 60);
  return { world, end: run(world).end! };
}
/** A second version was released, and then somebody wants the first one back. */
function goneBack(world: World, end: number) {
  const [first] = world.requests;
  const second = change(world, end, own(world), "release");
  const from = run(second).end! + 1000;
  return {
    from,
    world: change(second, from, own(world), "release", {
      versionOf: { id: first.id, generation: 1 },
    }),
  };
}
/** The one that the example team has from the beginning. */
const teamDatabase = (() => {
  const [{ id, name }] = newWorld(T).services.filter(
    (one) => one.template === "postgres-database",
  );
  return { id, name };
})();
const ascending = (values: number[]) => [...values].sort((a, b) => a - b);
const kinds = bundledTemplates.map((t) => t.name);
const web = ["python-http", "own-app"];

describe("The seconds of the demo", () => {
  const seconds = (world: World, kind?: string) => {
    const { service, request } = run(world, kind);
    return scenesOf(service, request).map((scene) => scene.seconds);
  };
  it("are those of the recorded runs on AWS", () => {
    const measured = (steps: { seconds: number }[]) =>
      steps.map((step) => step.seconds);
    // The report counts the workflow and its infrastructure as one step.
    const [workflow, runner, ...rest] = seconds(asked("python-http"));
    expect([workflow + runner, ...rest]).toEqual(measured(creation.steps));
    const [tryOut, flow, infrastructure, ...others] = seconds(asked("own-app"));
    expect([tryOut, flow + infrastructure, ...others]).toEqual(
      measured(brought.create.steps),
    );
    for (const [template, steps] of [
      ["python-http", another.release.steps],
      // The first seconds of a push are the look whether a release can start.
      ["own-app", brought.good_push.steps.slice(1)],
    ] as const) {
      const { world, end } = finished(template);
      expect(
        seconds(change(world, end, own(world), "release")),
        template,
      ).toEqual(measured(steps));
      expect(seconds(change(world, end, own(world), "delete"))).toEqual(
        removed.parts.map((part) => part.seconds),
      );
    }
    // An app gets a database and gives it back. What takes no whole second is part of the step after it.
    const app = finished("own-app");
    const connected = chooseDatabase(
      app.world,
      app.end,
      own(app.world),
      teamDatabase,
    );
    expect(seconds(connected)).toEqual(
      measured(connection.connect.steps).filter(Boolean),
    );
    const ended = chooseDatabase(
      connected,
      run(connected).end!,
      own(connected),
      null,
    );
    // The user is locked after the result is on record.
    expect(seconds(ended)).toEqual(
      measured(connection.without_the_database.steps).slice(0, 4),
    );
    const { world, end } = finished("python-http");
    const closed = change(world, end, own(world), "release", {
      broken: "early",
    });
    const back = run(goneBack(world, end).world);
    expect(back.scenes.map((scene) => scene.seconds)).toEqual(
      measured(brought.earlier_version_by_hand.steps),
    );
    expect(PICKUP + run(closed).total).toBe(another.closed_release.seconds);
  });
  it("are those of the approved plans of all other kinds", () => {
    const { bucket, machine, database } = others;
    const measured: Record<string, [created: number, removed: number]> = {
      "message-queue": [
        queued.create.seconds_from_the_start_of_the_apply,
        queued.delete.seconds_from_the_start_of_the_apply,
      ],
      "storage-bucket": [
        bucket.create.seconds_from_the_start_of_the_apply,
        bucket.delete.seconds_of_the_last_apply,
      ],
      "virtual-machine": [
        machine.create.seconds_from_the_start_of_the_apply,
        machine.delete.seconds_from_the_start_of_the_apply,
      ],
      "postgres-database": [
        database.create.seconds_from_the_start_of_the_apply,
        database.delete.seconds_from_the_start_of_the_apply,
      ],
    };
    const rest = kinds.filter((kind) => !web.includes(kind));
    expect(Object.keys(measured).sort()).toEqual([...rest].sort());
    for (const template of rest) {
      const { world, end } = finished(template);
      const removal = change(world, end, own(world), "delete");
      const approved = approve(removal, 2000);
      expect(
        [(end - s(60)) / 1000, (run(approved).end! - s(2000)) / 1000],
        template,
      ).toEqual(measured[template]);
    }
  });
  it("say where they come from, and when they are only an estimate", () => {
    for (const template of kinds) {
      const { service, request } = run(asked(template));
      const { report, steps } = timingOf(service, request);
      expect(report, template).toMatch(/^evidence\/aws-install\/.*\.json$/);
      expect(steps).toBe(web.includes(template));
      // Somebody can add a kind before it has run on AWS.
      const added = { ...service, template: "another-kind" };
      expect(timingOf(added, request).report).toBeNull();
      expect(scenesOf(added, request).at(-1)!.seconds).toBeGreaterThan(0);
    }
  });
});

describe.each(kinds)("From the request to the result: %s", (template) => {
  it("takes every step in order, and nothing is written ahead of its time", () => {
    const { world, end } = finished(template);
    const one = run(world);
    const steps = visibleSteps("create", template);
    expect([...new Set([0, ...one.scenes.map((p) => p.node)])]).toEqual(steps);
    let complete = 0;
    for (let at = T; at <= end + 1000; at += 1000) {
      const states = statesAt(one, at);
      const now = steps.filter((step) => states[step] === "complete").length;
      expect(now).toBeGreaterThanOrEqual(complete);
      complete = now;
      const log = logAt(one, at);
      expect(log.every((entry) => entry.time <= at)).toBe(true);
      expect(log.map((e) => e.time)).toEqual(ascending(log.map((e) => e.time)));
    }
    expect(complete).toBe(steps.length);
    for (const { lines = [], parts = [], node } of one.scenes) {
      expect(steps).toContain(node);
      const shares = lines.map(([share]) => share);
      expect(shares).toEqual(ascending(shares));
      for (const share of [...shares, ...parts.flatMap(([, a, b]) => [a, b])])
        expect(share >= 0 && share < 1).toBe(true);
    }
  });
  it("creates every part once, and a deletion leaves none of them", () => {
    const { world, end } = finished(template);
    const state = (at: number, one = run(world)) => [
      ...new Set(partsAt(one, at).map((part) => part.state)),
    ];
    expect(state(T)).toEqual(["planned"]);
    expect(state(end)).toEqual(["there"]);
    let removal = change(world, end, own(world), "delete");
    if (run(removal).end === null) removal = approve(removal, 2000);
    const last = run(removal);
    expect(state(end, last)).toEqual(["there"]);
    expect(state(last.end!, last)).toEqual(["gone"]);
    expect(operationStatus(operationAt(last, last.end!)).label).toBe("Deleted");
    expect(answerAt(runsOf(removal), own(removal), last.end!)).toBeNull();
    expect(logAt(last, last.end!).at(-1)!.text).toContain("deleted after");
  });
  it("tells what can be used, only when it is finished and never by a real name", () => {
    const { world, end } = finished(template);
    const outputs = (at: number) =>
      evidenceAt(run(world), at).records.filter((r) => r.kind === "output");
    expect(outputs(end - 1000)).toEqual([]);
    expect(outputs(end).length).toBeGreaterThan(0);
    for (const [, value] of outputsOf(world.services[0]))
      if (/^https?:|\.(com|net|org|io)\b/.test(value))
        expect(new URL(value).hostname).toMatch(/\.example$/);
  });
});

describe("What the portal says about a request in the demo", () => {
  const labels = (world: World, until: number, kind?: string) => {
    const seen: string[] = [];
    for (let at = T; at <= until; at += 1000) {
      const { label } = operationStatus(operationAt(run(world, kind), at));
      if (seen.at(-1) !== label) seen.push(label);
    }
    return seen;
  };
  it("is what the live portal says in the same situation", () => {
    const { world, end } = finished("python-http");
    expect(labels(world, end)).toEqual([
      "Accepted",
      "Starting",
      "Running",
      "Completed",
    ]);
    const release = change(world, end, own(world), "release");
    expect(labels(release, run(release).end!)).toEqual([
      "Waiting to be released",
      "Releasing",
      "Completed",
    ]);
    const removal = change(world, end, own(world), "delete");
    expect(labels(removal, run(removal).end!)).toEqual([
      "Waiting to be deleted",
      "Deleting",
      "Deleted",
    ]);
    const app = finished("own-app");
    expect(labels(app.world, app.end)).toEqual([
      "Accepted",
      "Building",
      "Starting",
      "Running",
      "Completed",
    ]);
  });
  it("lets a request be cancelled only before the work begins", () => {
    const world = asked("python-http");
    const at = (seconds: number) =>
      isCancellable(operationAt(run(world), s(seconds)));
    expect([at(0), at(PICKUP - 1), at(PICKUP)]).toEqual([true, true, false]);
    const cancelled = decide(world, s(2), run(world).request.id, "cancelled");
    const operation = operationAt(run(cancelled), s(3));
    expect(isGone(operation)).toBe(true);
    expect(run(cancelled).scenes).toEqual([]);
    const log = logAt(run(cancelled), s(9999));
    expect(new Set(log.map((e) => e.who))).toEqual(new Set(["API", "You"]));
    expect(log.at(-1)!.text).toBe("Cancelled before anything was created");
  });
  it("keeps the timeline short and the log complete", () => {
    const { world, end } = finished("python-http");
    const events = eventsAt(run(world), end);
    expect(events.length).toBeLessThan(logAt(run(world), end).length / 2);
    expect(new Set(events.map((e) => e.id)).size).toBe(events.length);
    expect(events.every((e) => e.status === "complete")).toBe(true);
    expect(eventsAt(run(world), s(60)).at(-1)!.status).toBe("active");
  });
});

describe("The visitor as the operator", () => {
  it("has to approve the plan before anything is created", () => {
    const world = asked("message-queue");
    const waiting = run(world);
    expect(waiting.end).toBeNull();
    const later = s(3600);
    expect(stageAt(waiting, later).stage).toBe("plan");
    expect(operationStatus(operationAt(waiting, later)).label).toBe(
      "Awaiting operator",
    );
    expect(partsAt(waiting, later).every((p) => p.state === "planned")).toBe(
      true,
    );
    const log = logAt(waiting, later).map((entry) => entry.text);
    expect(log).toContain("+ aws_sqs_queue.messages");
    expect(log).toContain("Plan: 2 to add, 0 to change, 0 to destroy");
    // The approval stands in the log before the work that it allows.
    const approved = approve(world, 3600);
    const words = logAt(run(approved), s(7200)).map((entry) => entry.text);
    const at = (text: string) => words.findIndex((w) => w.startsWith(text));
    expect(at("Plan approved")).toBeGreaterThan(at("Plan: 2 to add"));
    expect(at("Applying exactly this plan: 2 resources")).toBe(
      at("Plan approved") + 1,
    );
  });
  it("hears that a bucket is empty before anything of it is removed", () => {
    const { world, end } = finished("storage-bucket");
    const removal = approve(change(world, end, own(world), "delete"), 1000);
    const one = run(removal);
    const words = logAt(one, one.end!).map((entry) => entry.text);
    const at = (text: string) => words.findIndex((w) => w.includes(text));
    const order = [
      "Plan: 0 to add",
      "The bucket is empty",
      "Plan approved",
      "Asked once more",
      " deleted",
    ].map(at);
    expect(order).not.toContain(-1);
    expect(order).toEqual(ascending(order));
    // Nothing is at work on it before the second answer.
    const asked = logAt(one, one.end!)[at("Asked once more")].time;
    expect(partsAt(one, asked).every((p) => p.state === "there")).toBe(true);
    const queue = finished("message-queue");
    const other = change(queue.world, queue.end, own(queue.world), "delete");
    expect(JSON.stringify(run(other).scenes)).not.toContain("bucket");
  });
  it("can refuse it, and then nothing was created", () => {
    const world = asked("storage-bucket");
    const refused = decide(world, s(90), run(world).request.id, "refused");
    const operation = operationAt(run(refused), s(91));
    expect(isGone(operation)).toBe(true);
    const reason = evidenceAt(run(refused), s(91)).records.find((r) =>
      r.id.endsWith(":reason"),
    )!.value;
    expect(requestSentence(operation, [], [], reason)).toContain(
      "did not approve this request",
    );
    expect(partsAt(run(refused), s(91))[0].state).toBe("planned");
  });
});

describe("One web service after the other", () => {
  const starts = (world: World) =>
    Object.fromEntries(
      runsOf(world).map((r) => [
        r.service.name + " " + r.request.kind,
        (r.start! - T) / 1000,
      ]),
    );
  it("says who is at work at that moment, and not who comes next", () => {
    let world = asked("python-http", empty, T, "first");
    world = asked("python-http", world, s(20), "second");
    world = asked("python-http", world, s(30), "third");
    const third = runsOf(world).find((r) => r.service.name === "third")!;
    expect(third.behind).toBe("first");
  });
  it("lets the second one wait and says for whom, but no other kind", () => {
    let world = asked("python-http", empty, T, "first");
    world = asked("python-http", world, s(20), "second");
    world = asked("message-queue", world, s(30), "queue");
    const begin = starts(world);
    expect(begin["queue create"]).toBe(30 + PICKUP);
    expect(begin["second create"]).toBe(PICKUP + 419);
    const second = runsOf(world).find((r) => r.service.name === "second")!;
    expect(logAt(second, s(60)).at(-1)!.text).toContain("first is at work");
    expect(operationStatus(operationAt(second, s(60))).label).toBe("Accepted");
  });
  it("takes a deletion first, then a release, then something new", () => {
    let { world, end } = finished("python-http");
    const at = end + 1000;
    world = asked("python-http", world, at, "busy");
    world = asked("python-http", world, at + 9000, "new");
    const old = world.services.at(-1)!.id;
    world = change(world, at + 10_000, old, "delete");
    const begin = starts(world);
    expect(begin["hello delete"]).toBeLessThan(begin["new create"]);
    expect(begin["busy create"]).toBeLessThan(begin["hello delete"]);
  });
  it("never moves what has already begun", () => {
    let world = asked("python-http", empty, T, "first");
    const before = run(world);
    for (let i = 1; i < 6; i++)
      world = asked("python-http", world, s(i * 60), `later-${i}`);
    const first = runsOf(world).find((r) => r.service.name === "first")!;
    expect(first.start).toBe(before.start);
    expect(first.end).toBe(before.end);
    // Nobody works on two of them at once.
    const spans = runsOf(world).sort((a, b) => a.start! - b.start!);
    for (let i = 1; i < spans.length; i++)
      expect(spans[i].start!).toBeGreaterThanOrEqual(spans[i - 1].end!);
  });
});

describe("While a new version is released", () => {
  it("the address always answers, first as the old version and then as the new one", () => {
    const { world, end } = finished("python-http");
    const release = change(world, end + 60_000, own(world), "release");
    const runs = runsOf(release);
    const seen: number[] = [];
    for (let at = end; at < run(release).end! + 60_000; at += 500) {
      const answer = answerAt(runs, own(release), at);
      expect(answer, `${(at - end) / 1000} seconds`).not.toBeNull();
      if (seen.at(-1) !== answer!.generation) seen.push(answer!.generation);
    }
    expect(seen).toEqual([1, 2]);
    const page = (at: number) => pageAt(runs, release.services[0], at)!.body!;
    expect(JSON.parse(page(end)).version).not.toBe(
      JSON.parse(page(run(release).end!)).version,
    );
  });
  it.each(web)(
    "a broken one changes nothing and can be repeated: %s",
    (kind) => {
      const { world, end } = finished(kind);
      const broken = change(world, end + 1000, own(world), "release", {
        broken: "early",
      });
      const one = run(broken);
      const operation = operationAt(one, one.end!);
      expect(operationStatus(operation).label).toBe("Failed");
      expect(isChangeable(operation)).toBe(true);
      expect(statesAt(one, one.end!)[3]).toBe("failed");
      const service = serviceAt(runsOf(broken), broken.services[0], one.end!);
      expect(service.health_check!.generation).toBe(1);
      const words = logAt(one, one.end!).map((entry) => entry.text);
      expect(words.join()).not.toMatch(/branch says|Argo CD/);
      const again = change(broken, one.end! + 1000, own(broken), "release");
      expect(
        answerAt(runsOf(again), own(again), run(again).end!),
      ).toMatchObject({
        generation: 3,
      });
    },
  );
});

describe("Going back to an earlier version", () => {
  it.each(web)("takes its image and builds nothing: %s", (template) => {
    const { world, end } = finished(template);
    const { world: back, from } = goneBack(world, end);
    const one = run(back);
    const until = one.end!;
    expect(one.scenes.map((scene) => scene.step)).not.toContain("building");
    expect(
      logAt(one, until)
        .map((e) => e.text)
        .join(),
    ).not.toMatch(/Pushed/);
    const image = (generation: number) =>
      evidenceAt(
        runsOf(back).find((r) => r.request.generation === generation)!,
        until,
      ).records.find((r) => r.id.endsWith(":image_digest"))!.value;
    expect(image(3)).toBe(image(1));
    expect(image(2)).not.toBe(image(1));
    const operation = operationAt(one, until);
    expect(operation.version_of).toBe(world.requests[0].id);
    expect(operation.requested_source_commit).toBe(
      operationAt(runsOf(back)[0], until).requested_source_commit,
    );
    expect(requestSentence(operation, [], [])).toContain("is online again");
    const labels = [from, from + 9000, from + 30_000].map(
      (at) => operationStatus(operationAt(one, at)).label,
    );
    expect(labels).toEqual(["Waiting to go back", "Going back", "Going back"]);
    // Every step that is shown gets its turn, and none of them loses it again.
    let complete = 0;
    for (let at = from; at <= until; at += 1000) {
      const now = statesAt(one, at).filter((s) => s === "complete").length;
      expect(now).toBeGreaterThanOrEqual(complete);
      complete = now;
    }
    expect(complete).toBe(5);
  });
  it("answers the whole time, and says in the end which version it is", () => {
    const { world, end } = finished("python-http");
    const { world: back } = goneBack(world, end);
    const runs = runsOf(back);
    const seen: string[] = [];
    for (let at = end; at <= run(back).end!; at += 500) {
      const answer = answerAt(runs, own(back), at);
      expect(answer).not.toBeNull();
      if (seen.at(-1) !== answer!.commit) seen.push(answer!.commit);
    }
    expect(seen).toHaveLength(3);
    expect(seen[2]).toBe(seen[0]);
    const [before, after] = [end, run(back).end!].map((at) =>
      JSON.parse(pageAt(runs, back.services[0], at)!.body!),
    );
    expect(after.version).toBe(before.version);
    expect(after.generation).toBe(3);
  });
});

/** The same demo later, with everything that the platform has done by itself. */
const later = (world: World, at: number) => settle(world, at).world;
const DAY = 86_400_000;
/** An app that follows its branch. The next look at the branch is 50 seconds away. */
function following() {
  const { world, end } = finished("own-app");
  const from = Math.ceil(end / 60_000) * 60_000 + 10_000;
  return { world: everyPush(world, from, own(world), true), from };
}
const runsOfMine = (world: World) =>
  runsOf(world).sort((a, b) => a.request.generation - b.request.generation);

describe("The switch for every push", () => {
  it("belongs to an app with a branch, and keeps its position", () => {
    const { world, end } = finished("own-app");
    const at = (one: World) =>
      serviceAt(runsOf(one), one.services[0], end).every_push;
    expect(at(world)).toBe(false);
    const on = everyPush(world, end, own(world), true);
    expect(at(on)).toBe(true);
    // Whoever switches it on twice changes nothing.
    expect(everyPush(on, end + 5000, own(world), true)).toEqual(on);
    expect(at(everyPush(on, end, own(world), false))).toBe(false);
    const { world: other } = finished("python-http");
    expect(at(other)).toBeNull();
  });
  it("lets nothing happen while it is off, and then takes the newest commit", () => {
    const { world, end } = finished("own-app");
    const pushed = push(push(world, end, own(world)), end + 1000, own(world));
    expect(later(pushed, end + DAY)).toBe(pushed);
    const waiting = waitingPush(pushed, runsOf(pushed), pushed.services[0].id)!;
    expect(waiting).toMatchObject({ push: pushed.pushes[1], at: null });
    const on = everyPush(pushed, end + DAY, own(world), true);
    const [, release, ...more] = runsOfMine(later(on, end + 2 * DAY));
    expect(more).toEqual([]);
    expect(release.request.commit).toBe(pushed.pushes[1].commit);
    expect(release.request.accepted - end - DAY).toBeLessThanOrEqual(60_000);
  });
});

describe("A push", () => {
  it("is seen within a minute and becomes exactly one release", () => {
    const { world, from } = following();
    const pushed = push(world, from, own(world));
    const seen = from + 50_000;
    expect(waitingPush(pushed, runsOf(pushed), pushed.services[0].id)!.at).toBe(
      seen,
    );
    expect(later(pushed, seen - 1)).toBe(pushed);
    const after = later(pushed, seen);
    const [, release] = runsOfMine(after);
    expect(release.request).toMatchObject({
      trigger: "push",
      accepted: seen,
      commit: pushed.pushes[0].commit,
    });
    // It is not tried twice, however long somebody waits.
    expect(later(pushed, from + DAY)).toEqual(after);
    expect(waitingPush(after, runsOf(after), after.services[0].id)).toBeNull();
    const operation = operationAt(release, release.end!);
    expect(operation.requested_source_commit).toBe(pushed.pushes[0].commit);
    expect(operationStatus(operation).label).toBe("Completed");
    // Like the real catalog, it names the commit of a request only when it is built.
    expect(operationAt(release, seen).requested_source_commit).toBeNull();
    const words = logAt(release, seen).map((entry) => entry.text);
    expect(words).toEqual([
      "Release accepted, after a push",
      `platform/hello: commit ${pushed.pushes[0].commit.slice(0, 12)} was pushed to main`,
      "Looking whether a release can start",
    ]);
    const running = operationAt(release, seen + 60_000);
    expect(requestSentence(running, [], [])).toContain(
      "A push started this release.",
    );
  });
  it("takes the seconds of the recorded pushes", () => {
    const measured = (steps: { seconds: number }[]) =>
      steps.map((step) => step.seconds);
    const { world, from } = following();
    const [look, ...rest] = measured(brought.good_push.steps);
    const [, good] = runsOfMine(
      later(push(world, from, own(world)), from + DAY),
    );
    expect(ownApp.looked).toBe(look);
    expect((good.start! - good.request.accepted) / 1000).toBe(look);
    expect(good.scenes.map((scene) => scene.seconds)).toEqual(rest);
    const [, bad, back] = runsOfMine(
      later(push(world, from, own(world), "late"), from + DAY),
    );
    expect(bad.scenes.map((scene) => scene.seconds)).toEqual(
      measured(brought.broken_push.steps.slice(1)),
    );
    expect(back.scenes.map((scene) => scene.seconds)).toEqual(
      measured(brought.way_back.steps),
    );
  });
  it("leaves out older commits, also those that came during a release", () => {
    const { world, from } = following();
    let next = push(world, from, own(world));
    next = push(next, from + 20_000, own(world));
    // The platform is at work now, so these two have to wait for the next look.
    next = push(next, from + 90_000, own(world));
    next = push(next, from + 100_000, own(world));
    const [, first, second, ...more] = runsOfMine(later(next, from + DAY));
    expect(more).toEqual([]);
    expect(first.request.commit).toBe(next.pushes[1].commit);
    expect(second.request.commit).toBe(next.pushes[3].commit);
    expect(second.request.accepted).toBeGreaterThanOrEqual(first.end!);
  });
  it("that comes in the same moment as a look waits for the next one", () => {
    const { world, from } = following();
    const look = from + 50_000;
    const first = later(push(world, from, own(world)), look);
    const second = push(first, look, own(world));
    const [, one, two] = runsOfMine(later(second, from + DAY));
    expect(one.request.commit).toBe(second.pushes[0].commit);
    expect(two.request.commit).toBe(second.pushes[1].commit);
    const alone = push(world, look, own(world));
    const waiting = waitingPush(alone, runsOf(alone), alone.services[0].id)!;
    expect(waiting.at).toBe(look + 60_000);
  });
  it("goes before a new service, and after every other change", () => {
    const { world, from } = following();
    const app = own(world);
    const second = asked("python-http", world, from, "second");
    const busy = asked("python-http", second, from + 1000, "third");
    const pushed = push(busy, from + 2000, app);
    const waiting = waitingPush(pushed, runsOf(pushed), pushed.services[2].id)!;
    expect(waiting.behind).toBe("second");
    const order = (one: World) =>
      runsOf(later(one, from + DAY))
        .filter((r) => r.request.accepted >= from)
        .sort((a, b) => a.start! - b.start!)
        .map((r) => `${r.service.name} ${r.request.kind}`);
    expect(order(pushed)).toEqual([
      "second create",
      "hello release",
      "third create",
    ]);
    // A service from yesterday that nobody needs any more.
    const old = { ...busy.services[0], id: "old", name: "old" };
    const [created] = finished("python-http").world.requests;
    const past = { ...created, id: "o", service: "old", accepted: T - DAY };
    const more = {
      ...pushed,
      services: [...pushed.services, old],
      requests: [...pushed.requests, past],
    };
    expect(order(change(more, from + 3000, "old", "delete"))).toEqual([
      "second create",
      "old delete",
      "hello release",
      "third create",
    ]);
  });
  it("is also what a release by hand takes, and then it is done", () => {
    const { world, from } = following();
    const app = own(world);
    const pushed = push(world, from, app);
    const byHand = change(pushed, from + 1000, app, "release");
    // Another one comes before the platform begins, so this is the newest.
    const newer = push(byHand, from + 2000, app);
    expect(waitingPush(newer, runsOf(newer), newer.services[0].id)).toBeNull();
    const [, release, ...more] = runsOfMine(later(newer, from + DAY));
    expect(more).toEqual([]);
    expect(release.request.trigger).toBeUndefined();
    expect(release.request.commit).toBe(newer.pushes[1].commit);
  });
  it("is written by the demo when somebody releases without one", () => {
    const { world, from } = following();
    const app = own(world);
    const options = { broken: "early" } as const;
    const release = change(world, from, app, "release", options);
    expect(release.pushes).toMatchObject([{ at: from, broken: "early" }]);
    const [, closed] = runsOfMine(release);
    expect(stageAt(closed, closed.end!).stage).toBe("failed");
    const again = change(release, closed.end!, app, "release");
    expect(again.pushes).toHaveLength(2);
    // The web service of the platform has no branch that belongs to somebody.
    const { world: other, end } = finished("python-http");
    expect(change(other, end, own(other), "release").pushes).toEqual([]);
  });
});

describe("A version that is broken", () => {
  const kinds = ["early", "late"] as const;
  it.each(kinds)("is tried once, and the next push again: %s", (broken) => {
    const { world, from } = following();
    const app = own(world);
    const first = later(push(world, from, app, broken), from + DAY);
    expect(first.requests).toHaveLength(broken === "late" ? 3 : 2);
    const next = later(push(first, from + DAY, app), from + 2 * DAY);
    expect(next.requests).toHaveLength(first.requests.length + 1);
    const last = runsOfMine(next).at(-1)!;
    expect(stageAt(last, last.end!).stage).toBe("done");
  });
  it("never becomes what somebody is sent to", () => {
    const { world, from } = following();
    let next = push(world, from, own(world));
    next = push(next, from + 600_000, own(world), "early");
    next = push(next, from + 1_200_000, own(world), "late");
    next = push(next, from + 2_400_000, own(world));
    const until = from + 3_600_000;
    const runs = runsOf(later(next, until));
    const seen: string[] = [];
    for (let at = from; at < until; at += 500) {
      const answer = answerAt(runs, own(world), at);
      expect(answer, `${(at - from) / 1000} seconds`).not.toBeNull();
      if (seen.at(-1) !== answer!.commit) seen.push(answer!.commit);
    }
    expect(seen.slice(1)).toEqual([
      next.pushes[0].commit,
      next.pushes[3].commit,
    ]);
  });
  it("is taken back by the platform when only the cluster notices it", () => {
    const { world, from } = following();
    const [first] = world.requests;
    const next = later(push(world, from, own(world), "late"), from + DAY);
    const [, bad, back] = runsOfMine(next);
    // One of the two is always on record, and nothing comes between them.
    expect(back.request).toMatchObject({
      trigger: "return",
      accepted: bad.end,
      versionOf: { id: first.id, generation: 1 },
    });
    expect(back.start).toBe(bad.end);
    const closed = operationAt(bad, bad.end!);
    expect(closed).toMatchObject({ state: "failed", went_back: true });
    expect(operationStatus(closed).label).toBe("Taken back");
    const states = statesAt(bad, bad.end!);
    expect([states[3], states[4], states[5]]).toEqual([
      "complete",
      "failed",
      "unknown",
    ]);
    const why = (at: number, one = back) =>
      evidenceAt(one, at).records.find((r) => r.id.endsWith(":reason"))!.value;
    const reason = why(bad.end!, bad);
    expect(reason).toBe(brought.broken_push.reason);
    expect(requestSentence(closed, [], [], reason)).toContain(
      "The version from before came back.",
    );
    // The way back says from its beginning why it is needed.
    const during = operationAt(back, bad.end! + 10_000);
    expect(operationStatus(during).label).toBe("Going back");
    expect(requestSentence(during, [], [], why(bad.end! + 10_000))).toContain(
      `is not healthy. ${reason} The last good one is coming back.`,
    );
    const over = operationAt(back, back.end!);
    expect(over.version_of).toBe(first.id);
    expect(over.requested_source_commit).toBe(
      operationAt(runsOfMine(next)[0], bad.end!).requested_source_commit,
    );
    expect(logAt(bad, bad.end!).at(-1)!.text).toBe(
      "platform/hello: the new version is not healthy. Bringing back the last good one",
    );
  });
  it("brings back the last good one, also after two of them", () => {
    const { world, from } = following();
    const app = own(world);
    let next = later(push(world, from, app), from + DAY);
    for (const day of [1, 2])
      next = later(push(next, from + day * DAY, app, "late"), from + 3 * DAY);
    const runs = runsOfMine(next);
    expect(runs.map((r) => r.request.trigger)).toEqual([
      undefined,
      "push",
      "push",
      "return",
      "push",
      "return",
    ]);
    for (const back of [runs[3], runs[5]])
      expect(back.request.versionOf!.id).toBe(runs[1].request.id);
    expect(runs.slice(0, 4).map(outcomeOf)).toEqual([
      "hello is ready.",
      "The new version of hello is online.",
      "The new version of hello is not healthy. The last good one is coming back.",
      "The last good version of hello is online again.",
    ]);
  });
});

describe("The database of an app", () => {
  /** An app that is online, and the moment from which it can get a database. */
  const start = () => {
    const world = asked("own-app", newWorld(T));
    return { world, app: own(world), online: run(world).end! + 1000 };
  };
  const at = (world: World, id: string, now: number) =>
    serviceAt(
      runsOf(world),
      world.services.find((x) => x.id === id)!,
      now,
    );
  it("is used from the moment in which the running version has started again", () => {
    const { world: before, app, online } = start();
    const first = run(before);
    const world = chooseDatabase(before, online, app, teamDatabase);
    const { request, end } = run(world);
    expect(request.versionOf).toEqual({ id: first.request.id, generation: 1 });
    expect(operationAt(run(world), end!)).toMatchObject({
      kind: "release",
      trigger: "database",
      chosen_database: "team-database",
      requested_source_commit: operationAt(first, online)
        .requested_source_commit,
    });
    // The database cannot be deleted from the acceptance on, but nobody says too early that the app has it.
    expect(at(world, app, end! - 1).database).toBeNull();
    expect(at(world, app, end!).database).toEqual(teamDatabase);
    for (const [now, users] of [
      [online - 1, []],
      [online, [{ id: app, name: "hello" }]],
      [end!, [{ id: app, name: "hello" }]],
    ] as const)
      expect(at(world, teamDatabase.id, now).used_by, `${now}`).toEqual(users);
    const log = logAt(run(world), end!).map((entry) => entry.text);
    expect(log).toContain("Giving the app a user and a database of its own");
    expect(log.join()).toContain(
      "releasing the running version, with a database",
    );
    expect(log.at(-1)).toContain("is online with its database after");
    expect(log.join()).not.toMatch(/Building|Publishing/);
  });
  it("stays with every later version, also after a bad one, until somebody ends it", () => {
    const { world: before, app, online } = start();
    let world = chooseDatabase(before, online, app, teamDatabase);
    let now = run(world).end! + 1000;
    for (const broken of [undefined, "early", "late"] as const) {
      world = settle(change(world, now, app, "release", { broken }), now).world;
      now = settle(world, now + 900_000).now;
      world = settle(world, now).world;
      expect(at(world, app, now).database, broken).toEqual(teamDatabase);
    }
    const running = answerAt(runsOf(world), app, now)!.commit;
    world = chooseDatabase(world, now, app, null);
    const { end } = run(world);
    expect(at(world, app, end! - 1).database).toEqual(teamDatabase);
    expect(at(world, app, end!).database).toBeNull();
    expect(at(world, teamDatabase.id, end!).used_by).toEqual([]);
    expect(operationAt(run(world), end!)).toMatchObject({
      trigger: "database",
      chosen_database: null,
    });
    expect(answerAt(runsOf(world), app, end!)!.commit).toBe(running);
    const log = logAt(run(world), end!).map((entry) => entry.text);
    expect(log.join()).toContain("The data stays there");
    expect(log.join()).not.toContain("Giving the app a user");
  });
  it("can be there from the first day, and is free again when the app is gone", () => {
    let world = create(newWorld(T), T, {
      name: "orders",
      team: "platform",
      template: "own-app",
      settings: settingsOf("own-app"),
      database: teamDatabase,
    });
    const app = own(world);
    const online = run(world).end!;
    expect(world.services[0]).not.toHaveProperty("database");
    expect(at(world, app, online - 1).database).toBeNull();
    expect(at(world, app, online).database).toEqual(teamDatabase);
    world = change(world, online, app, "delete");
    const { end } = run(world);
    expect(usersOf(runsOf(world), teamDatabase.id, end! - 1)).toHaveLength(1);
    expect(usersOf(runsOf(world), teamDatabase.id, end!)).toEqual([]);
  });
});

describe("What a person has decided", () => {
  it("stays: the platform does not release a push again after going back", () => {
    const { world, from } = following();
    const app = own(world);
    const [first] = world.requests;
    const pushed = later(push(world, from, app), from + DAY);
    const back = change(pushed, from + DAY, app, "release", {
      versionOf: { id: first.id, generation: 1 },
    });
    expect(later(back, from + 2 * DAY)).toBe(back);
    const next = later(push(back, from + 2 * DAY, app), from + 3 * DAY);
    expect(next.requests).toHaveLength(4);
  });
  it("stays: a deleted app has no pushes any more", () => {
    const { world, from } = following();
    const app = own(world);
    const gone = push(change(world, from, app, "delete"), from + 5000, app);
    expect(later(gone, from + DAY)).toBe(gone);
    expect(waitingPush(gone, runsOf(gone), gone.services[0].id)).toBeNull();
  });
  it("stays: a release that somebody has stopped keeps the next push waiting", () => {
    const { world, from } = following();
    const app = own(world);
    let next = later(push(world, from, app), from + 170_000);
    const { id } = next.requests.at(-1)!;
    expect(canStop(runsOfMine(next)[1], from + 180_000)).toBe(true);
    next = push(stop(next, from + 180_000, id), from + 190_000, app);
    expect(later(next, from + DAY)).toBe(next);
    next = later(goOn(next, from + DAY, id), from + 2 * DAY);
    expect(next.requests).toHaveLength(3);
  });
});

/** Everybody who was there would have to say the same. */
describe("However somebody looks at the demo", () => {
  /** The same numbers in every run, so a failure can be repeated. */
  function dice(seed: number) {
    let state = seed;
    return (sides: number) => {
      state = (Math.imul(state, 1103515245) + 12345) >>> 0;
      return (state >>> 8) % sides;
    };
  }
  const written = (world: World, at: number) =>
    Object.fromEntries(
      runsOf(world)
        .filter((run) => run.request.accepted <= at)
        .map((run) => [run.request.id, logAt(run, at)]),
    );
  it.each([1, 2, 3, 4])(
    "the past never changes, nothing overlaps and nothing broken stays: %i",
    (seed) => {
      const roll = dice(seed);
      let world: World = {
        ...newWorld(T),
        clock: { base: T, since: T, speed: ([1, 10, 60] as const)[seed % 3] },
      };
      let real = T;
      const app = world.services.find((one) => one.template === "own-app")!.id;
      for (let i = 0; i < 40; i++) {
        // Somebody who looks away finds the same as somebody who watches.
        const from = real;
        real += (1 + roll(90)) * 1000;
        let watched = world;
        for (let at = from; at <= real; at += 2300)
          watched = settle(watched, at).world;
        const { world: next, now, runs } = settle(world, real);
        expect(settle(watched, real)).toEqual({ world: next, now, runs });
        const before = written(next, now);
        const mine = runs
          .filter((run) => run.service.id === app)
          .sort((a, b) => a.request.generation - b.request.generation);
        const last = operationAt(mine.at(-1)!, now);
        const service = serviceAt(runs, mine[0].service, now);
        const action = roll(9);
        const { database } = service;
        const broken = ([undefined, undefined, "early", "late"] as const)[
          roll(4)
        ];
        world = next;
        if (action < 4) world = push(next, now, app, broken);
        else if (action === 4 && isChangeable(last))
          world = change(next, now, app, "release", { broken });
        else if (action === 5)
          world = everyPush(next, now, app, !service.every_push);
        else if (action === 6 && next.services.length < 12)
          world = asked("python-http", next, now, `more-${i}`);
        else if (action === 7 && canStop(mine.at(-1)!, now))
          world = stop(next, now, last.id);
        else if (action === 8 && isChangeable(last))
          world = chooseDatabase(
            next,
            now,
            app,
            database ? null : teamDatabase,
          );
        else if (operationStatus(last).label === "Needs reconciliation")
          world = goOn(next, now, last.id);
        world = { ...world, clock: { ...world.clock, base: now, since: real } };
        // Whatever somebody does, it changes only what comes after it.
        const after = written(world, now);
        for (const [id, log] of Object.entries(before))
          expect(after[id].slice(0, log.length)).toEqual(log);
        expect(answerAt(runs, app, now)).not.toBeNull();
        expect(databaseAt(runsOf(world), app, now)).toEqual(database);
      }
      const runs = runsOf(settle(world, real + DAY).world);
      const ids = runs.map((run) => run.request.id);
      expect(new Set(ids).size).toBe(ids.length);
      const mine = runs
        .filter((run) => run.service.id === app)
        .sort((a, b) => a.request.generation - b.request.generation);
      for (const [i, { request }] of mine.entries()) {
        expect(request.generation).toBe(i + 1);
        if (i)
          expect(request.accepted).toBeGreaterThanOrEqual(mine[i - 1].end!);
      }
      const byItself = mine.filter((r) => r.request.trigger === "push");
      expect(new Set(byItself.map((r) => r.request.commit)).size).toBe(
        byItself.length,
      );
      const work = runs
        .filter((run) => run.taken !== null)
        .sort((a, b) => a.taken! - b.taken!);
      for (let i = 1; i < work.length; i++)
        expect(work[i].taken!).toBeGreaterThanOrEqual(work[i - 1].left);
    },
  );
});

describe("A program that is stopped on purpose", () => {
  it("can be stopped only where the platform can continue", () => {
    const { world } = finished("python-http");
    const one = run(world);
    // A creation can be continued once its app is deployed.
    expect(canStop(one, s(60))).toBe(false);
    expect(canStop(one, s(PICKUP + 88 + 36 + 79 + 10))).toBe(false);
    expect(canStop(one, s(PICKUP + 88 + 36 + 79 + 21 + 10))).toBe(true);
    expect(canStop(one, one.end!)).toBe(false);
  });
  it("goes on at the same place, does nothing twice and keeps nobody waiting", () => {
    const { world, end } = finished("python-http");
    let removal = change(world, end, own(world), "delete");
    const { request, end: undisturbed } = run(removal);
    const stopped = end + 400_000;
    removal = stop(removal, stopped, request.id);
    const later = asked("python-http", removal, stopped + 1000, "next");
    expect(runsOf(later).find((r) => r.service.name === "next")!.start).toBe(
      stopped + 1000 + PICKUP * 1000,
    );
    expect(run(removal).end).toBeNull();
    const day = stopped + 86_400_000;
    const paused = operationAt(run(removal), day);
    expect(operationStatus(paused).label).toBe("Needs reconciliation");
    const log = logAt(run(removal), day).length;
    expect(log).toBe(logAt(run(removal), stopped).length);
    const before = progressAt(run(removal), stopped);
    expect(progressAt(run(removal), day)).toEqual(before);
    removal = goOn(removal, stopped + 60_000, request.id);
    expect(run(removal).end).toBe(undisturbed! + 60_000);
    const words = logAt(run(removal), run(removal).end!)
      .filter((entry) => entry.who !== "Platform" || entry.main)
      .map((entry) => entry.text);
    expect(new Set(words).size).toBe(words.length);
    expect(
      partsAt(run(removal), run(removal).end!).map((p) => p.state),
    ).toEqual(Array(11).fill("gone"));
  });
});

describe("The clock", () => {
  const read = (world: World, real: number) =>
    readClock(world, runsOf(world), real);
  const at = (world: World, speed: 1 | 10 | 60): World => ({
    ...world,
    clock: { base: T, since: T, speed },
  });
  it("runs like every other clock unless somebody is in a hurry", () => {
    const world = asked("python-http");
    expect(read(at(world, 1), s(100))).toBe(s(100));
    expect(read(at(world, 10), s(20))).toBe(s(200));
    expect(read(at(world, 60), s(2))).toBe(s(120));
    // A computer whose clock is set back does not undo anything.
    expect(read(at(world, 1), s(-100))).toBe(T);
  });
  it("also hurries to the look at the branch, and through all that follows", () => {
    const { world, from } = following();
    const pushed = push(world, from, own(world), "late");
    const fast: World = {
      ...pushed,
      clock: { base: from, since: from, speed: 60 },
    };
    const back = runsOf(later(pushed, from + DAY)).at(-1)!;
    const needed = (back.end! - from) / 60;
    const now = (real: number) => Math.round(settle(fast, from + real).now);
    expect(now(needed)).toBe(back.end);
    expect(now(needed + 5000)).toBe(back.end! + 5000);
  });
  it("hurries only until the work is done or a person is needed", () => {
    const done = run(asked("python-http")).end!;
    expect(read(at(asked("python-http"), 60), s(3600))).toBeLessThan(
      done + 3600_000,
    );
    const plan = at(asked("virtual-machine"), 60);
    expect(read(plan, s(10))).toBeLessThan(s(30));
    expect(read(at(empty, 60), s(10))).toBe(s(10));
  });
});

describe("The first look at the demo", () => {
  const world = newWorld(T);
  const runs = runsOf(world);
  const services = world.services.map((one) => serviceAt(runs, one, T));
  const status = (name: string, now = T) => {
    const one = runs
      .filter((r) => r.service.name === name)
      .sort((a, b) => b.request.generation - a.request.generation)[0];
    return operationStatus(operationAt(one, now)).label;
  };
  it("shows something at work that is finished within a minute", () => {
    expect(services[0].name).toBe("inventory-api");
    expect(status("inventory-api")).toBe("Running");
    expect(status("inventory-api", s(60))).toBe("Completed");
  });
  it("has something running, something broken and something deleted", () => {
    expect(status("payments-api")).toBe("Completed");
    expect(status("build-machine")).toBe("Completed");
    expect(status("search-api")).toBe("Failed");
    expect(status("notifications")).toBe("Deleted");
    // It follows its branch, and the last push was taken back.
    expect(status("guestbook")).toBe("Completed");
    const app = services.find((one) => one.name === "guestbook")!;
    expect(app).toMatchObject({ every_push: true, generation: 4 });
    expect(
      runs
        .filter((r) => r.service.id === app.id)
        .sort((a, b) => a.request.generation - b.request.generation)
        .map((r) => operationStatus(operationAt(r, T)).label),
    ).toEqual(["Completed", "Completed", "Taken back", "Completed"]);
    vi.useFakeTimers({ now: T });
    expect(services.filter(seemsHealthy).map((one) => one.name)).toEqual([
      "guestbook",
      "team-database",
      "build-machine",
      "payments-api",
      "search-api",
    ]);
    vi.useRealTimers();
  });
  it("has examples whose links lead into the demo from everywhere", () => {
    for (const { id, name } of world.services)
      for (const pathname of ["/", "/app/"]) {
        const link = { pathname, search: "", hash: `#service=${id}` };
        expect(entrance(link).page, name).toBe("demo");
      }
  });
  it("can tell its own examples from what the visitor asks for", () => {
    const example = (request: World["requests"][number]) =>
      isExample(world, request);
    expect(world.requests.every(example)).toBe(true);
    const next = asked("python-http", world);
    expect(example(next.requests.at(-1)!)).toBe(false);
    expect(newId()).toMatch(
      /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/,
    );
  });
});

describe("The guide", () => {
  const at = (world: World, now: number) =>
    guideOf({ world, runs: runsOf(world), now, logOf: () => [] });
  it("ticks off what the visitor has done and names the next service", () => {
    let world = newWorld(T);
    // Until then, an example that is running can be opened, released and deleted.
    expect(at(world, T)).toMatchObject({
      step: 0,
      target: { name: "payments-api" },
    });
    // The examples were requested by nobody who is here.
    expect(at(world, s(3600)).step).toBe(0);
    world = asked("python-http", world, s(60));
    const mine = own(world);
    const last = () =>
      runsOf(world)
        .filter((r) => r.service.id === mine)
        .at(-1)!;
    const target = { id: mine, name: "hello" };
    expect(at(world, s(61))).toMatchObject({ step: 1, target });
    const online = last().end!;
    expect(at(world, online)).toMatchObject({ step: 2, target });
    world = { ...world, opened: true };
    expect(at(world, online)).toMatchObject({ step: 3, target });
    world = change(world, online, mine, "release", { broken: "early" });
    expect(at(world, online).step).toBe(3);
    const closed = last().end!;
    // The web service of the platform has no branch, so the next step is about an app that has one.
    const app = { name: "guestbook" };
    expect(at(world, closed)).toMatchObject({ step: 4, target: app });
    expect(at(world, closed).underWay).toBe(false);
    world = push(world, closed, at(world, closed).target!.id);
    expect(at(world, closed)).toMatchObject({ step: 4, underWay: true });
    const seen = later(world, closed + 65_000);
    expect(at(seen, closed + 65_000)).toMatchObject({
      step: 4,
      underWay: true,
    });
    const pushed = closed + 600_000;
    world = later(world, pushed);
    // Only an app with code of its own can use a database.
    expect(at(world, pushed)).toMatchObject({ step: 5, target: app });
    const guestbook = at(world, pushed).target!.id;
    world = chooseDatabase(world, pushed, guestbook, teamDatabase);
    expect(at(world, pushed)).toMatchObject({ step: 5, underWay: true });
    const connected = pushed + 600_000;
    // An agent asks, and any answer will do.
    expect(at(world, connected)).toMatchObject({ step: 6, underWay: false });
    world = agentAsks(world, connected, "p");
    expect(at(world, connected).step).toBe(6);
    world = decideProposal(world, connected, "p", false);
    expect(at(world, connected)).toMatchObject({ step: 7, target });
    world = change(world, connected, mine, "delete");
    // While it is deleted, nobody is asked to delete the next one.
    expect(at(world, connected)).toMatchObject({ step: 7, underWay: true });
    expect(at(world, last().end!).step).toBe(8);
  });
  it("wants a push to an app of the visitor, if there is one", () => {
    let world = asked("own-app", newWorld(T), s(60));
    const online = runsOf(world).find((r) => r.service.id === own(world))!.end!;
    world = change(world, online, own(world), "release");
    world = { ...world, opened: true };
    const now = online + 600_000;
    expect(at(world, now)).toMatchObject({
      step: 4,
      target: { name: "hello" },
    });
    // A release by hand is not what this step is about, and without an app there is nothing to push to.
    for (const { id, template } of world.services)
      if (template === "own-app") world = change(world, now, id, "delete");
    expect(at(world, now + 3_600_000)).toMatchObject({ step: 4 });
    expect(at(world, now + 3_600_000).target).toBeUndefined();
  });
  it("starts again after a request that came to nothing", () => {
    let world = asked("storage-bucket", newWorld(T), s(10));
    const { id } = world.requests.at(-1)!;
    expect(at(world, s(60)).step).toBe(1);
    world = decide(world, s(60), id, "refused");
    expect(at(world, s(61)).step).toBe(0);
  });
});

describe("What the browser keeps", () => {
  afterEach(() => vi.unstubAllGlobals());
  const storage = (start: Record<string, string> = {}) => {
    const items = new Map(Object.entries(start));
    vi.stubGlobal("sessionStorage", {
      getItem: (key: string) => items.get(key) ?? null,
      setItem: (key: string, value: string) => void items.set(key, value),
    });
    return items;
  };
  const load = async () => {
    vi.resetModules();
    return (await import("./store")).demo;
  };
  const saved = (items: Map<string, string>): World =>
    JSON.parse(items.get("idp.demo")!);
  it("survives a reload", async () => {
    const items = storage();
    const draft = {
      name: "hello",
      team: "platform",
      template: "python-http",
      settings: {},
    };
    const id = (await load()).create(draft);
    (await load()).speed(60);
    expect(saved(items).services[0]).toEqual({ ...draft, id });
    expect(saved(items).clock.speed).toBe(60);
    (await load()).startOver();
    expect(saved(items).services).toHaveLength(7);
  });
  it.each(["{", "null", '{"version":1}', '{"version":2,"requests":[{}]}'])(
    "starts again when it finds something else: %s",
    async (value) => {
      const items = storage({ "idp.demo": value });
      (await load()).opened();
      expect(saved(items).services).toHaveLength(7);
      expect(saved(items).opened).toBe(true);
    },
  );
  it("also works where nothing can be stored", async () => {
    vi.stubGlobal("sessionStorage", undefined);
    const demo = await load();
    expect(() => demo.guide(false)).not.toThrow();
  });
});
