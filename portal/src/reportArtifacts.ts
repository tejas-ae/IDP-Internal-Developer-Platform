import type { Operation } from "./domain";

export const reportKinds = {
  create_initial: {
    file: "aws-create-check.json",
    title: "Initial create checkpoint",
    status: "checkpoint_stopped",
    association: "linked_digest",
    parent: "create_result",
  },
  create_retry: {
    file: "aws-create-recovery-check.json",
    title: "Create continuation checkpoint",
    status: "checkpoint_stopped",
    association: "linked_digest",
    parent: "create_result",
  },
  create_readback: {
    file: "aws-create-identity-readback.json",
    title: "Earlier absence readback",
    status: "historical_readback",
    association: "readback_digest",
    parent: "create_retry",
  },
  create_result: {
    file: "aws-create-identity-recovery-check.json",
    title: "Recorded create verification",
    status: "verified",
    association: "operation_identity",
    parent: null,
  },
  release_result: {
    file: "aws-release-check.json",
    title: "Recorded release verification",
    status: "verified",
    association: "operation_identity",
    parent: null,
  },
} as const;
export type ReportId = keyof typeof reportKinds;
type Counts = {
  passed: number;
  failed: number;
  recorded: number;
  expected: number;
  missing: number;
};
export type ReportArtifact = {
  id: ReportId;
  title: string;
  status: string;
  association: string;
  parent_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  recorded_at: string;
  source_commit: string;
  sha256: string;
  href: string;
  checks: Counts;
  metrics: { key: "replacement_to_result"; seconds: number; samples: 1 }[];
};
export type ArtifactView = {
  operation_id: string;
  observed_at: string;
  coverage: "unavailable" | "reviewed_reports";
  repository_commit?: string;
  records: ReportArtifact[];
  layout?: "recovery" | "direct_success";
};
const timestamp = (x: unknown): x is string =>
  typeof x === "string" &&
  x.length <= 40 &&
  /(?:Z|[+-]\d\d:\d\d)$/.test(x) &&
  Number.isFinite(Date.parse(x));
const commit = (x: unknown): x is string =>
  typeof x === "string" && /^[a-f0-9]{40}$/.test(x);
export function normalizeArtifacts(
  value: unknown,
  operation: Operation,
): ArtifactView {
  const x = value as Record<string, unknown> | null;
  if (
    !x ||
    x.operation_id !== operation.id ||
    x.service_id !== operation.service_id ||
    x.generation !== operation.generation ||
    !timestamp(x.observed_at) ||
    !Array.isArray(x.records)
  )
    throw Error("Unsupported report view");
  if (x.coverage === "unavailable" && x.records.length === 0)
    return {
      operation_id: operation.id,
      observed_at: x.observed_at,
      coverage: "unavailable",
      records: [],
    };
  if (
    x.layout !== undefined &&
    x.layout !== "recovery" &&
    x.layout !== "direct_success"
  )
    throw Error("Unsupported report layout");
  const direct = x.layout === "direct_success";
  const ids =
    operation.kind === "create"
      ? direct
        ? ["create_result"]
        : ["create_initial", "create_retry", "create_readback", "create_result"]
      : operation.kind === "release"
        ? ["release_result"]
        : [];
  if (
    x.coverage !== "reviewed_reports" ||
    !commit(x.repository_commit) ||
    operation.state !== "succeeded" ||
    !ids.length ||
    x.records.length !== ids.length
  )
    throw Error("Incomplete reviewed report bundle");
  const repositoryCommit = x.repository_commit;
  const records = x.records.map(
    (r: Record<string, unknown>, i): ReportArtifact => {
      if (
        !r ||
        typeof r.id !== "string" ||
        !Object.hasOwn(reportKinds, r.id) ||
        r.id !== ids[i]
      )
        throw Error("Unsupported report identity");
      const id = r.id as ReportId,
        expected = reportKinds[id];
      if (
        r.title !== expected.title ||
        r.status !== expected.status ||
        r.association !== expected.association ||
        r.parent_id !== expected.parent ||
        !commit(r.source_commit) ||
        typeof r.sha256 !== "string" ||
        !/^[a-f0-9]{64}$/.test(r.sha256) ||
        !timestamp(r.recorded_at)
      )
        throw Error("Invalid report correspondence");
      if (
        (r.started_at !== null && !timestamp(r.started_at)) ||
        (r.finished_at !== null && !timestamp(r.finished_at)) ||
        (r.started_at &&
          r.finished_at &&
          Date.parse(String(r.started_at)) > Date.parse(String(r.finished_at)))
      )
        throw Error("Invalid report times");
      const path = direct
        ? `evidence/aws-rebuild/service-${id === "create_result" ? "create" : "release"}/verification.json`
        : `evidence/service-releases/${expected.file}`;
      const href = `https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/${repositoryCommit}/${path}`;
      if (r.href !== href) throw Error("Untrusted report destination");
      const c = r.checks as Counts | null;
      if (
        !c ||
        ![c.passed, c.failed, c.recorded, c.expected, c.missing].every(
          (n) => Number.isSafeInteger(n) && n >= 0 && n <= 100,
        ) ||
        c.passed + c.failed !== c.recorded ||
        c.recorded + c.missing !== c.expected ||
        c.expected !== (id === "release_result" ? 12 : 5) ||
        (expected.status !== "checkpoint_stopped" &&
          (c.failed !== 0 || c.missing !== 0))
      )
        throw Error("Inconsistent report counts");
      if (
        !Array.isArray(r.metrics) ||
        r.metrics.length !== (id === "release_result" ? 1 : 0)
      )
        throw Error("Unsupported report metric");
      const metrics = r.metrics.map((m) => {
        if (
          !m ||
          m.key !== "replacement_to_result" ||
          m.samples !== 1 ||
          typeof m.seconds !== "number" ||
          !Number.isFinite(m.seconds) ||
          m.seconds < 0 ||
          m.seconds > 2678400
        )
          throw Error("Invalid recorded metric");
        return {
          key: "replacement_to_result" as const,
          seconds: m.seconds,
          samples: 1 as const,
        };
      });
      return {
        id,
        title: expected.title,
        status: expected.status,
        association: expected.association,
        parent_id: expected.parent,
        started_at: r.started_at as string | null,
        finished_at: r.finished_at as string | null,
        recorded_at: r.recorded_at,
        source_commit: r.source_commit,
        sha256: r.sha256,
        href,
        checks: {
          passed: c.passed,
          failed: c.failed,
          recorded: c.recorded,
          expected: c.expected,
          missing: c.missing,
        },
        metrics,
      };
    },
  );
  return {
    operation_id: operation.id,
    observed_at: x.observed_at,
    coverage: "reviewed_reports",
    repository_commit: repositoryCommit,
    layout: direct ? "direct_success" : "recovery",
    records,
  };
}
