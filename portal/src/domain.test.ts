import { describe, it, expect } from "vitest";
import {
  demoEvents,
  demoOperations,
  demoProjection,
  demoServices,
} from "./demo";
import {
  describeSteps,
  duration,
  nodeFor,
  normalizeOperation,
  normalizeService,
  operationStatus,
  project,
  snapshotEvents,
  validCommit,
  shownSteps,
  validName,
  visibleSteps,
} from "./domain";

describe("Catalog facts and journey projection", () => {
  it("keeps unknown intermediate steps unknown even after success", () => {
    const op = {
      ...demoOperations[0],
      state: "succeeded",
      execution_step: "complete",
      delivery_status: "held",
    };
    expect(operationStatus(op).tone).toBe("complete");
    expect(project(op)).toEqual([
      "complete",
      "unknown",
      "unknown",
      "unknown",
      "unknown",
      "complete",
    ]);
  });
  it("records acceptance without claiming held work started", () => {
    expect(
      project({
        ...demoOperations[0],
        state: "accepted",
        execution_step: "accepted",
        delivery_status: "held",
      }),
    ).toEqual([
      "complete",
      "waiting",
      "unknown",
      "unknown",
      "unknown",
      "unknown",
    ]);
  });
  it("does not invent deletion progress or resource absence", () => {
    expect(
      project({
        ...demoOperations[2],
        execution_step: "deleting",
        state: "running",
        delivery_status: "delivered",
      }),
    ).toEqual([
      "complete",
      "unknown",
      "unknown",
      "unknown",
      "unknown",
      "unknown",
    ]);
  });
  describe("A service that only needs Terraform", () => {
    const machine = "virtual-machine",
      finished = demoOperations[4],
      waiting = {
        ...finished,
        state: "accepted",
        execution_step: "accepted",
        delivery_status: "held",
        finished_at: null,
      };
    it("has three steps, and no release", () => {
      expect(visibleSteps("create", machine)).toEqual([0, 2, 5]);
      expect(visibleSteps("delete", machine)).toEqual([0, 2, 5]);
      expect(visibleSteps("release", machine)).toEqual([]);
      expect(visibleSteps("release")).toEqual([0, 1, 3, 4, 5]);
    });
    it("waits for the operator at the step that needs one", () => {
      for (const kind of ["create", "delete"])
        expect(project({ ...waiting, kind }, machine)).toEqual([
          "complete",
          "unknown",
          "waiting",
          "unknown",
          "unknown",
          "unknown",
        ]);
    });
    it("shows a running removal at the step that Terraform does", () => {
      const removal = {
        ...waiting,
        kind: "delete",
        state: "running",
        execution_step: "provisioning",
        delivery_status: "delivered",
      };
      expect(nodeFor(removal)).toBe(2);
      expect(project(removal, machine)[2]).toBe("active");
    });
    it("counts the applied plan as recorded only when the result was taken", () => {
      expect(project(finished, machine)).toEqual([
        "complete",
        "unknown",
        "complete",
        "unknown",
        "unknown",
        "complete",
      ]);
      const refused = { ...finished, state: "cancelled" };
      expect(project(refused, machine)[2]).toBe("unknown");
      expect(project(refused, machine)[5]).toBe("unknown");
    });
    it("explains each step for this kind of request", () => {
      const create = describeSteps("create", machine),
        remove = describeSteps("delete", machine);
      expect(create[2].title).toBe("Provision infrastructure");
      expect(create[2].description).toContain(
        "creates what the template lists",
      );
      expect(remove[2].title).toBe("Remove the resources");
      expect(remove[5].title).toBe("Verify resource absence");
      expect(describeSteps("create")[2].description).toContain("scoped");
      expect(describeSteps("delete")[2].title).toBe("Ordered service removal");
    });
  });
  it("says that the platform has started before its workflow runs", () => {
    const started = {
      ...demoOperations[0],
      state: "accepted",
      execution_step: "preparing",
      delivery_status: "pending",
    };
    expect(operationStatus(started)).toEqual({
      label: "Starting",
      tone: "active",
    });
    expect(project(started)[1]).toBe("active");
    expect(
      operationStatus({
        ...started,
        execution_step: "reconciliation_required",
      }).label,
    ).toBe("Needs reconciliation");
  });
  it("gives terminal failures priority over a stale delivery flag", () =>
    expect(
      operationStatus({
        ...demoOperations[0],
        state: "failed",
        delivery_status: "held",
      }).tone,
    ).toBe("failed"));
  it("shows only acceptance and outcome for an unknown kind of request", () => {
    expect(shownSteps("rename")).toEqual([0, 5]);
    expect(shownSteps()).toEqual([0, 1, 2, 3, 4, 5]);
    expect(shownSteps("delete", "virtual-machine")).toEqual([0, 2, 5]);
  });
  it("does not map a new executor step onto an existing step", () =>
    expect(
      project({ ...demoOperations[0], execution_step: "future_step" }).slice(1),
    ).toEqual(Array(5).fill("unknown")));
  it("shows only available timestamp events", () =>
    expect(snapshotEvents(demoOperations[0]).map((x) => x.id)).toEqual([
      demoOperations[0].id + ":accepted",
    ]));
  it("does not expose private operation results or arbitrary API fields", () => {
    const op = normalizeOperation({
      ...demoOperations[0],
      result: { token: "private" },
      credentials: "private",
    });
    expect(op).not.toHaveProperty("result");
    expect(op).not.toHaveProperty("credentials");
    expect(
      normalizeService({ ...demoServices[0], private_connection: "private" }),
    ).not.toHaveProperty("private_connection");
  });
  it("refuses malformed catalog generations", () =>
    expect(() =>
      normalizeService({ ...demoServices[0], generation: 1.2 }),
    ).toThrow());
  it("does not turn missing or invalid time into a duration", () => {
    expect(duration(demoOperations[0])).toBe("Not recorded");
    expect(duration({ ...demoOperations[0], finished_at: "invalid" })).toBe(
      "Unavailable",
    );
  });
  it("replays only explicit illustrative events", () => {
    expect(demoProjection(0)).toEqual([
      "complete",
      "waiting",
      "waiting",
      "waiting",
      "waiting",
      "waiting",
    ]);
    expect(demoProjection(demoEvents.length - 1)[2]).toBe("active");
  });
  it.each(["a", "bad name", "Uppercase", "1service", "x".repeat(41)])(
    "refuses unsupported service name %s",
    (value) => expect(validName(value)).toBe(false),
  );
  it("requires a full lowercase source revision", () => {
    expect(validCommit("a".repeat(40))).toBe(true);
    expect(validCommit("A".repeat(40))).toBe(false);
    expect(validCommit("a".repeat(7))).toBe(false);
  });
});
