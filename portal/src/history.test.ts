import { describe, expect, it } from "vitest";
import { demoOperations } from "./fixtures";
import { appendHistory, normalizeEvidence, normalizeHistory } from "./history";
import type { OperationPage } from "./history";

const operation = demoOperations[0];
const page = (generations: number[], cursor: number | null = null) => ({
  service_id: operation.service_id,
  items: generations.map((generation) => ({
    ...operation,
    id: `operation-${generation}`,
    generation,
  })),
  next_before_generation: cursor,
  observed_at: "2026-10-20T01:00:00Z",
  coverage: "operation_snapshots",
});
describe("Stored operation history", () => {
  it("strips private result fields from history responses", () => {
    const response = page([3, 2], 2);
    const items = response.items.map((o) => ({
      ...o,
      result: { token: "private" },
    }));
    expect(
      normalizeHistory({ ...response, items }, operation.service_id).items[0],
    ).not.toHaveProperty("result");
  });
  it.each([
    page([1, 2]),
    page([2, 2]),
    page([2], 3),
    page([], 1),
    { ...page([2]), service_id: "another-team-service" },
    { ...page([2]), observed_at: "invalid" },
    page(Array(26).fill(1)),
  ])("rejects inconsistent or unbounded history %#", (response) => {
    expect(() => normalizeHistory(response, operation.service_id)).toThrow();
  });
  it("refuses a newer row on an older-page request", () => {
    expect(() =>
      normalizeHistory(page([3]), operation.service_id, 3),
    ).toThrow();
  });
  it("preserves the newest-page observation while appending older generations", () => {
    const first = normalizeHistory(page([4, 3], 3), operation.service_id);
    const older = normalizeHistory(
      { ...page([2, 1]), observed_at: "2026-10-20T02:00:00Z" },
      operation.service_id,
      3,
    );
    const merged = appendHistory(first, older);
    expect(merged.items.map((o) => o.generation)).toEqual([4, 3, 2, 1]);
    expect(merged.observed_at).toBe(first.observed_at);
    expect(merged.next_before_generation).toBeNull();
  });
  it("rejects a late page for another service", () => {
    expect(() =>
      appendHistory(normalizeHistory(page([2], 2), operation.service_id), {
        ...normalizeHistory(page([1]), operation.service_id),
        service_id: "another-service",
      }),
    ).toThrow();
  });
  it("keeps the in-memory history window bounded", () => {
    const first = page(
      Array.from({ length: 190 }, (_, i) => 300 - i),
      111,
    ) as OperationPage;
    const older = normalizeHistory(
      page(
        Array.from({ length: 25 }, (_, i) => 110 - i),
        86,
      ),
      operation.service_id,
      111,
    );
    expect(appendHistory(first, older).items).toHaveLength(200);
  });
});
const evidence = () => ({
  operation_id: operation.id,
  service_id: operation.service_id,
  generation: operation.generation,
  observed_at: "2026-10-20T01:00:00Z",
  coverage: "catalog_summary",
  records: [
    {
      id: operation.id + ":executor_source",
      label: "untrusted label",
      value: "a".repeat(40),
      kind: "source",
      node: null,
      recorded_at: null,
      href:
        "https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/" +
        "a".repeat(40),
    },
  ],
});
describe("Operation evidence boundary", () => {
  it("uses a fixed label and source destination", () => {
    expect(normalizeEvidence(evidence(), operation).records[0].label).toBe(
      "Recorded executor source",
    );
  });
  const record = (key: string, value: string, label = "Machine ID") => ({
    id: `${operation.id}:${key}`,
    label,
    value,
    kind: "anything",
    node: null,
    recorded_at: null as string | null,
    href: null as string | null,
  });
  const withRecords = (...records: object[]) => ({ ...evidence(), records });
  it("shows what a finished service gives its owner, in the words of the template", () => {
    const shown = normalizeEvidence(
      withRecords(record("output_instance_id", "i-0123456789abcdef0")),
      operation,
    ).records[0];
    expect(shown).toMatchObject({
      label: "Machine ID",
      value: "i-0123456789abcdef0",
      kind: "output",
      node: 5,
    });
  });
  it("shows which database a release has connected, with everything else about it", () => {
    const shown = normalizeEvidence(
      withRecords(
        record("database", "orders", "any label"),
        record("output_address", "http://app.example/", "Address"),
      ),
      operation,
    ).records;
    // The request says it, so it belongs to the first step and has no time of its own.
    expect(shown[0]).toMatchObject({
      label: "Database",
      value: "orders",
      kind: "catalog",
      node: 0,
      recorded_at: null,
    });
    expect(shown[1].value).toBe("http://app.example/");
  });
  it("shows why an operator refused a request, with its date", () => {
    const reason = {
      ...record("reason", "Use the shared machine instead", "any label"),
      recorded_at: "2026-10-20T01:00:00Z",
    };
    expect(
      normalizeEvidence(withRecords(reason), operation).records[0],
    ).toMatchObject({ label: "Reason", kind: "catalog", node: 5 });
    expect(() =>
      normalizeEvidence(
        withRecords({ ...reason, recorded_at: null }),
        operation,
      ),
    ).toThrow();
  });
  it.each([
    ["a link", { href: "https://untrusted.invalid" }],
    ["an empty value", { value: "" }],
    ["a very long value", { value: "x".repeat(401) }],
    ["no label", { label: "" }],
    ["a strange name", { id: `${operation.id}:output_../x` }],
    ["another operation", { id: "other:output_instance_id" }],
  ])("refuses a result with %s", (_, change) =>
    expect(() =>
      normalizeEvidence(
        withRecords({ ...record("output_instance_id", "i-0"), ...change }),
        operation,
      ),
    ).toThrow(),
  );
  it("refuses a private or arbitrary source destination", () => {
    const response = evidence();
    response.records[0].href = "https://untrusted.invalid/token";
    expect(() => normalizeEvidence(response, operation)).toThrow();
  });
  it("refuses evidence for another operation", () => {
    expect(() =>
      normalizeEvidence({ ...evidence(), operation_id: "other" }, operation),
    ).toThrow();
  });
  it("does not allow unknown proof types through object prototypes", () => {
    const response = evidence();
    response.records[0].id = operation.id + ":constructor";
    expect(() => normalizeEvidence(response, operation)).toThrow();
  });
  it("refuses duplicate proof identities", () => {
    const response = evidence();
    response.records.push(response.records[0]);
    expect(() => normalizeEvidence(response, operation)).toThrow();
  });
});
