import { describe, expect, it } from "vitest";
import { demoOperations } from "./fixtures";
import { dateLabel, project, stages } from "./domain";
import type { Operation, Status } from "./domain";
import { lineBetween } from "./Journey";
import { requestSentence } from "./summary";

const titles = stages.map((s) => s.title);
const base = demoOperations[0];
const say = (change: Partial<Operation>, states?: Status[]) => {
  const operation = { ...base, ...change };
  return requestSentence(operation, states ?? project(operation), titles);
};

describe("The sentence under the service name", () => {
  it("passes on what an operator wrote when they said no", () => {
    const refused = { ...base, state: "cancelled" };
    expect(
      requestSentence(refused, [], titles, "Use the shared machine instead"),
    ).toBe(
      "An operator did not approve this request: “Use the shared machine instead”",
    );
    expect(requestSentence(refused, [], titles)).toBe(
      "This request was cancelled.",
    );
  });
  it("names the step only when the record names it", () => {
    expect(say({})).toBe("“Provision infrastructure” is in progress.");
    expect(say({ execution_step: "something_new" })).toBe(
      "The workflow is running. This view does not know the exact step.",
    );
  });
  it("does not turn acceptance into progress", () => {
    expect(say({ state: "accepted", execution_step: "accepted" })).toBe(
      `The request is saved. Nobody has started the work yet. It has been waiting since ${dateLabel(base.accepted_at)}.`,
    );
    expect(say({ state: "accepted", delivery_status: "held" })).toBe(
      `The request is saved. Somebody who runs the platform has to start the work. It has been waiting since ${dateLabel(base.accepted_at)}.`,
    );
  });
  it("tells that the platform took the request", () =>
    expect(say({ state: "accepted", execution_step: "preparing" })).toMatch(
      /^The platform has taken this request/,
    ));
  it("does not show a stopped request as one that only waits", () =>
    expect(
      say({
        state: "accepted",
        execution_step: "reconciliation_required",
        delivery_status: "held",
      }),
    ).toMatch(/unclear/));
  it("dates a finished request instead of calling the service healthy", () => {
    const text = say({
      state: "succeeded",
      execution_step: "complete",
      finished_at: "2026-10-16T14:26:12Z",
    });
    expect(text).toMatch(/^This create request finished on .*\d/);
    expect(text).not.toMatch(/healthy|running/i);
  });
  it("tells how far a deletion is", () => {
    const deletion = demoOperations.find((o) => o.kind === "delete")!;
    const tell = (change: Partial<Operation>) =>
      requestSentence({ ...deletion, ...change }, [], titles);
    expect(tell({})).toBe(
      `The deletion is saved. Nobody has started it yet. It has been waiting since ${dateLabel(deletion.accepted_at)}.`,
    );
    expect(tell({ state: "running", execution_step: "deleting" })).toMatch(
      /^This service is being deleted/,
    );
    expect(
      tell({ state: "succeeded", finished_at: "2026-10-16T14:26:12Z" }),
    ).toMatch(/^This service was deleted on .*\d/);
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

describe("The line between two steps", () => {
  it("is only solid where both ends are on record", () => {
    expect(lineBetween("complete", "complete")).toBe("done");
    expect(lineBetween("complete", "active")).toBe("done");
    expect(lineBetween("complete", "failed")).toBe("done");
  });
  it("stays open next to a step that nobody recorded", () => {
    expect(lineBetween("complete", "unknown")).toBe("open");
    expect(lineBetween("unknown", "complete")).toBe("open");
  });
  it("shows what is still ahead without claiming it", () => {
    expect(lineBetween("active", "waiting")).toBe("ahead");
    expect(lineBetween("waiting", "waiting")).toBe("ahead");
  });
});
