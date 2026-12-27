import { normalizeOperation } from "./domain";
import type { Operation } from "./domain";

export type OperationPage = {
  service_id: string;
  items: Operation[];
  next_before_generation: number | null;
  observed_at: string;
  coverage: "operation_snapshots";
};
export type EvidenceRecord = {
  id: string;
  label: string;
  value: string;
  kind: "catalog" | "source" | "reference" | "output";
  node: number | null;
  recorded_at: string | null;
  href: string | null;
};
export type OperationEvidence = {
  operation_id: string;
  service_id: string;
  generation: number;
  observed_at: string;
  coverage: "catalog_summary";
  records: EvidenceRecord[];
};
const timestamp = (v: unknown): v is string =>
  typeof v === "string" && Number.isFinite(Date.parse(v));

export function normalizeHistory(
  value: unknown,
  serviceId: string,
  before?: number,
): OperationPage {
  const x = value as OperationPage | null;
  if (
    !x ||
    x.service_id !== serviceId ||
    x.coverage !== "operation_snapshots" ||
    !timestamp(x.observed_at) ||
    !Array.isArray(x.items) ||
    x.items.length > 25
  )
    throw Error("Unsupported operation history");
  const items = x.items.map(normalizeOperation);
  const cursor = x.next_before_generation;
  if (
    items.some(
      (o, i) =>
        o.service_id !== serviceId ||
        (before !== undefined && o.generation >= before) ||
        (i > 0 && o.generation >= items[i - 1].generation),
    ) ||
    new Set(items.map((o) => o.id)).size !== items.length ||
    (cursor !== null &&
      (!Number.isSafeInteger(cursor) ||
        cursor < 1 ||
        cursor !== items.at(-1)?.generation))
  )
    throw Error("Inconsistent operation history");
  return {
    service_id: serviceId,
    items,
    next_before_generation: cursor,
    observed_at: x.observed_at,
    coverage: "operation_snapshots",
  };
}

export function appendHistory(
  previous: OperationPage,
  older: OperationPage,
): OperationPage {
  const cursor = previous.next_before_generation;
  if (
    previous.service_id !== older.service_id ||
    cursor === null ||
    older.items.some((o) => o.generation >= cursor)
  )
    throw Error("History page no longer matches this selection");
  if (older.items.some((o) => previous.items.some((p) => p.id === o.id)))
    throw Error("Repeated history identity");
  return {
    ...older,
    observed_at: previous.observed_at,
    items: [...previous.items, ...older.items].slice(0, 200),
  };
}

const labels: Record<string, string> = {
  acceptance: "Request acceptance",
  outcome: "Recorded outcome",
  requested_source: "Requested application revision",
  app_source: "Commit of your app",
  executor_source: "Recorded executor source",
  application_revision: "Recorded application revision",
  image_digest: "Recorded image digest",
  reason: "Reason",
  database: "Database",
  proposed_by: "Proposed by an agent",
};
/** What was asked for. It has no time of its own, it came with the request. */
const asked = ["database", "proposed_by"];
/** What a developer needs to use a finished service. Its words come from the template. */
const output = /^output_[a-z][a-z0-9_]{0,30}$/;
const plain = (value: unknown, limit: number): value is string =>
  typeof value === "string" && value.length > 0 && value.length <= limit;
/** The repository of an own app is public. The link has to end at exactly the recorded commit. */
const appCommit =
  /^https:\/\/github\.com\/[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}\/commit\/([a-f0-9]{40})$/;
const sourceRepo =
  "https://github.com/tejas-ae/IDP-Internal-Developer-Platform";
export function normalizeEvidence(
  value: unknown,
  operation: Operation,
): OperationEvidence {
  const x = value as OperationEvidence | null;
  if (
    !x ||
    x.operation_id !== operation.id ||
    x.service_id !== operation.service_id ||
    x.generation !== operation.generation ||
    x.coverage !== "catalog_summary" ||
    !timestamp(x.observed_at) ||
    !Array.isArray(x.records) ||
    x.records.length > 30
  )
    throw Error("Unsupported operation evidence");
  const seen = new Set<string>();
  const records = x.records.map((r): EvidenceRecord => {
    const key =
      typeof r?.id === "string" ? r.id.slice(operation.id.length + 1) : "";
    if (output.test(key)) {
      if (
        r.id !== `${operation.id}:${key}` ||
        seen.has(key) ||
        !plain(r.label, 160) ||
        !plain(r.value, 400) ||
        r.href !== null
      )
        throw Error("Unsupported result");
      seen.add(key);
      return {
        id: r.id,
        label: r.label,
        value: r.value,
        kind: "output",
        node: 5,
        recorded_at: null,
        href: null,
      };
    }
    const dated = ["acceptance", "outcome", "reason"].includes(key);
    const catalog = dated || asked.includes(key);
    const validValue =
      key === "acceptance"
        ? r.value === "accepted"
        : key === "outcome"
          ? ["succeeded", "failed", "cancelled"].includes(r.value)
          : key === "reason" || asked.includes(key)
            ? plain(r.value, 300)
            : typeof r.value === "string" &&
              (key === "image_digest"
                ? /^sha256:[a-f0-9]{64}$/.test(r.value)
                : /^[a-f0-9]{40}$/.test(r.value));
    if (
      !Object.hasOwn(labels, key) ||
      r.id !== `${operation.id}:${key}` ||
      seen.has(key) ||
      !validValue ||
      (dated ? !timestamp(r.recorded_at) : r.recorded_at !== null)
    )
      throw Error("Unsupported evidence reference");
    seen.add(key);
    const href =
      key === "executor_source"
        ? `${sourceRepo}/commit/${r.value}`
        : key === "app_source" && appCommit.exec(r.href ?? "")?.[1] === r.value
          ? r.href
          : null;
    if (r.href !== href || (key === "app_source" && !href))
      throw Error("Unsupported evidence destination");
    return {
      id: r.id,
      label: labels[key],
      value: r.value,
      kind: catalog ? "catalog" : href ? "source" : "reference",
      node:
        key === "acceptance" || asked.includes(key) ? 0 : catalog ? 5 : null,
      recorded_at: dated ? r.recorded_at : null,
      href,
    };
  });
  return {
    operation_id: operation.id,
    service_id: operation.service_id,
    generation: operation.generation,
    observed_at: x.observed_at,
    coverage: "catalog_summary",
    records,
  };
}
