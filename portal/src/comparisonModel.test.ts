import { describe, expect, it } from "vitest";
import { demoOperations, demoServices } from "./fixtures";
import type { Operation } from "./domain";
import type { OperationEvidence, OperationPage } from "./history";
import {
  comparisonOperations,
  comparisonPair,
  comparisonReference,
  deliveryAttempts,
  intervalLabel,
  recordedInterval,
  referenceDifference,
} from "./comparisonModel";

const service = demoServices[1],
  current = demoOperations[1];
const prior: Operation = {
  ...current,
  id: "prior-request",
  generation: 1,
  kind: "create",
  state: "succeeded",
  accepted_at: "2026-10-16T12:00:00.000Z",
  finished_at: "2026-10-16T12:01:09.600Z",
  requested_source_commit: null,
};
const page: OperationPage = {
  service_id: service.id,
  coverage: "operation_snapshots",
  observed_at: "2026-10-21T12:00:00Z",
  next_before_generation: null,
  items: [current, prior],
};
const evidence: OperationEvidence = {
  operation_id: prior.id,
  service_id: prior.service_id,
  generation: 1,
  observed_at: page.observed_at,
  coverage: "catalog_summary",
  records: [
    {
      id: `${prior.id}:image_digest`,
      label: "Recorded image digest",
      value: "sha256:" + "a".repeat(64),
      kind: "reference",
      node: null,
      href: null,
      recorded_at: null,
    },
  ],
};

describe("Same-service historical request comparisons", () => {
  it("uses two loaded generations while preserving input order and identities", () => {
    const reversed = { ...page, items: [prior, current] };
    expect(comparisonOperations(service, reversed)).toEqual([current, prior]);
    expect(reversed.items).toEqual([prior, current]);
  });
  it.each(["service", "future", "current-id", "zero", "fraction"])(
    "excludes a %s request mismatch",
    (change) => {
      const changed = {
        ...current,
        ...(change === "service"
          ? { service_id: "other" }
          : change === "future"
            ? { generation: 3 }
            : change === "current-id"
              ? { id: "not-current" }
              : change === "zero"
                ? { generation: 0 }
                : { generation: 1.5 }),
      };
      expect(
        comparisonOperations(service, { ...page, items: [changed, prior] }),
      ).toEqual([prior]);
    },
  );
  it("excludes duplicates by ID or generation without inventing missing generations", () => {
    expect(
      comparisonOperations(service, {
        ...page,
        items: [
          current,
          prior,
          prior,
          { ...prior, id: "same-generation" },
          { ...prior, generation: 2 },
        ],
      }),
    ).toEqual([current, prior]);
  });
  it("keeps absent and foreign history unavailable", () => {
    expect(comparisonOperations(undefined, page)).toEqual([]);
    expect(comparisonOperations(service, null)).toEqual([]);
    expect(
      comparisonOperations(service, { ...page, service_id: "foreign" }),
    ).toEqual([]);
  });
  it("compares create versus release without asserting comparable performance", () =>
    expect(comparisonPair(page.items, current.id, prior.id)).toEqual([
      current,
      prior,
    ]));
  it.each(["same", "missing", "foreign", "same-generation"])(
    "rejects a %s pair",
    (change) => {
      const right =
        change === "foreign"
          ? { ...prior, service_id: "foreign" }
          : change === "same-generation"
            ? { ...prior, generation: 2 }
            : prior;
      expect(
        comparisonPair(
          [current, right],
          current.id,
          change === "same"
            ? current.id
            : change === "missing"
              ? "missing"
              : right.id,
        ),
      ).toBeNull();
    },
  );
  it("reports a recorded catalog interval rounded for display", () => {
    expect(recordedInterval(prior)).toBe(69600);
    expect(intervalLabel(recordedInterval(prior))).toBe("1m 10s");
    expect(prior.finished_at).toBe("2026-10-16T12:01:09.600Z");
  });
  it.each([
    "missing",
    "invalid-start",
    "invalid-end",
    "backwards",
    "nonterminal",
  ])("does not fabricate a %s interval", (change) => {
    const candidate = {
      ...prior,
      ...(change === "missing"
        ? { finished_at: null }
        : change === "invalid-start"
          ? { accepted_at: "invalid" }
          : change === "invalid-end"
            ? { finished_at: "invalid" }
            : change === "backwards"
              ? { finished_at: "2026-10-15T12:00:00Z" }
              : { state: "running" }),
    };
    expect(recordedInterval(candidate)).toBeNull();
    expect(intervalLabel(recordedInterval(candidate))).toBe(
      "Not recorded or invalid",
    );
  });
  it("retains a zero-length terminal interval without claiming a speedup", () =>
    expect(recordedInterval({ ...prior, finished_at: prior.accepted_at })).toBe(
      0,
    ));
  it("reads requested source from its exact catalog operation, separately from result references", () => {
    expect(
      comparisonReference(
        { ...prior, requested_source_commit: "b".repeat(40) },
        null,
        "requested_source",
      ),
    ).toBe("b".repeat(40));
    expect(comparisonReference(prior, evidence, "requested_source")).toBeNull();
  });
  it("rejects malformed requested revisions", () =>
    expect(
      comparisonReference(
        { ...prior, requested_source_commit: "main" },
        evidence,
        "requested_source",
      ),
    ).toBeNull());
  it("keeps a valid historical image anchored to its selected operation", () =>
    expect(comparisonReference(prior, evidence, "image_digest")).toBe(
      evidence.records[0].value,
    ));
  it.each([
    "service",
    "operation",
    "generation",
    "record-id",
    "duplicate",
    "catalog",
    "malformed",
  ])("rejects %s result-reference substitution", (change) => {
    const changed = {
      ...evidence,
      ...(change === "service"
        ? { service_id: "foreign" }
        : change === "operation"
          ? { operation_id: current.id }
          : change === "generation"
            ? { generation: 2 }
            : {
                records:
                  change === "duplicate"
                    ? [...evidence.records, ...evidence.records]
                    : [
                        {
                          ...evidence.records[0],
                          ...(change === "record-id"
                            ? { id: current.id + ":image_digest" }
                            : change === "catalog"
                              ? { kind: "catalog" as const }
                              : { value: "sha256:not-a-digest" }),
                        },
                      ],
              }),
    };
    expect(comparisonReference(prior, changed, "image_digest")).toBeNull();
  });
  it("does not treat two missing references as equal or one missing reference as different", () => {
    expect(referenceDifference(null, null)).toBe("Comparison unavailable");
    expect(referenceDifference("a", null)).toBe("Comparison unavailable");
    expect(referenceDifference("a", "a")).toBe("Same recorded value");
    expect(referenceDifference("a", "b")).toBe("Different recorded values");
  });
  it("preserves catalog delivery counts without labeling them workflow retries", () => {
    expect(deliveryAttempts({ ...prior, delivery_attempts: 0 })).toBe("0");
    expect(deliveryAttempts({ ...prior, delivery_attempts: 2 })).toBe("2");
    expect(deliveryAttempts({ ...prior, delivery_attempts: -1 })).toBe(
      "Unavailable",
    );
    expect(deliveryAttempts({ ...prior, delivery_attempts: 1.5 })).toBe(
      "Unavailable",
    );
  });
});
