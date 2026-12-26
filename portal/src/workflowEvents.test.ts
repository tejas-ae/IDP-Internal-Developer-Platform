import { describe, it, expect } from "vitest";
import { demoOperations } from "./fixtures";
import { normalizeWorkflowEvents } from "./workflowEvents";

type FixtureEvent = {
  id: string;
  event_id: number;
  time: string;
  kind: string;
  title: string;
  status: string;
  node: number | null;
  activity: string | null;
  attempt: number | null;
};

const operation = {
  ...demoOperations[0],
  state: "succeeded",
  workflow_id: "example-workflow",
  workflow_run_id: "original-run",
};
const response = () => ({
  operation_id: operation.id,
  service_id: operation.service_id,
  generation: operation.generation,
  workflow_id: operation.workflow_id,
  workflow_run_id: operation.workflow_run_id,
  observed_at: "2026-10-20T12:00:00Z",
  coverage: "saved_workflow_history",
  source_sha256: "a".repeat(64),
  raw_event_count: 6,
  omitted_event_count: 3,
  events: [
    {
      id: "original-run:1",
      event_id: 1,
      time: "2026-10-16T12:00:00.000000001Z",
      kind: "workflow_started",
      title: "Workflow started",
      status: "active",
      node: 1,
      activity: null,
      attempt: null,
    },
    {
      id: "original-run:4",
      event_id: 4,
      time: "2026-10-16T12:00:04Z",
      kind: "activity_started",
      title: "Verify release · started",
      status: "active",
      node: 5,
      activity: "verify_aws_release_v1",
      attempt: 2,
    },
    {
      id: "original-run:6",
      event_id: 6,
      time: "2026-10-16T12:00:06Z",
      kind: "workflow_completed",
      title: "Workflow completed",
      status: "complete",
      node: 5,
      activity: null,
      attempt: null,
    },
  ] as FixtureEvent[],
});
describe("Saved workflow event boundary", () => {
  it("keeps actual source times and recorded attempt separate from current state", () => {
    const result = normalizeWorkflowEvents(response(), operation);
    expect(result.events[0].time).toBe("2026-10-16T12:00:00.000000001Z");
    expect(result.events[1].detail).toContain("Recorded attempt: 2");
    expect(result.events.every((e) => e.source === "saved_history")).toBe(true);
    expect(result.omitted_event_count).toBe(3);
  });
  it("strips unexpected private payloads", () => {
    const data = response();
    const value = {
      ...data,
      events: data.events.map((e) => ({
        ...e,
        result: "private-token",
        input: { secret: "private-token" },
      })),
    };
    expect(
      JSON.stringify(normalizeWorkflowEvents(value, operation)),
    ).not.toContain("private-token");
  });
  it.each(["operation_id", "service_id", "workflow_id", "workflow_run_id"])(
    "rejects mismatched %s",
    (key) => {
      expect(() =>
        normalizeWorkflowEvents(
          { ...response(), [key]: "different-source" },
          operation,
        ),
      ).toThrow();
    },
  );
  it.each([
    "duplicate",
    "backwards",
    "title",
    "status",
    "node",
    "attempt",
    "prototype",
    "incomplete",
  ])("rejects inconsistent %s", (change) => {
    const data = response();
    if (change === "duplicate") data.events[1].event_id = 1;
    if (change === "backwards") data.events[1].time = "2026-10-15T12:00:00Z";
    if (change === "title") data.events[1].title = "private-token";
    if (change === "status") data.events[1].status = "complete";
    if (change === "node") data.events[1].node = 2;
    if (change === "attempt") data.events[1].attempt = 0;
    if (change === "prototype") data.events[1].activity = "constructor";
    if (change === "incomplete") data.events.pop();
    expect(() => normalizeWorkflowEvents(data, operation)).toThrow();
  });
  it("does not silently accept invalid omission counts", () => {
    expect(() =>
      normalizeWorkflowEvents(
        { ...response(), omitted_event_count: 0 },
        operation,
      ),
    ).toThrow();
  });
  it("requires a terminal event consistent with the catalog", () => {
    expect(() =>
      normalizeWorkflowEvents(response(), { ...operation, state: "failed" }),
    ).toThrow();
  });
  it("keeps an unmapped activity outside the conceptual graph", () => {
    const data = response();
    data.events[1] = {
      ...data.events[1],
      activity: "other",
      title: "Unmapped activity · started",
      node: null,
    };
    expect(normalizeWorkflowEvents(data, operation).events[1].node).toBeNull();
  });
  it("represents missing exports without invented events", () => {
    expect(
      normalizeWorkflowEvents(
        { ...response(), coverage: "unavailable", events: [] },
        operation,
      ).events,
    ).toEqual([]);
  });
});
