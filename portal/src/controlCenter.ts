import { operationStatus } from "./domain";
import type { Operation, Service } from "./domain";
import type { OperationEvidence } from "./history";

export type RequestFilter = "all" | "operator" | "attention";
export function currentRequest(service: Service, operation: Operation | null) {
  return operation &&
    operation.service_id === service.id &&
    operation.generation === service.generation &&
    (!service.operation_id || service.operation_id === operation.id)
    ? operation
    : null;
}
export function loadedRequests(services: Service[], operations: Operation[]) {
  const ids = new Set<string>();
  return operations.filter((operation) => {
    const service = services.find((s) => s.id === operation.service_id);
    if (!service || !currentRequest(service, operation) || ids.has(service.id))
      return false;
    ids.add(service.id);
    return true;
  });
}
export function matchesRequest(operation: Operation, filter: RequestFilter) {
  const label = operationStatus(operation).label;
  return (
    filter === "all" ||
    (filter === "operator" && label === "Awaiting operator") ||
    (filter === "attention" &&
      ["Failed", "Needs reconciliation"].includes(label))
  );
}
export function currentReferences(
  service: Service,
  operation: Operation | null,
  evidence: OperationEvidence | null,
) {
  const current = currentRequest(service, operation);
  return current &&
    evidence?.operation_id === current.id &&
    evidence.service_id === service.id &&
    evidence.generation === service.generation
    ? evidence.records.filter((r) =>
        [
          "requested_source",
          "executor_source",
          "application_revision",
          "image_digest",
        ].some((key) => r.id === `${current.id}:${key}`),
      )
    : [];
}
/** What a developer needs to use the service, such as its address. */
export function currentOutputs(
  service: Service,
  operation: Operation | null,
  evidence: OperationEvidence | null,
) {
  const current = currentRequest(service, operation);
  return current && evidence?.operation_id === current.id
    ? evidence.records.filter((r) => r.kind === "output")
    : [];
}
export function observationAge(value: string | null, now = Date.now()) {
  const time = value ? Date.parse(value) : NaN;
  if (!Number.isFinite(time) || !Number.isFinite(now))
    return "No dated observation";
  const seconds = Math.floor((now - time) / 1000);
  if (seconds < 0) return "Observation is ahead of this browser's clock";
  if (seconds < 60) return "Less than a minute old";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m old`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h old`;
  return `${Math.floor(seconds / 86400)}d old`;
}
