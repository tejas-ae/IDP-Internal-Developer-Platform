import type { Operation, Service } from "./domain";

/**
 * Records for the tests, one for each state that a request can have. They never move.
 * The demo has records of its own, and those do move. They are in demo/.
 */
const start = Date.now() - 600_000;
const at = (seconds: number) => new Date(start + seconds * 1000).toISOString();
export const demoServices: Service[] = [
  "inventory-api",
  "payments-api",
  "notifications",
  "search-api",
  "build-machine",
].map((name, i) => ({
  id: `00000000-0000-4000-8000-00000000000${i + 1}`,
  name,
  team: "platform",
  template: i === 4 ? "virtual-machine" : "python-http",
  environment: "dev",
  generation: i === 1 ? 2 : 1,
  desired_state: i === 2 ? "absent" : "present",
  observed_health: i === 1 || i === 4 ? "healthy" : null,
  observed_at: i === 1 ? at(-60) : i === 4 ? at(460) : null,
  health_check:
    i === 1
      ? {
          status: "healthy",
          checked_at: new Date().toISOString(),
          since: at(-60),
          generation: 2,
        }
      : null,
  created_at: at(0),
  operation_id: `10000000-0000-4000-8000-00000000000${i + 1}`,
}));
export const demoOperations: Operation[] = demoServices.map((s, i) => ({
  id: s.operation_id!,
  service_id: s.id,
  kind: i === 1 ? "release" : i === 2 ? "delete" : "create",
  generation: s.generation,
  state:
    i === 0
      ? "running"
      : i === 3
        ? "failed"
        : i === 4
          ? "succeeded"
          : "accepted",
  accepted_at: at(0),
  finished_at: i === 3 ? at(132) : i === 4 ? at(460) : null,
  execution_step: i === 0 ? "provisioning" : i > 2 ? "complete" : "accepted",
  delivery_status: i === 1 || i === 2 ? "held" : "delivered",
  dispatch_state: i === 1 || i === 2 ? "held" : "ready",
  delivery_attempts: i === 3 ? 1 : 1,
  delivery_error: i === 3 ? "DEPLOYMENT_PROOF_REJECTED" : null,
  workflow_id: i === 4 ? null : `service-demo-${i + 1}`,
  workflow_run_id: null,
  requested_source_commit: i === 1 ? "a".repeat(40) : null,
}));
