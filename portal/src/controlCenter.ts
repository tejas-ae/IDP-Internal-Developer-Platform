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
/** The current request as far as the list of services describes it. Enough for its status. */
export function listedRequest(service: Service): Operation | null {
  const {
    operation_id: id,
    operation_kind: kind,
    operation_state: state,
    operation_accepted_at: accepted_at,
  } = service;
  return id && kind && state && accepted_at
    ? {
        id,
        kind,
        state,
        accepted_at,
        service_id: service.id,
        generation: service.generation,
        finished_at: service.operation_finished_at ?? null,
        execution_step: service.operation_step ?? "unknown",
        delivery_status: service.operation_delivery ?? "unknown",
        dispatch_state: "unknown",
        delivery_attempts: 0,
        delivery_error: null,
        workflow_id: null,
        workflow_run_id: null,
        requested_source_commit: null,
        build_error: service.operation_build_error ?? null,
        trigger: service.operation_trigger ?? null,
        version_of: service.operation_version_of ?? null,
        recorded_steps: service.operation_recorded_steps,
      }
    : null;
}
/** One current request for every service, newest first. An opened one is known in full. */
export function currentRequests(services: Service[], operations: Operation[]) {
  return services
    .flatMap(
      (s) =>
        operations.find(
          (o) => o.service_id === s.id && o.generation === s.generation,
        ) ??
        listedRequest(s) ??
        [],
    )
    .sort((a, b) => Date.parse(b.accepted_at) - Date.parse(a.accepted_at));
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
    (filter === "operator" &&
      [
        "Awaiting operator",
        "Accepted",
        "Waiting to be released",
        "Waiting to go back",
        "Waiting to be deleted",
      ].includes(label)) ||
    (filter === "attention" &&
      ["Failed", "Build failed", "Needs reconciliation"].includes(label))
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
          "app_source",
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
