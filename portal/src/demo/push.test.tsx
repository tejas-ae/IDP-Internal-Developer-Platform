import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { ReactElement } from "react";
import { ReleaseDialog } from "../ReleaseDialog";
import { settle, waitingPush } from "./automatic";
import { DemoBrowser } from "./DemoBrowser";
import { DemoGuide } from "./DemoGuide";
import { NextAction, PushNote } from "./Now";
import { PushDialog } from "./PushDialog";
import { serviceAt } from "./run";
import type { Demo } from "./store";
import { change, create, everyPush, newWorld, push } from "./world";
import type { World } from "./world";

const T = Date.parse("2026-12-26T12:00:30Z");
const nothing = () => {};
/** What is on the page, without the markup around it. */
const text = (element: ReactElement) =>
  renderToStaticMarkup(element)
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .replace(/ (?=[.,])/g, "");
const html = (element: ReactElement) => renderToStaticMarkup(element);
/** When nothing is at work any more. */
const quiet = T + 300_000;
const start = newWorld(T);
const app = start.services.find((s) => s.name === "guestbook")!;
const web = start.services.find((s) => s.name === "payments-api")!;
const at = (world: World, real = quiet): Demo => {
  const played = settle(world, real);
  return { ...played, logOf: () => [] };
};
const newest = (played: Demo, id = app.id) =>
  played.runs
    .filter((run) => run.service.id === id)
    .sort((a, b) => b.request.generation - a.request.generation)[0];

describe("The dialog for a push", () => {
  const dialog = (world: World) => (
    <PushDialog
      service={world.services.find((s) => s.id === app.id)!}
      onClose={nothing}
      onPush={nothing}
    />
  );
  it("says what it stands for, and lets the visitor choose how it ends", () => {
    const words = text(dialog(start));
    expect(words).toContain("Demo, nothing leaves this browser");
    expect(words).toContain("this is a git push from your editor");
    expect(words).toContain("on main of tejas-ae/idp-example-app.");
    expect(words).toContain("once a minute and does everything else by itself");
    for (const end of [
      "It works",
      "It fails its test run",
      "It fails only in the cluster",
    ])
      expect(words).toContain(end);
    const choices = html(dialog(start)).match(
      /<input[^>]*type="radio"[^>]*>/g,
    )!;
    expect(choices.map((one) => one.includes("checked"))).toEqual([
      true,
      false,
      false,
    ]);
  });
  it("offers the switch only where it is off", () => {
    expect(text(dialog(start))).not.toContain("Release every push from now on");
    const off = everyPush(start, T, app.id, false);
    expect(text(dialog(off))).toContain("Release every push from now on");
    expect(text(dialog(off))).not.toContain("once a minute");
  });
});

describe("A commit that waits", () => {
  const note = (world: World, real = quiet) => {
    const played = at(world, real);
    const waiting = waitingPush(played.world, played.runs, app.id);
    const run = newest(played);
    return waiting
      ? text(<PushNote run={run} played={played} waiting={waiting} />).trim()
      : null;
  };
  const commit = (world: World) => world.pushes.at(-1)!.commit.slice(0, 7);
  it("is on the page with the reason why it waits", () => {
    expect(note(start)).toBeNull();
    const pushed = push(at(start).world, quiet, app.id);
    expect(note(pushed, quiet + 1000)).toBe(
      `GitHub Commit ${commit(pushed)} is on main. The platform looks there once a minute. Seen in about 30 seconds`,
    );
    // The example is still being created when the demo begins.
    const early = push(start, T, app.id);
    expect(note(early, T + 1000)).toContain(
      "inventory-api is finished first. Seen in about",
    );
    const off = everyPush(pushed, quiet, app.id, false);
    expect(note(off, quiet + 1000)).toBe(
      `GitHub Commit ${commit(pushed)} is on main. It waits until you release it.`,
    );
    const during = push(
      at(pushed, quiet + 90_000).world,
      quiet + 90_000,
      app.id,
    );
    expect(note(during, quiet + 91_000)).toBe(
      `GitHub Commit ${commit(during)} is on main. It comes next, after this request.`,
    );
  });
  it("hurries like everything else", () => {
    const pushed = push(at(start).world, quiet, app.id);
    const fast: World = {
      ...pushed,
      clock: { base: quiet, since: quiet, speed: 10 },
    };
    expect(note(fast, quiet)).toContain("Seen in a few seconds");
  });
});

describe("What somebody can do next", () => {
  const next = (world: World, id: string, real = quiet) => {
    const played = at(world, real);
    return html(
      <NextAction
        run={newest(played, id)}
        played={played}
        waiting={waitingPush(played.world, played.runs, id)}
        onPlan={nothing}
        onOpen={nothing}
        onPush={nothing}
        onRelease={nothing}
      />,
    ).match(/<button[^>]*>[^<]*/g)!;
  };
  const primary = (buttons: string[]) =>
    buttons
      .filter((one) => one.includes("primary"))
      .map((one) => one.split(">")[1]);
  it("is a push for an app, and only a look for the web service of the platform", () => {
    expect(next(start, app.id)).toHaveLength(2);
    expect(primary(next(start, app.id))).toEqual(["Push a commit"]);
    expect(next(start, web.id)).toHaveLength(1);
    expect(primary(next(start, web.id))).toEqual(["Open it"]);
  });
  it("is the release of a commit that nobody releases by itself", () => {
    const pushed = push(at(start).world, quiet, app.id);
    // As long as the platform does it, nothing is left to do.
    expect(primary(next(pushed, app.id, quiet + 1000))).toEqual([]);
    const off = everyPush(pushed, quiet, app.id, false);
    expect(primary(next(off, app.id, quiet + 1000))).toEqual(["Release it"]);
  });
});

describe("A release by hand in the demo", () => {
  const dialog = (more: Partial<Parameters<typeof ReleaseDialog>[0]>) => (
    <ReleaseDialog
      service={serviceAt(settle(start, quiet).runs, app, quiet)}
      demo
      busy={false}
      error=""
      allowed
      onClose={nothing}
      onRelease={nothing}
      {...more}
    />
  );
  it("takes the commit that waits, as good or bad as it is", () => {
    const words = text(dialog({ pushed: "a".repeat(40) }));
    expect(words).toContain(
      "Commit aaaaaaa, the newest one of main in tejas-ae/idp-example-app, is built and tested first.",
    );
    expect(words).not.toContain("It fails its test run");
  });
  it("makes one up if nobody has pushed, and says so", () => {
    const words = text(dialog({}));
    expect(words).toContain(
      "Nobody has pushed to main since the last release, so the demo makes up a commit. It is built and tested first.",
    );
    expect(words).toContain("It fails only in the cluster");
    expect(words).not.toContain("Break this version on purpose");
  });
  it("leaves the web service of the platform and the live portal as they are", () => {
    const service = serviceAt(settle(start, quiet).runs, web, quiet);
    const other = text(dialog({ service }));
    expect(other).toContain("Break this version on purpose");
    expect(other).not.toMatch(/Nobody has pushed|only in the cluster/);
    const live = text(dialog({ demo: false }));
    expect(live).toContain(
      "The newest commit of main in tejas-ae/idp-example-app is built and tested first.",
    );
    expect(live).not.toMatch(/demo|What does the new version do|on purpose/i);
  });
});

describe("Around a push", () => {
  it("the guide leads to it", () => {
    let world = create(start, T, {
      name: "mine",
      team: "platform",
      template: "python-http",
      settings: {},
    });
    const online = T + 900_000;
    world = change(world, online, world.services[0].id, "release");
    world = { ...world, opened: true };
    const guide = (real: number, more = world) => {
      const played = at(more, real);
      return text(
        <DemoGuide
          played={played}
          run={undefined}
          mayChange={() => true}
          onNew={nothing}
          onPlan={nothing}
          onOpen={nothing}
          onPush={nothing}
          onChange={nothing}
          onProposal={nothing}
          onStartOver={nothing}
        />,
      );
    };
    const now = online + 300_000;
    expect(guide(now)).toMatch(/you only push.*Push to guestbook/i);
    // Until it is online there is nothing to press.
    const pushed = push(at(world, now).world, now, app.id);
    expect(guide(now + 1000, pushed)).not.toContain("Push to guestbook");
    expect(guide(now + 400_000, pushed)).toContain(
      "Choose a database for guestbook",
    );
  });
  it("the page of the app says which version answers", () => {
    const pushed = push(at(start).world, quiet, app.id);
    const page = (real: number) =>
      text(
        <DemoBrowser
          played={at(pushed, real)}
          service={app}
          onClose={nothing}
        />,
      );
    const version = `This is version ${pushed.pushes.at(-1)!.commit.slice(0, 7)}.`;
    expect(page(quiet + 60_000)).not.toContain(version);
    expect(page(quiet + 300_000)).toContain(version);
  });
});
