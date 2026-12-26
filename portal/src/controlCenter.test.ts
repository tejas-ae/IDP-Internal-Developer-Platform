import { describe, expect, it } from "vitest";
import { demoOperations, demoServices } from "./fixtures";
import type { OperationEvidence } from "./history";
import {
  currentReferences,
  currentRequest,
  currentRequests,
  listedRequest,
  loadedRequests,
  matchesRequest,
  observationAge,
} from "./controlCenter";

const service = demoServices[1],
  operation = demoOperations[1];
const evidence: OperationEvidence = {
  operation_id: operation.id,
  service_id: service.id,
  generation: service.generation,
  observed_at: "2026-10-21T12:00:00Z",
  coverage: "catalog_summary",
  records: [
    {
      id: `${operation.id}:acceptance`,
      label: "Request acceptance",
      value: "accepted",
      kind: "catalog",
      node: 0,
      recorded_at: operation.accepted_at,
      href: null,
    },
    {
      id: `${operation.id}:image_digest`,
      label: "Recorded image digest",
      value: "sha256:" + "a".repeat(64),
      kind: "reference",
      node: null,
      recorded_at: null,
      href: null,
    },
  ],
};
describe("Current service facts and bounded request coverage", () => {
  it("accepts only the service's current request identity", () =>
    expect(currentRequest(service, operation)).toBe(operation));
  it.each(["service", "generation", "operation", "missing"])(
    "rejects a mismatched %s request",
    (change) => {
      const candidate =
        change === "missing"
          ? null
          : {
              ...operation,
              ...(change === "service"
                ? { service_id: "another-service" }
                : change === "generation"
                  ? { generation: 1 }
                  : { id: "another-operation" }),
            };
      expect(currentRequest(service, candidate)).toBeNull();
    },
  );
  it("does not require a list summary to carry the operation ID", () =>
    expect(
      currentRequest({ ...service, operation_id: undefined }, operation),
    ).toBe(operation));
  it("excludes older generations, off-page services and duplicate requests", () => {
    expect(
      loadedRequests(
        [service],
        [
          operation,
          operation,
          { ...operation, id: "old", generation: 1 },
          demoOperations[0],
        ],
      ),
    ).toEqual([operation]);
  });
  it("returns no loaded requests rather than treating unread services as complete", () =>
    expect(loadedRequests(demoServices, [])).toEqual([]));
  it("does not mix a later generation into an earlier service snapshot", () =>
    expect(
      loadedRequests([{ ...service, generation: 1 }], [operation]),
    ).toEqual([]));
  describe("The status in the list of services", () => {
    const listed = {
      ...service,
      generation: 1,
      operation_id: "listed",
      operation_kind: "create",
      operation_state: "accepted",
      operation_step: "accepted",
      operation_accepted_at: "2026-12-25T15:46:41Z",
      operation_delivery: "pending",
    };
    it("shows a request that nobody opened yet", () => {
      const [request] = currentRequests([listed], []);
      expect(request).toMatchObject({ id: "listed", state: "accepted" });
      expect(matchesRequest(request, "operator")).toBe(true);
    });
    it("prefers the complete request and puts the newest first", () => {
      const opened = {
        ...operation,
        service_id: "b",
        generation: 1,
        accepted_at: "2026-12-24T10:00:00Z",
      };
      const other = { ...service, id: "b", generation: 1 };
      expect(
        currentRequests([other, listed], [opened]).map((o) => o.id),
      ).toEqual(["listed", opened.id]);
    });
    it("claims nothing when an older API does not say it", () => {
      expect(listedRequest(service)).toBeNull();
      expect(currentRequests([service], [])).toEqual([]);
    });
  });
  it("includes held requests only in the operator category", () => {
    expect(matchesRequest(operation, "operator")).toBe(true);
    expect(matchesRequest(operation, "attention")).toBe(false);
  });
  it.each(["failed", "quarantined", "reconciliation_required"])(
    "includes %s in attention",
    (condition) => {
      const candidate = {
        ...operation,
        state: condition === "failed" ? "failed" : "running",
        delivery_status:
          condition === "quarantined" ? "quarantined" : "delivered",
        dispatch_state: "ready",
        execution_step:
          condition === "reconciliation_required" ? condition : "provisioning",
      };
      expect(matchesRequest(candidate, "attention")).toBe(true);
      expect(matchesRequest(candidate, "operator")).toBe(false);
    },
  );
  it("terminal success takes priority over old held metadata", () => {
    const done = { ...operation, state: "succeeded" };
    expect(matchesRequest(done, "operator")).toBe(false);
    expect(matchesRequest(done, "attention")).toBe(false);
    expect(matchesRequest(done, "all")).toBe(true);
  });
  it("projects current source/image references without catalog outcome rows", () =>
    expect(
      currentReferences(service, operation, evidence).map((r) => r.id),
    ).toEqual([`${operation.id}:image_digest`]));
  it.each(["service", "generation", "operation"])(
    "refuses %s evidence from another selection",
    (change) => {
      const other = {
        ...evidence,
        ...(change === "service"
          ? { service_id: "another-service" }
          : change === "generation"
            ? { generation: 1 }
            : { operation_id: "another-operation" }),
      };
      expect(currentReferences(service, operation, other)).toEqual([]);
    },
  );
  it("does not substitute historical success for current-generation evidence", () =>
    expect(
      currentReferences(service, { ...operation, generation: 1 }, evidence),
    ).toEqual([]));
  it("keeps missing evidence empty", () =>
    expect(currentReferences(service, operation, null)).toEqual([]));
  const now = Date.parse("2026-10-21T12:00:00Z");
  it.each([
    [null, "No dated observation"],
    ["invalid", "No dated observation"],
    ["2026-10-21T12:00:01Z", "Observation is ahead of this browser's clock"],
    ["2026-10-21T11:59:01Z", "Less than a minute old"],
    ["2026-10-21T11:59:00Z", "1m old"],
    ["2026-10-21T11:00:00Z", "1h old"],
    ["2026-10-16T12:00:00Z", "5d old"],
  ])(
    "labels observation age for %s without a freshness objective",
    (time, label) => expect(observationAge(time, now)).toBe(label),
  );
  it("does not hide an invalid local clock", () =>
    expect(observationAge(service.observed_at, NaN)).toBe(
      "No dated observation",
    ));
});
