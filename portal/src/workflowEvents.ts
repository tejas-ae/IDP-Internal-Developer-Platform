import type { JourneyEvent, Operation, Status } from "./domain";

const activities: Record<string, [string, number | null]> = {
  begin_operation_v1: ["Begin operation", 1],
  prepare_request_v1: ["Prepare request", 1],
  provision_aws_repository_v1: ["Repository provisioning", 2],
  reconcile_aws_repository_v1: ["Repository reconciliation", 2],
  wait_for_deployment_v1: ["Record deployment wait", 4],
  verify_aws_endpoint_v1: ["Verify endpoint", 5],
  verify_aws_release_v1: ["Verify release", 5],
  other: ["Unmapped activity", null],
};
const workflow: Record<string, [string, Status, number]> = {
  workflow_started: ["Workflow started", "active", 1],
  workflow_completed: ["Workflow completed", "complete", 5],
  workflow_failed: ["Workflow failed", "failed", 5],
  workflow_timed_out: ["Workflow timed out", "failed", 5],
  workflow_canceled: ["Workflow canceled", "unknown", 5],
  workflow_terminated: ["Workflow terminated", "unknown", 5],
};
const actions: Record<string, [string, Status]> = {
  activity_scheduled: ["scheduled", "waiting"],
  activity_started: ["started", "active"],
  activity_completed: ["completed", "complete"],
  activity_failed: ["failed", "failed"],
  activity_timed_out: ["timed out", "failed"],
  activity_canceled: ["canceled", "unknown"],
};
export type WorkflowEvents = {
  operation_id: string;
  coverage: "unavailable" | "saved_workflow_history";
  observed_at: string;
  source_sha256?: string;
  raw_event_count?: number;
  omitted_event_count?: number;
  events: JourneyEvent[];
};
const timestamp = (v: unknown): v is string =>
  typeof v === "string" && Number.isFinite(Date.parse(v));
export function normalizeWorkflowEvents(
  value: unknown,
  operation: Operation,
): WorkflowEvents {
  const x = value as Record<string, unknown> | null;
  if (
    !x ||
    x.operation_id !== operation.id ||
    x.service_id !== operation.service_id ||
    x.generation !== operation.generation ||
    !timestamp(x.observed_at) ||
    !Array.isArray(x.events)
  )
    throw Error("Unsupported workflow event view");
  if (x.coverage === "unavailable" && x.events.length === 0)
    return {
      operation_id: operation.id,
      coverage: "unavailable",
      observed_at: x.observed_at,
      events: [],
    };
  if (
    x.coverage !== "saved_workflow_history" ||
    x.workflow_id !== operation.workflow_id ||
    !operation.workflow_run_id ||
    x.workflow_run_id !== operation.workflow_run_id ||
    typeof x.source_sha256 !== "string" ||
    !/^[a-f0-9]{64}$/.test(x.source_sha256) ||
    !Number.isSafeInteger(x.raw_event_count) ||
    Number(x.raw_event_count) > 5000 ||
    !Number.isSafeInteger(x.omitted_event_count) ||
    Number(x.omitted_event_count) < 0 ||
    Number(x.raw_event_count) !==
      x.events.length + Number(x.omitted_event_count) ||
    x.events.length < 2 ||
    x.events.length > 500 ||
    x.events[0]?.event_id !== 1 ||
    x.events.at(-1)?.event_id !== x.raw_event_count
  )
    throw Error("Unsupported saved workflow history");
  let previous = 0,
    previousTime = -Infinity;
  const events = x.events.map((item: Record<string, unknown>): JourneyEvent => {
    if (
      !item ||
      !Number.isSafeInteger(item.event_id) ||
      Number(item.event_id) <= previous ||
      Number(item.event_id) > Number(x.raw_event_count) ||
      !timestamp(item.time) ||
      Date.parse(item.time) < previousTime ||
      item.id !== `${operation.workflow_run_id}:${item.event_id}` ||
      typeof item.kind !== "string"
    )
      throw Error("Invalid saved workflow event");
    previous = Number(item.event_id);
    previousTime = Date.parse(item.time);
    let title: string, status: Status, node: number | null, detail: string;
    if (Object.hasOwn(workflow, item.kind)) {
      [title, status, node] = workflow[item.kind];
      detail =
        "Recorded workflow event. Catalog state and current workload health remain separate.";
      if (item.activity !== null || item.attempt !== null)
        throw Error("Invalid workflow metadata");
    } else if (
      Object.hasOwn(actions, item.kind) &&
      typeof item.activity === "string" &&
      Object.hasOwn(activities, item.activity)
    ) {
      const [label, stage] = activities[item.activity];
      const [action, tone] = actions[item.kind];
      title = `${label} · ${action}`;
      status = tone;
      node = stage;
      detail =
        "Recorded activity event; this does not independently establish resource health.";
      if (item.kind === "activity_started") {
        if (
          !Number.isSafeInteger(item.attempt) ||
          Number(item.attempt) < 1 ||
          Number(item.attempt) > 1000000
        )
          throw Error("Invalid recorded attempt");
        detail += ` Recorded attempt: ${item.attempt}. Earlier attempt details may be absent.`;
      } else if (item.attempt !== null)
        throw Error("Unexpected attempt metadata");
    } else if (
      item.kind === "signal_received" &&
      item.activity === null &&
      item.attempt === null
    ) {
      if (item.node !== 1 && item.node !== 4)
        throw Error("Invalid signal target");
      node = item.node;
      status = "unknown";
      title =
        node === 4 ? "Deployment signal received" : "Workflow signal received";
      detail =
        "Signal receipt is recorded. Admission and verification are separate.";
    } else throw Error("Unsupported saved workflow event");
    if (item.node !== node || item.status !== status || item.title !== title)
      throw Error("Inconsistent saved event projection");
    return {
      id: String(item.id),
      time: item.time,
      title,
      status,
      node,
      detail,
      source: "saved_history",
    };
  });
  const terminal = {
    succeeded: "Workflow completed",
    failed: "Workflow failed",
    cancelled: "Workflow canceled",
  }[operation.state];
  if (
    events[0].title !== "Workflow started" ||
    !terminal ||
    events.at(-1)?.title !== terminal
  )
    throw Error("Incomplete or inconsistent saved workflow view");
  return {
    operation_id: operation.id,
    coverage: "saved_workflow_history",
    observed_at: x.observed_at,
    source_sha256: x.source_sha256,
    raw_event_count: Number(x.raw_event_count),
    omitted_event_count: Number(x.omitted_event_count),
    events,
  };
}
