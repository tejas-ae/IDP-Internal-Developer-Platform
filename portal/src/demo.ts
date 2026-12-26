import { nodeFor, project, visibleSteps } from "./domain";
import type { JourneyEvent, Operation, Service, Status } from "./domain";
import { isApplication, isOwnApp } from "./templates";

/** The examples began ten minutes ago, so their dates never look forgotten. */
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
const examples = new Set(demoOperations.map((o) => o.id));
/** Sent by the reader in this browser, not one of the fixed examples. */
export const sentInDemo = (operation: Operation) => !examples.has(operation.id);

/** Nobody plays the operator in the demo, so a request that was sent here takes its steps by itself. */
export function advanceDemo(
  operation: Operation,
  template: string,
  time: string,
): Operation {
  const steps =
    operation.kind === "delete" || !isApplication(template)
      ? ["accepted", "provisioning", "complete"]
      : [
          "accepted",
          ...(isOwnApp(template) && !operation.version_of ? ["building"] : []),
          "preparing",
          ...(operation.kind === "create" ? ["provisioning"] : []),
          "waiting_deployment",
          "verifying_endpoint",
          "complete",
        ];
  const next = steps[steps.indexOf(operation.execution_step) + 1];
  if (!next || operation.finished_at) return operation;
  const finished = next === "complete";
  return {
    ...operation,
    execution_step: next,
    state: finished
      ? "succeeded"
      : next === "building"
        ? "accepted"
        : "running",
    delivery_status: "delivered",
    dispatch_state: "ready",
    finished_at: finished ? time : null,
  };
}
/** The demo made every step happen, so it may show each of them. A real catalog knows less. */
export function demoStates(
  operation: Operation | null,
  template: string,
  cursor = demoEvents.length - 1,
): Status[] {
  if (operation?.id === demoOperations[0].id) return demoProjection(cursor);
  const states = project(operation, template);
  if (!operation || !sentInDemo(operation)) return states;
  // An own app is built first, so the order of the steps is not the order of their numbers.
  const order = visibleSteps(operation.kind, template);
  const current = nodeFor(operation) ?? 0;
  return states.map((state, step) =>
    step === current
      ? state
      : order.indexOf(step) < order.indexOf(current) || operation.finished_at
        ? "complete"
        : "waiting",
  );
}
/** What a finished service tells its owner. The values are made up. */
const results: Record<string, [string, string][]> = {
  "virtual-machine": [
    ["Machine ID", "i-0de3000000000demo"],
    ["Private address", "10.42.16.9"],
  ],
  "postgres-database": [
    ["Address", "demo.database.example"],
    ["Database name", "app"],
    ["Password, by its name in Secrets Manager", "rds!db-demo"],
  ],
  "storage-bucket": [["Bucket name", "idp-demo-files"]],
  "message-queue": [
    ["Queue address", "https://queue.example/idp-demo"],
    ["Address for failed messages", "https://queue.example/idp-demo-failed"],
  ],
};
export function demoOutputs(operation: Operation | null, template = "") {
  return operation?.kind === "create" &&
    operation.state === "succeeded" &&
    Object.hasOwn(results, template)
    ? results[template].map(([label, value]) => ({ id: label, label, value }))
    : [];
}
export const demoEvents: JourneyEvent[] = [
  {
    id: "demo-1",
    time: at(0),
    title: "Request accepted",
    detail: "Team permission checked; one request identity saved.",
    node: 0,
    status: "complete",
    source: "demo",
  },
  {
    id: "demo-2",
    time: at(2),
    title: "Workflow bound",
    detail: "The original workflow owns this request.",
    node: 1,
    status: "complete",
    source: "demo",
  },
  {
    id: "demo-3",
    time: at(9),
    title: "Plan ready for review",
    detail: "The scoped plan is available to the operator.",
    node: 2,
    status: "waiting",
    source: "demo",
  },
  {
    id: "demo-4",
    time: at(78),
    title: "Plan approved",
    detail: "The reviewed plan was selected for this example.",
    node: 2,
    status: "complete",
    source: "demo",
  },
  {
    id: "demo-5",
    time: at(80),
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
