import { describe, it, expect } from "vitest";
import { demoOperations } from "./fixtures";
import { normalizeArtifacts, reportKinds } from "./reportArtifacts";
import type { ReportId } from "./reportArtifacts";

const operation = { ...demoOperations[0], kind: "create", state: "succeeded" };
const repositoryCommit = "b".repeat(40);
function response() {
  return {
    operation_id: operation.id,
    service_id: operation.service_id,
    generation: operation.generation,
    observed_at: "2026-10-20T12:00:00Z",
    coverage: "reviewed_reports",
    repository_commit: repositoryCommit,
    records: (
      [
        "create_initial",
        "create_retry",
        "create_readback",
        "create_result",
      ] as ReportId[]
    ).map((id) => {
      const kind = reportKinds[id],
        stopped = kind.status === "checkpoint_stopped";
      return {
        id,
        title: kind.title,
        status: kind.status,
        association: kind.association,
        parent_id: kind.parent,
        started_at: id === "create_readback" ? null : "2026-10-16T12:00:00Z",
        finished_at: id === "create_readback" ? null : "2026-10-16T12:01:00Z",
        recorded_at: "2026-10-16T12:01:00Z",
        source_commit: "a".repeat(40),
        sha256: "c".repeat(64),
        href: `https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/${repositoryCommit}/evidence/service-releases/${kind.file}`,
        checks: {
          passed: stopped ? 0 : 5,
          failed: 0,
          recorded: stopped ? 0 : 5,
          expected: 5,
          missing: stopped ? 5 : 0,
        },
        metrics: [] as { key: string; seconds: number; samples: number }[],
      };
    }),
  };
}
describe("Reviewed report boundary", () => {
  function directResponse(kind: "create" | "release") {
    const value = kind === "create" ? response() : releaseResponse();
    const row = value.records[value.records.length - 1];
    return {
      ...value,
      layout: "direct_success",
      records: [
        {
          ...row,
          href: `https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/${repositoryCommit}/evidence/aws-rebuild/service-${kind}/verification.json`,
        },
      ],
    };
  }
  it.each(["create", "release"] as const)(
    "accepts only the actual direct %s report",
    (kind) => {
      const value = normalizeArtifacts(directResponse(kind), {
        ...operation,
        kind,
        generation: kind === "create" ? 1 : 2,
      });
      expect(value.layout).toBe("direct_success");
      expect(value.records.map((r) => r.id)).toEqual([`${kind}_result`]);
      expect(value.records[0].parent_id).toBeNull();
    },
  );
  it.each(["layout", "destination", "old_checkpoints", "missing_layout"])(
    "refuses a malformed direct %s",
    (change) => {
      const value = directResponse("create");
      if (change === "layout") value.layout = "arbitrary";
      if (change === "destination")
        value.records[0].href = value.records[0].href.replace(
          "service-create",
          "service-release",
        );
      if (change === "old_checkpoints") value.records = response().records;
      const malformed =
        change === "missing_layout" ? { ...value, layout: undefined } : value;
      expect(() => normalizeArtifacts(malformed, operation)).toThrow();
    },
  );
  function releaseResponse() {
    const r = response(),
      kind = reportKinds.release_result;
    return {
      ...r,
      generation: 2,
      records: [
        {
          ...r.records[3],
          id: "release_result",
          title: kind.title,
          status: kind.status,
          association: kind.association,
          parent_id: null,
          checks: {
            passed: 12,
            failed: 0,
            recorded: 12,
            expected: 12,
            missing: 0,
          },
          href: `https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/${repositoryCommit}/evidence/service-releases/${kind.file}`,
          metrics: [
            { key: "replacement_to_result", seconds: 15.8927, samples: 1 },
          ],
        },
      ],
    };
  }
  it("keeps a release metric as one historical sample", () => {
    const view = normalizeArtifacts(releaseResponse(), {
      ...operation,
      kind: "release",
      generation: 2,
    });
    expect(view.records.map((r) => r.id)).toEqual(["release_result"]);
    expect(view.records[0].metrics[0]).toEqual({
      key: "replacement_to_result",
      seconds: 15.8927,
      samples: 1,
    });
  });
  it.each([NaN, Infinity, -1, true, "15"])(
    "refuses invalid release measurement %s",
    (seconds) => {
      const r = releaseResponse();
      const malformed = {
        ...r,
        records: r.records.map((row) => ({
          ...row,
          metrics: [{ key: "replacement_to_result", seconds, samples: 1 }],
        })),
      };
      expect(() =>
        normalizeArtifacts(malformed, {
          ...operation,
          kind: "release",
          generation: 2,
        }),
      ).toThrow();
    },
  );
  it("keeps the two stopped checkpoints and earlier readback with the final create report", () => {
    const view = normalizeArtifacts(response(), operation);
    expect(view.records.map((r) => r.id)).toEqual([
      "create_initial",
      "create_retry",
      "create_readback",
      "create_result",
    ]);
    expect(view.records[0].checks).toMatchObject({
      passed: 0,
      recorded: 0,
      expected: 5,
      missing: 5,
    });
    expect(view.records[2].association).toBe("readback_digest");
  });
  it("strips arbitrary report payloads and extra metadata", () => {
    const r = response();
    const value = {
      ...r,
      records: r.records.map((v) => ({
        ...v,
        result: { secret: "private-token" },
        private_url: "private-token",
      })),
    };
    expect(JSON.stringify(normalizeArtifacts(value, operation))).not.toContain(
      "private-token",
    );
  });
  it.each(["operation_id", "service_id", "generation"])(
    "refuses mismatched %s",
    (key) => {
      expect(() =>
        normalizeArtifacts({ ...response(), [key]: "other" }, operation),
      ).toThrow();
    },
  );
  it.each([
    "https://untrusted.invalid/secret",
    "https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/main/evidence/service-releases/aws-create-check.json",
  ])("refuses an unpinned report destination %s", (href) => {
    const r = response();
    r.records[0].href = href;
    expect(() => normalizeArtifacts(r, operation)).toThrow();
  });
  it.each([
    "missing_failure",
    "reorder",
    "duplicate",
    "parent",
    "title",
    "status",
    "sha",
    "counts",
    "false_pass",
    "date",
    "metric",
  ])("refuses malformed %s", (change) => {
    const r = response();
    if (change === "missing_failure") r.records.shift();
    if (change === "reorder") r.records.reverse();
    if (change === "duplicate") r.records[1] = r.records[0];
    if (change === "parent") r.records[2].parent_id = "create_result";
    if (change === "title")
      r.records[0].title = "private-token" as (typeof r.records)[0]["title"];
    if (change === "status") r.records[0].status = "verified";
    if (change === "sha") r.records[0].sha256 = "not a digest";
    if (change === "counts") r.records[0].checks.missing = 0;
    if (change === "false_pass") r.records[3].checks.passed = 0;
    if (change === "date") r.records[0].recorded_at = "not a date";
    if (change === "metric")
      r.records[0].metrics = [
        { key: "replacement_to_result", seconds: 1, samples: 1 },
      ];
    expect(() => normalizeArtifacts(r, operation)).toThrow();
  });
  it("does not attach create reports to a release", () =>
    expect(() =>
      normalizeArtifacts(response(), { ...operation, kind: "release" }),
    ).toThrow());
  it("represents missing reports without inventing a result", () =>
    expect(
      normalizeArtifacts(
        { ...response(), coverage: "unavailable", records: [] },
        operation,
      ).records,
    ).toEqual([]));
});
