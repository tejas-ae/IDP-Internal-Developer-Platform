import { describe, expect, it } from "vitest";
import {
  advanceDemo,
  demoOperations,
  demoOutputs,
  demoServices,
  demoStates,
  sentInDemo,
} from "./demo";
import { operationStatus } from "./domain";
import type { Operation } from "./domain";
import { bundledTemplates } from "./templates";

const sent = (change: Partial<Operation> = {}): Operation => ({
  ...demoOperations[1],
  id: "sent-by-the-reader",
  kind: "create",
  ...change,
});
const time = "2026-12-25T16:00:00Z";
function walk(operation: Operation, template: string) {
  const labels = [operationStatus(operation).label],
    steps = [operation.execution_step];
  let current = operation;
  for (let i = 0; i < 10 && !current.finished_at; i++) {
    current = advanceDemo(current, template, time);
    labels.push(operationStatus(current).label);
    steps.push(current.execution_step);
  }
  return { current, labels, steps };
}

describe("A request that was sent in the demo", () => {
  it("does not wait forever for an operator that the demo does not have", () => {
    const { current, labels } = walk(sent(), "virtual-machine");
    expect(labels).toEqual(["Awaiting operator", "Running", "Completed"]);
    expect(current.finished_at).toBe(time);
    expect(demoStates(current, "virtual-machine")).toEqual(
      Array(6).fill("complete"),
    );
  });
  it.each([
    ["create", 6],
    ["release", 5],
    ["delete", 3],
  ])("takes every step of a web service once: %s", (kind, count) => {
    const { current, steps } = walk(sent({ kind }), "python-http");
    expect(steps).toHaveLength(count);
    expect(new Set(steps).size).toBe(count);
    expect(current.state).toBe("succeeded");
    expect(advanceDemo(current, "python-http", "later")).toBe(current);
  });
  it("shows what is done, what runs and what is still ahead", () => {
    const running = advanceDemo(sent(), "virtual-machine", time);
    const states = demoStates(running, "virtual-machine");
    expect([states[0], states[2], states[5]]).toEqual([
      "complete",
      "active",
      "waiting",
    ]);
  });
  it("leaves the fixed examples alone", () => {
    expect(demoOperations.some(sentInDemo)).toBe(false);
    expect(demoStates(demoOperations[0], "python-http")[2]).toBe("active");
    expect(demoStates(demoOperations[3], "python-http")[1]).toBe("unknown");
    // A new request for the first example is not part of its replay any more.
    const removal = sent({
      kind: "delete",
      service_id: demoServices[0].id,
      generation: 2,
    });
    expect(demoStates(removal, "python-http")[2]).toBe("waiting");
  });
  it("gives every kind of service made-up results, and only after it is created", () => {
    const done = sent({ state: "succeeded" });
    for (const template of bundledTemplates.filter(
      (t) => t.delivery === "terraform",
    ))
      expect(demoOutputs(done, template.name).length).toBeGreaterThan(0);
    expect(demoOutputs(sent(), "virtual-machine")).toEqual([]);
    expect(demoOutputs({ ...done, kind: "delete" }, "virtual-machine")).toEqual(
      [],
    );
    expect(demoOutputs(done, "constructor")).toEqual([]);
  });
  it("never shows examples from a forgotten month", () => {
    for (const { accepted_at } of demoOperations)
      expect(Date.now() - Date.parse(accepted_at)).toBeLessThan(3_600_000);
  });
});
