import { afterEach, describe, expect, it, vi } from "vitest";
import creation from "../../../evidence/aws-install/portal-request-check.json";
import another from "../../../evidence/aws-install/portal-release-check.json";
import brought from "../../../evidence/aws-install/push-check.json";
import queued from "../../../evidence/aws-install/queue-check.json";
import {
  isCancellable,
  isChangeable,
  isGone,
  operationStatus,
  visibleSteps,
} from "../domain";
import { removed } from "../facts";
import { seemsHealthy } from "../health";
import { requestSentence } from "../summary";
import { bundledTemplates, startingDraft, readSettings } from "../templates";
import {
  answerAt,
  canStop,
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
} from "./run";
import { outputsOf, phasesOf, PICKUP, timingOf } from "./script";
import { guideOf } from "./guide";
import {
  change,
  create,
  decide,
  everyPush,
  goOn,
  isExample,
  newId,
  newWorld,
  stop,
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
const empty: World = { ...newWorld(T), services: [], requests: [] };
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
const ascending = (values: number[]) => [...values].sort((a, b) => a - b);
const kinds = bundledTemplates.map((t) => t.name);
const web = ["python-http", "own-app"];

describe("The seconds of the demo", () => {
  const seconds = (world: World, kind?: string) => {
    const { service, request } = run(world, kind);
    return phasesOf(service, request).map((phase) => phase.seconds);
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
    const { world, end } = finished("python-http");
    const closed = change(world, end, own(world), "release", { broken: true });
    const back = run(goneBack(world, end).world);
    expect(back.phases.map((phase) => phase.seconds)).toEqual(
      measured(brought.earlier_version_by_hand.steps),
    );
    expect(PICKUP + run(closed).total).toBe(another.closed_release.seconds);
    const { world: queue, end: done } = finished("message-queue");
    expect((done - s(60)) / 1000).toBe(
      queued.create.seconds_from_the_start_of_the_apply,
    );
    const removal = approve(change(queue, done, own(queue), "delete"), 1000);
    expect((run(removal).end! - s(1000)) / 1000).toBe(
      queued.delete.seconds_from_the_start_of_the_apply,
    );
  });
  it("say where they come from, and that three kinds have never run", () => {
    for (const template of kinds) {
      const { service, request } = run(asked(template));
      expect(!!timingOf(service, request).report, template).toBe(
        [...web, "message-queue"].includes(template),
      );
    }
  });
});

describe.each(kinds)("From the request to the result: %s", (template) => {
  it("takes every step in order, and nothing is written ahead of its time", () => {
    const { world, end } = finished(template);
    const one = run(world);
    const steps = visibleSteps("create", template);
    expect([...new Set([0, ...one.phases.map((p) => p.node)])]).toEqual(steps);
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
    for (const { lines = [], parts = [], node } of one.phases) {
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
    expect(run(cancelled).phases).toEqual([]);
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
        broken: true,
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
    expect(one.phases.map((phase) => phase.step)).not.toContain("building");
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
    const seen: number[] = [];
    for (let at = end; at <= run(back).end!; at += 500) {
      const answer = answerAt(runs, own(back), at);
      expect(answer).not.toBeNull();
      if (seen.at(-1) !== answer!.version) seen.push(answer!.version);
    }
    expect(seen).toEqual([1, 2, 1]);
    const [before, after] = [end, run(back).end!].map((at) =>
      JSON.parse(pageAt(runs, back.services[0], at)!.body!),
    );
    expect(after.version).toBe(before.version);
    expect(after.generation).toBe(3);
  });
});

describe("The switch for every push", () => {
  it("belongs to an app with a branch, and keeps its position", () => {
    const { world, end } = finished("own-app");
    const at = (one: World) =>
      serviceAt(runsOf(one), one.services[0], end).every_push;
    expect(at(world)).toBe(false);
    const on = everyPush(world, own(world), true);
    expect(at(on)).toBe(true);
    // Nobody pushes in the demo, so it asks for nothing by itself.
    expect(on.requests).toEqual(world.requests);
    const { world: other } = finished("python-http");
    expect(at(other)).toBeNull();
  });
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
    vi.useFakeTimers({ now: T });
    expect(services.filter(seemsHealthy).map((one) => one.name)).toEqual([
      "build-machine",
      "payments-api",
      "search-api",
    ]);
    vi.useRealTimers();
  });
  it("can tell its own examples from what the visitor asks for", () => {
    expect(world.requests.every(isExample)).toBe(true);
    const next = asked("python-http", world);
    expect(isExample(next.requests.at(-1)!)).toBe(false);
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
    world = change(world, online, mine, "release", { broken: true });
    expect(at(world, online).step).toBe(3);
    const closed = last().end!;
    expect(at(world, closed)).toMatchObject({ step: 4, target });
    expect(at(world, closed).underWay).toBe(false);
    world = change(world, closed, mine, "delete");
    // While it is deleted, nobody is asked to delete the next one.
    expect(at(world, closed)).toMatchObject({ step: 4, underWay: true });
    expect(at(world, last().end!).step).toBe(5);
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
    expect(saved(items).services).toHaveLength(5);
  });
  it.each(["{", "null", '{"version":2}', '{"version":1,"requests":[{}]}'])(
    "starts again when it finds something else: %s",
    async (value) => {
      const items = storage({ "idp.demo": value });
      (await load()).opened();
      expect(saved(items).services).toHaveLength(5);
      expect(saved(items).opened).toBe(true);
    },
  );
  it("also works where nothing can be stored", async () => {
    vi.stubGlobal("sessionStorage", undefined);
    const demo = await load();
    expect(() => demo.guide(false)).not.toThrow();
  });
});
