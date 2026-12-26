import { describe, expect, it } from "vitest";
import { demoOperations } from "./fixtures";
import type { WorkflowEvents } from "./workflowEvents";
import { eventNumber, replayDelay, replayFrame } from "./replayCursor";

const history: WorkflowEvents = {
  operation_id: demoOperations[0].id,
  coverage: "saved_workflow_history",
  observed_at: "2026-10-20T12:00:00Z",
  source_sha256: "a".repeat(64),
  raw_event_count: 12,
  omitted_event_count: 8,
  events: [
    {
      id: "original-run:1",
      time: "2026-10-16T12:00:00.000000001Z",
      title: "Workflow started",
      detail: "Recorded workflow start",
      status: "active",
      node: 1,
      source: "saved_history",
    },
    {
      id: "original-run:4",
      time: "2026-10-16T12:00:00.000000002Z",
      title: "Verify release · started",
      detail: "Recorded attempt: 2. Earlier attempt details may be absent.",
      status: "active",
      node: 5,
      source: "saved_history",
    },
    {
      id: "original-run:9",
      time: "2026-10-16T12:30:00Z",
      title: "Verify release · completed",
      detail: "Recorded activity return",
      status: "complete",
      node: 5,
      source: "saved_history",
    },
    {
      id: "original-run:12",
      time: "2026-10-16T12:30:01Z",
      title: "Workflow completed",
      detail: "Later terminal record",
      status: "complete",
      node: 5,
      source: "saved_history",
    },
  ],
};

describe("Recorded replay cursor", () => {
  it("reveals only the first original event initially", () => {
    const frame = replayFrame(history, 0)!;
    expect(frame.included.map((e) => e.id)).toEqual(["original-run:1"]);
    expect(frame.first).toBe(true);
    expect(frame.last).toBe(false);
    expect(JSON.stringify(frame)).not.toContain("Later terminal record");
  });
  it("keeps original event IDs, timestamp precision, attempt text and omissions", () => {
    const frame = replayFrame(history, 1)!;
    expect(frame.number).toBe(4);
    expect(frame.omittedThroughCursor).toBe(2);
    expect(frame.event.time).toBe("2026-10-16T12:00:00.000000002Z");
    expect(frame.event.detail).toContain("Recorded attempt: 2");
    expect(frame.included).toHaveLength(2);
    expect(JSON.stringify(frame)).not.toContain("Recorded activity return");
  });
  it("keeps equal-millisecond events in reviewed input order", () => {
    expect(Date.parse(history.events[0].time)).toBe(
      Date.parse(history.events[1].time),
    );
    expect(replayFrame(history, 1)!.included.map((e) => e.id)).toEqual([
      "original-run:1",
      "original-run:4",
    ]);
  });
  it("includes the terminal event only at the final cursor", () => {
    const frame = replayFrame(history, 3)!;
    expect(frame.event.title).toBe("Workflow completed");
    expect(frame.omittedThroughCursor).toBe(8);
    expect(frame.last).toBe(true);
    expect(frame.included).toEqual(history.events);
  });
  it("moving backwards removes later observations without changing the source", () => {
    const original = JSON.stringify(history);
    replayFrame(history, 3);
    expect(replayFrame(history, 1)!.included).toHaveLength(2);
    expect(JSON.stringify(history)).toBe(original);
  });
  it.each([-1, 4, 100, 0.5, NaN, Infinity, -Infinity])(
    "refuses invalid position %s",
    (index) => {
      expect(replayFrame(history, index)).toBeNull();
    },
  );
  it("does not turn unavailable coverage into playback", () => {
    expect(replayFrame({ ...history, coverage: "unavailable" }, 0)).toBeNull();
    expect(replayFrame({ ...history, events: [] }, 0)).toBeNull();
  });
  it.each(["demo", "catalog"] as const)(
    "does not replay %s records as workflow history",
    (source) => {
      expect(eventNumber({ ...history.events[0], source })).toBeNull();
      expect(
        replayFrame(
          { ...history, events: [{ ...history.events[0], source }] },
          0,
        ),
      ).toBeNull();
    },
  );
  it.each(["run:0", "run:01", "run:NaN", "run:10000"])(
    "refuses unsupported original event number %s",
    (id) => {
      expect(eventNumber({ ...history.events[0], id })).toBeNull();
    },
  );
  it("does not report a negative omission count for an inconsistent cursor", () => {
    expect(
      replayFrame(
        { ...history, events: [history.events[0], history.events[0]] },
        1,
      ),
    ).toBeNull();
  });
  it("uses a reading pace independent of recorded time gaps", () => {
    expect(replayDelay(0.5)).toBe(2400);
    expect(replayDelay(1)).toBe(1200);
    expect(replayDelay(2)).toBe(600);
    expect(replayDelay(4)).toBe(300);
  });
});
