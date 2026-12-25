import { describe, expect, it } from "vitest";
import { demoOperations } from "./demo";
import { project, stages } from "./domain";
import type { Operation, Status } from "./domain";
import { requestSentence, stageView } from "./summary";

const titles = stages.map((s) => s.title);
const base = demoOperations[0];
const say = (change: Partial<Operation>, states?: Status[]) => {
  const operation = { ...base, ...change };
  return requestSentence(operation, states ?? project(operation), titles);
};

describe("The sentence under the service name", () => {
  it("names the step only when the record names it", () => {
    expect(say({})).toBe("“Provision infrastructure” is in progress.");
    expect(say({ execution_step: "something_new" })).toBe(
      "The workflow is running. This view does not know the exact step.",
    );
  });
  it("does not turn acceptance into progress", () => {
    expect(say({ state: "accepted", execution_step: "accepted" })).toBe(
      "The request is saved. Work has not started yet.",
    );
    expect(say({ state: "accepted", delivery_status: "held" })).toBe(
      "The request is saved. An operator has to start the work.",
    );
  });
  it("dates a finished request instead of calling the service healthy", () => {
    const text = say({
      state: "succeeded",
      execution_step: "complete",
      finished_at: "2026-10-16T14:26:12Z",
    });
    expect(text).toMatch(/^This create request finished on .*\d/);
    expect(text).not.toMatch(/healthy|running/i);
  });
  it("points at the failed step and never at a guess", () => {
    expect(say({ state: "failed", execution_step: "complete" })).toBe(
      "This request stopped. “Verify outcome” needs attention.",
    );
    expect(say({ state: "failed", execution_step: "something_new" })).toBe(
      "This request stopped and needs attention.",
    );
  });
  it("covers missing, cancelled, unclear and unknown records", () => {
    expect(requestSentence(null, [], titles)).toBe(
      "No request is loaded for this service.",
    );
    expect(say({ state: "cancelled" })).toBe("This request was cancelled.");
    expect(say({ execution_step: "reconciliation_required" })).toMatch(
      /unclear/,
    );
    expect(say({ state: "something_new" })).toMatch(/does not know/);
  });
});

describe("The picture behind the page", () => {
  const view = (change: Partial<Parameters<typeof stageView>[0]> = {}) =>
    stageView({
      page: "Overview",
      narrow: false,
      short: false,
      replaying: false,
      visible: [0, 1, 2, 3, 4, 5],
      states: project(base),
      selected: 2,
      theme: "dark",
      still: false,
      ...change,
    });
  it("shows the same steps and states as the rail", () => {
    const states = project(demoOperations[1]);
    const release = view({ visible: [0, 1, 3, 4, 5], states });
    expect(release.steps).toEqual(
      [0, 1, 3, 4, 5].map((index) => ({ index, status: states[index] })),
    );
    // A release does not provision anything, so that instrument is not on the stage.
    expect(release.steps.some((s) => s.index === 2)).toBe(false);
  });
  it("keeps unknown steps unknown", () => {
    expect(view().steps.map((s) => s.status)).toEqual(project(base));
    expect(view().steps[4].status).toBe("unknown");
  });
  it("lines the steps up on the overview and rings them elsewhere", () => {
    expect(view().layout).toBe("line");
    expect(view({ page: "Services" }).layout).toBe("ring");
    expect(view({ page: null }).layout).toBe("ring");
  });
  it("passes on the request for stillness and any unknown theme as dark", () => {
    expect(view({ still: true }).still).toBe(true);
    expect(view({ theme: "light" }).theme).toBe("light");
    expect(view({ theme: "sepia" }).theme).toBe("dark");
  });
});
