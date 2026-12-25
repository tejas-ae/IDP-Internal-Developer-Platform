import type { JourneyEvent, Operation, Service, Status } from "./domain";
const start = "2026-10-16T14:24:00Z";
export const demoServices: Service[] = [
  "inventory-api",
  "payments-api",
  "notifications",
  "search-api",
].map((name, i) => ({
  id: `00000000-0000-4000-8000-00000000000${i + 1}`,
  name,
  team: "platform",
  template: "python-http",
  environment: "dev",
  generation: i === 1 ? 2 : 1,
  desired_state: i === 2 ? "absent" : "present",
  observed_health: i === 1 ? "healthy" : null,
  observed_at: i === 1 ? "2026-10-16T14:23:00Z" : null,
  health_check:
    i === 1
      ? {
          status: "healthy",
          checked_at: new Date().toISOString(),
          since: "2026-10-16T14:23:00Z",
          generation: 2,
        }
      : null,
  created_at: start,
  operation_id: `10000000-0000-4000-8000-00000000000${i + 1}`,
}));
export const demoOperations: Operation[] = demoServices.map((s, i) => ({
  id: s.operation_id!,
  service_id: s.id,
  kind: i === 1 ? "release" : i === 2 ? "delete" : "create",
  generation: s.generation,
  state: i === 0 ? "running" : i === 3 ? "failed" : "accepted",
  accepted_at: start,
  finished_at: i === 3 ? "2026-10-16T14:26:12Z" : null,
  execution_step: i === 0 ? "provisioning" : i === 3 ? "complete" : "accepted",
  delivery_status: i === 1 || i === 2 ? "held" : "delivered",
  dispatch_state: i === 1 || i === 2 ? "held" : "ready",
  delivery_attempts: i === 3 ? 1 : 1,
  delivery_error: i === 3 ? "DEPLOYMENT_PROOF_REJECTED" : null,
  workflow_id: `service-demo-${i + 1}`,
  workflow_run_id: null,
  requested_source_commit: i === 1 ? "a".repeat(40) : null,
}));
export const demoEvents: JourneyEvent[] = [
  {
    id: "demo-1",
    time: start,
    title: "Request accepted",
    detail: "Team permission checked; one request identity saved.",
    node: 0,
    status: "complete",
    source: "demo",
  },
  {
    id: "demo-2",
    time: "2026-10-16T14:24:02Z",
    title: "Workflow bound",
    detail: "The original workflow owns this request.",
    node: 1,
    status: "complete",
    source: "demo",
  },
  {
    id: "demo-3",
    time: "2026-10-16T14:24:09Z",
    title: "Plan ready for review",
    detail: "The scoped plan is available to the operator.",
    node: 2,
    status: "waiting",
    source: "demo",
  },
  {
    id: "demo-4",
    time: "2026-10-16T14:25:18Z",
    title: "Plan approved",
    detail: "The reviewed plan was selected for this example.",
    node: 2,
    status: "complete",
    source: "demo",
  },
  {
    id: "demo-5",
    time: "2026-10-16T14:25:20Z",
    title: "Provisioning in progress",
    detail: "Waiting for a verified infrastructure result.",
    node: 2,
    status: "active",
    source: "demo",
  },
];
export function demoProjection(index: number): Status[] {
  const values: Status[] = Array(6).fill("waiting");
  for (const e of demoEvents.slice(0, index + 1))
    if (e.node !== null) values[e.node] = e.status;
  return values;
}
