import type { Operation, Service } from "./domain";
import type { OperationEvidence, OperationPage } from "./history";

export function comparisonOperations(
  service: Service | undefined,
  page: OperationPage | null,
): Operation[] {
  if (!service || page?.service_id !== service.id) return [];
  const ids = new Set<string>(),
    generations = new Set<number>();
  return page.items
    .filter((o) => {
      if (
        o.service_id !== service.id ||
        !Number.isSafeInteger(o.generation) ||
        o.generation < 1 ||
        o.generation > service.generation ||
        (o.generation === service.generation &&
          service.operation_id &&
          o.id !== service.operation_id) ||
        ids.has(o.id) ||
        generations.has(o.generation)
      )
        return false;
      ids.add(o.id);
      generations.add(o.generation);
      return true;
    })
    .sort((a, b) => b.generation - a.generation);
}

export function comparisonPair(
  items: Operation[],
  leftId: string,
  rightId: string,
): [Operation, Operation] | null {
  const left = items.find((o) => o.id === leftId),
    right = items.find((o) => o.id === rightId);
  return left &&
    right &&
    left.id !== right.id &&
    left.service_id === right.service_id &&
    left.generation !== right.generation
    ? [left, right]
    : null;
}

export function recordedInterval(operation: Operation): number | null {
  if (
    !operation.finished_at ||
    !["succeeded", "failed", "cancelled"].includes(operation.state)
  )
    return null;
  const value =
    Date.parse(operation.finished_at) - Date.parse(operation.accepted_at);
  return Number.isFinite(value) && value >= 0 ? value : null;
}
export function intervalLabel(value: number | null): string {
  if (value === null) return "Not recorded or invalid";
  const seconds = Math.round(value / 1000);
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

export type ComparisonReference =
  | "requested_source"
  | "executor_source"
  | "application_revision"
  | "image_digest";
export const comparisonReferenceLabels: [ComparisonReference, string][] = [
  ["requested_source", "Requested application revision"],
  ["executor_source", "Recorded executor source"],
  ["application_revision", "Recorded application revision"],
  ["image_digest", "Recorded image digest"],
];
export function comparisonReference(
  operation: Operation,
  evidence: OperationEvidence | null,
  key: ComparisonReference,
): string | null {
  if (key === "requested_source")
    return /^[a-f0-9]{40}$/.test(operation.requested_source_commit ?? "")
      ? operation.requested_source_commit
      : null;
  if (
    evidence?.coverage !== "catalog_summary" ||
    evidence.operation_id !== operation.id ||
    evidence.service_id !== operation.service_id ||
    evidence.generation !== operation.generation
  )
    return null;
  const matches = evidence.records.filter(
    (r) => r.id === `${operation.id}:${key}` && r.kind !== "catalog",
  );
  if (matches.length !== 1) return null;
  const value = matches[0].value;
  return (key === "image_digest"
    ? /^sha256:[a-f0-9]{64}$/
    : /^[a-f0-9]{40}$/
  ).test(value)
    ? value
    : null;
}
export function referenceDifference(
  left: string | null,
  right: string | null,
): string {
  return left === null || right === null
    ? "Comparison unavailable"
    : left === right
      ? "Same recorded value"
      : "Different recorded values";
}
export function deliveryAttempts(operation: Operation): string {
  return Number.isSafeInteger(operation.delivery_attempts) &&
    operation.delivery_attempts >= 0
    ? String(operation.delivery_attempts)
    : "Unavailable";
}
