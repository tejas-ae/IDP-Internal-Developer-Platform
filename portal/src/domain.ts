import { waitsFrom } from "./starts";
import type { Waits } from "./starts";
import { APPLICATION, isApplication, isOwnApp } from "./templates";

/** The last answer of the service itself. The API asks for it, the catalog does not store it. */
export type HealthCheck = {
  status: "healthy" | "unhealthy";
  checked_at: string;
  since: string;
  generation: number | null;
};
/** Another service of the same team, as far as this one has to know it. */
export type Neighbour = { id: string; name: string };
/** Where the code of an own app comes from. */
export type Source = { repository: string; branch: string };
export type Service = {
  id: string;
  name: string;
  team: string;
  template: string;
  environment: string;
  generation: number;
  desired_state: string;
  observed_health: string | null;
  observed_at: string | null;
  created_at: string;
  /** Null when this service cannot be asked, or an older API does not ask. */
  health_check?: HealthCheck | null;
  operation_id?: string;
  operation_kind?: string;
  operation_state?: string;
  operation_step?: string;
  operation_accepted_at?: string;
  operation_finished_at?: string;
  operation_delivery?: string;
  operation_recorded_steps?: number[];
  /** Why the last build of an own app was not accepted. */
  operation_build_error?: string;
  operation_trigger?: string;
  operation_version_of?: string;
  source?: Source | null;
  /** Whether every push is released by itself. Null for a kind of service without a branch of its own. */
  every_push?: boolean | null;
  /** The database that an own app uses, or null. Missing if an older API does not say. */
  database?: Neighbour | null;
  /** The apps that use this database. Missing for every other kind of service. */
  used_by?: Neighbour[];
};
export type Operation = {
  id: string;
  service_id: string;
  kind: string;
  generation: number;
  state: string;
  accepted_at: string;
  finished_at: string | null;
  execution_step: string;
  delivery_status: string;
  dispatch_state: string;
  delivery_attempts: number;
  delivery_error: string | null;
  workflow_id: string | null;
  workflow_run_id: string | null;
  requested_source_commit: string | null;
  build_error?: string | null;
  /** What asked for a release: a push, the choice of a database, or the platform, because the version after
   * this one was not healthy. */
  trigger?: string | null;
  /** The database that this request connects its app to. Null if it ends the use of one. */
  chosen_database?: string | null;
  /** The request that brought this earlier version online the first time. */
  version_of?: string | null;
  /** This version was started and was not healthy, so the one from before came back. */
  went_back?: boolean;
  /** The agent that asked for it, by the name that it gave itself. A person has confirmed the request. */
  proposed_by?: string | null;
  /** The steps for which the catalog keeps a fact of its own. An older API does not say. */
  recorded_steps?: number[];
  /** Why nobody has started it yet. Null when it has started, or when nobody has said why. */
  waits?: Waits | null;
};
export type Status = "complete" | "active" | "waiting" | "failed" | "unknown";
export type JourneyEvent = {
  id: string;
  time: string;
  title: string;
  detail: string;
  node: number | null;
  status: Status;
  source: "demo" | "catalog" | "saved_history";
};
export const stages = [
  {
    title: "Request accepted",
    system: "Platform API",
    icon: "shield",
    description:
      "Authenticate the request, check team membership and save its identity.",
    condition: "The API returned an operation ID for this exact request.",
  },
  {
    title: "Coordinate work",
    system: "Temporal",
    icon: "workflow",
    description:
      "Hand the durable request to its workflow and recover interrupted work.",
    condition: "The original workflow is bound to the accepted operation.",
  },
  {
    title: "Provision infrastructure",
    system: "Terraform · AWS",
    icon: "cloud",
    description: "Review the exact plan, then run the scoped provisioning job.",
    condition: "Approved infrastructure work has a verified result.",
  },
  {
    title: "Publish & promote",
    system: "GitHub Actions · ECR",
    icon: "git",
    description:
      "Build the selected source, verify its result and publish the desired version.",
    condition: "A trusted build and the exact desired revision are admitted.",
  },
  {
    title: "Reconcile workload",
    system: "Argo CD · Kubernetes",
    icon: "box",
    description:
      "Let the deployment controller reconcile the desired application.",
    condition: "The intended workload and its ownership have been observed.",
  },
  {
    title: "Verify outcome",
    system: "Endpoint · Catalog",
    icon: "check",
    description: "Verify the requested outcome before recording completion.",
    condition: "The workflow has an admitted result for this generation.",
  },
];
/** The steps that have a part in this kind of request. */
export function visibleSteps(kind: string, template = APPLICATION): number[] {
  if (kind === "delete") return [0, 2, 5];
  if (!isApplication(template)) return kind === "create" ? [0, 2, 5] : [];
  // Nothing is created for an own app before its code was built and answered.
  const own = isOwnApp(template);
  return kind === "release"
    ? own
      ? [0, 3, 1, 4, 5]
      : [0, 1, 3, 4, 5]
    : kind === "create"
      ? own
        ? [0, 3, 1, 2, 4, 5]
        : [0, 1, 2, 3, 4, 5]
      : [];
}
/** A kind of request that this portal does not know still has a beginning and an end. */
export function shownSteps(kind = "create", template?: string) {
  const steps = visibleSteps(kind, template);
  return steps.length ? steps : [0, 5];
}
/** What the steps mean for this request. A removal is not a provisioning run in reverse. */
export function describeSteps(
  kind?: string,
  template = APPLICATION,
  /** An earlier version comes back, so there is nothing to build. */
  earlier = false,
  trigger?: string | null,
) {
  const steps = stages.map((stage) => ({ ...stage }));
  if (!isApplication(template)) {
    const removal = kind === "delete";
    Object.assign(steps[2], {
      title: removal ? "Remove the resources" : steps[2].title,
      description: `An operator reads the exact plan. After the approval, Terraform ${removal ? "removes what belongs to this service" : "creates what the template lists"} and nothing else.`,
      condition: "Terraform finished the approved plan.",
    });
    Object.assign(
      steps[5],
      removal
        ? {
            title: "Verify resource absence",
            system: "AWS · Catalog",
            description:
              "The saved state has to be empty, and AWS may not list anything for this service any more.",
            condition: "Both are true. Only then is the removal recorded.",
          }
        : {
            system: "Terraform · Catalog",
            description:
              "Terraform compares AWS with the template once more, after everything was created.",
            condition:
              "Nothing is missing or different. Only then is the request finished.",
          },
    );
  } else if (isOwnApp(template) && kind !== "delete") {
    Object.assign(steps[3], {
      title: "Build and test",
      system: "GitHub Actions",
      description:
        "GitHub builds your Dockerfile and starts the app once, without any access to the cloud. It gets the same limits as later in the cluster.",
      condition: "The app answered 200 at the path that you named.",
    });
    Object.assign(steps[4], {
      title: "Start your app",
      description:
        "The image that was tested is published and started. The old version answers until the new one is ready.",
      condition: "Exactly this image runs, and nothing else.",
    });
    if (kind === "release")
      Object.assign(steps[1], {
        title: "Check existing ownership",
        system: "Release workflow",
        description: "The release belongs to the service that is running.",
        condition: "The release workflow is bound to the original service.",
      });
  } else if (kind === "release")
    Object.assign(steps[1], {
      title: "Check existing ownership",
      system: "Release workflow",
      description:
        "Reuse the existing service ownership for the selected source.",
      condition: "The release workflow is bound to the original service.",
    });
  else if (kind === "delete") {
    Object.assign(steps[2], {
      title: "Remove resources",
      system: "Terraform · Argo CD · AWS",
      description:
        "Block both writers first, then remove everything in a fixed order.",
      condition: "Every step has recorded what it proved.",
    });
    Object.assign(steps[5], {
      title: "Check that nothing is left",
      system: "Separate check · Catalog",
      description:
        "A second program searches AWS, the cluster and GitHub for anything of this service.",
      condition: "It found nothing, and all backups are still there.",
    });
  }
  if (earlier && trigger === "database")
    Object.assign(steps[3], {
      title: "Prepare its database",
      system: "PostgreSQL · Cluster · Git",
      description:
        "The version stays the same, so nothing is built. A new user signs in to its own database once before the app gets its password.",
      condition: "The desired version in Git names the Secret of this app.",
    });
  else if (earlier)
    Object.assign(steps[3], {
      title: "Take the earlier image",
      system: "Registry · Git",
      description:
        "This version was built and tested when it went online the first time. Its image is still there, so nothing is built again.",
      condition: "The desired version in Git names exactly this image.",
    });
  return steps;
}
/** A new release or a deletion needs a finished request. A failed release changed nothing, so it counts. */
export const isChangeable = (o: Operation | null) =>
  o?.state === "succeeded"
    ? o.kind !== "delete"
    : o?.state === "failed" && o.kind === "release";
/** A request that nobody works on yet can be taken back. Nothing exists for it. */
export const isCancellable = (o: Operation | null) =>
  o?.kind === "create" &&
  o.state === "accepted" &&
  o.execution_step === "accepted" &&
  ["pending", "held"].includes(o.delivery_status);
export const isDeleted = (o: Operation | null) =>
  o?.state === "succeeded" && o.kind === "delete";
/** Nothing of it exists: it was deleted, or its creation was cancelled or refused before anything was made. */
export const isGone = (o: Operation | null) =>
  isDeleted(o) || (o?.state === "cancelled" && o.kind === "create");
/** Whether this release came with an earlier version that can be put online again. */
export const canComeBack = (o: Operation) =>
  o.state === "succeeded" &&
  (o.kind === "create" || o.kind === "release") &&
  !o.version_of;
/** The request whose version runs now. A failed release changed nothing, or was taken back. */
export function runningVersion(operations: Operation[]) {
  const running = [...operations]
    .sort((a, b) => b.generation - a.generation)
    .find((o) => o.state === "succeeded" && o.kind !== "delete");
  return running?.version_of ?? running?.id;
}
/** How people recognize a version: by its commit, or by its number if it has none. */
export const versionName = (o: Operation) =>
  o.requested_source_commit?.slice(0, 7) ?? `generation ${o.generation}`;
/** What the platform's program takes by itself, while it waits and while it is at work. */
const changes: Record<string, [string, string]> = {
  delete: ["Waiting to be deleted", "Deleting"],
  release: ["Waiting to be released", "Releasing"],
  earlier: ["Waiting to go back", "Going back"],
  database: ["Waiting to change its database", "Changing its database"],
};
export function operationStatus(o: Operation): { label: string; tone: Status } {
  if (["succeeded", "failed", "cancelled"].includes(o.state))
    return o.state === "succeeded"
      ? {
          label: o.kind === "delete" ? "Deleted" : "Completed",
          tone: "complete",
        }
      : o.state === "failed"
        ? { label: o.went_back ? "Taken back" : "Failed", tone: "failed" }
        : { label: "Cancelled", tone: "unknown" };
  if (o.kind === "create" && o.state === "accepted") {
    if (o.execution_step === "building")
      return { label: "Building", tone: "active" };
    if (o.execution_step === "accepted" && o.build_error)
      return { label: "Build failed", tone: "failed" };
  }
  if (
    changes[o.kind] &&
    o.execution_step !== "reconciliation_required" &&
    o.delivery_status !== "quarantined"
  ) {
    const [waits, works] =
      changes[
        o.trigger === "database"
          ? "database"
          : o.version_of
            ? "earlier"
            : o.kind
      ];
    if (
      o.state === "running" ||
      ["building", "preparing"].includes(o.execution_step)
    )
      return { label: works, tone: "active" };
    if (o.state === "accepted") return { label: waits, tone: "waiting" };
  }
  if (o.state === "accepted" && o.execution_step === "preparing")
    return { label: "Starting", tone: "active" };
  if (
    o.delivery_status === "quarantined" ||
    o.execution_step === "reconciliation_required"
  )
    return { label: "Needs reconciliation", tone: "waiting" };
  if (
    (o.delivery_status === "held" || o.dispatch_state === "held") &&
    !o.waits?.by_itself
  )
    return { label: "Awaiting operator", tone: "waiting" };
  return (
    (
      {
        succeeded: { label: "Completed", tone: "complete" },
        failed: { label: "Failed", tone: "failed" },
        running: { label: "Running", tone: "active" },
        accepted: { label: "Accepted", tone: "waiting" },
        cancelled: { label: "Cancelled", tone: "unknown" },
      } as Record<string, { label: string; tone: Status }>
    )[o.state] ?? { label: "Unknown", tone: "unknown" }
  );
}
/** Where a release ended that did not stay. One that was closed never got past step 3, as nothing was
 * written to Git. One that was taken back ran in the cluster, and its checks failed there. */
const failedAt = (o: Operation) =>
  o.kind === "release" && o.state === "failed" ? (o.went_back ? 4 : 3) : null;
export function nodeFor(o: Operation): number | null {
  const failed = failedAt(o);
  if (failed) return failed;
  if (o.kind === "delete")
    return (
      (
        {
          accepted: 0,
          preparing: 2,
          provisioning: 2,
          deleting: 2,
          waiting_deletion: 2,
          complete: 5,
        } as Record<string, number>
      )[o.execution_step] ?? null
    );
  return (
    (
      {
        accepted: 0,
        building: 3,
        preparing: 1,
        waiting_runner_approval: 2,
        provisioning: 2,
        waiting_deployment: 4,
        verifying_endpoint: 5,
        complete: 5,
      } as Record<string, number>
    )[o.execution_step] ?? null
  );
}
export function project(o: Operation | null, template = APPLICATION): Status[] {
  const result: Status[] = stages.map(() => "unknown");
  if (!o) return result;
  if (o.accepted_at) result[0] = "complete";
  const index = nodeFor(o);
  if (index !== null && index !== 0) result[index] = operationStatus(o).tone;
  if (index === 0 && o.state === "accepted")
    result[visibleSteps(o.kind, template)[1] ?? 1] = o.build_error
      ? "failed"
      : "waiting";
  // The catalog takes a result only for a plan that was approved and applied.
  if (!isApplication(template) && o.state === "succeeded")
    result[2] = "complete";
  // A record fills its own step. What is known about the current step stays.
  for (const step of o.recorded_steps ?? [])
    if (result[step] === "unknown" && step <= (failedAt(o) ?? step))
      result[step] = "complete";
  return result;
}
export function snapshotEvents(o: Operation): JourneyEvent[] {
  const events: JourneyEvent[] = [
    {
      id: o.id + ":accepted",
      time: o.accepted_at,
      title: "Request accepted",
      detail:
        "Recorded acceptance. This does not establish deployment or removal.",
      node: 0,
      status: "complete",
      source: "catalog",
    },
  ];
  if (o.finished_at)
    events.push({
      id: o.id + ":finished",
      time: o.finished_at,
      title: operationStatus(o).label,
      detail: "Recorded terminal outcome. Current service health is separate.",
      node: 5,
      status: operationStatus(o).tone,
      source: "catalog",
    });
  return events;
}
export function validName(name: string) {
  return /^[a-z][a-z0-9-]{1,39}$/.test(name);
}
export function dateLabel(value: string | null) {
  return value && !Number.isNaN(Date.parse(value))
    ? new Date(value).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "Not observed";
}
export function duration(o: Operation) {
  if (!o.finished_at) return "Not recorded";
  const seconds = Math.round(
    (Date.parse(o.finished_at) - Date.parse(o.accepted_at)) / 1000,
  );
  return Number.isFinite(seconds) && seconds >= 0
    ? `${Math.floor(seconds / 60)}m ${seconds % 60}s`
    : "Unavailable";
}
const moment = (v: unknown): v is string =>
  typeof v === "string" && Number.isFinite(Date.parse(v));
function normalizeHealthCheck(v: unknown): HealthCheck | null {
  const x = v as HealthCheck | null | undefined;
  return x &&
    (x.status === "healthy" || x.status === "unhealthy") &&
    moment(x.checked_at) &&
    moment(x.since)
    ? {
        status: x.status,
        checked_at: x.checked_at,
        since: x.since,
        generation: Number.isSafeInteger(x.generation) ? x.generation : null,
      }
    : null;
}
const steps = (v: unknown): number[] =>
  Array.isArray(v)
    ? v.filter((x) => Number.isInteger(x) && x >= 0 && x < stages.length)
    : [];
function normalizeSource(v: unknown): Source | null {
  const x = v as Source | null | undefined;
  return x &&
    typeof x.repository === "string" &&
    /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/.test(x.repository) &&
    typeof x.branch === "string"
    ? { repository: x.repository, branch: x.branch }
    : null;
}
export function normalizeService(v: unknown): Service {
  if (!v || typeof v !== "object") throw Error("Invalid service response");
  const x = v as Record<string, unknown>;
  if (
    ![
      "id",
      "name",
      "team",
      "template",
      "environment",
      "desired_state",
      "created_at",
    ].every((k) => typeof x[k] === "string") ||
    !Number.isSafeInteger(x.generation) ||
    Number(x.generation) < 1
  )
    throw Error("Unsupported service response");
  return {
    id: x.id as string,
    name: x.name as string,
    team: x.team as string,
    template: x.template as string,
    environment: x.environment as string,
    desired_state: x.desired_state as string,
    generation: x.generation as number,
    observed_health:
      typeof x.observed_health === "string" ? x.observed_health : null,
    observed_at: typeof x.observed_at === "string" ? x.observed_at : null,
    created_at: x.created_at as string,
    health_check: normalizeHealthCheck(x.health_check),
    source: normalizeSource(x.source),
    every_push: typeof x.every_push === "boolean" ? x.every_push : null,
    ...normalizeNeighbours(x),
    operation_recorded_steps: steps(x.operation_recorded_steps),
    ...Object.fromEntries(
      [
        "operation_id",
        "operation_kind",
        "operation_state",
        "operation_step",
        "operation_accepted_at",
        "operation_finished_at",
        "operation_delivery",
        "operation_build_error",
        "operation_trigger",
        "operation_version_of",
      ]
        .filter((k) => typeof x[k] === "string")
        .map((k) => [k, x[k]]),
    ),
  };
}
const neighbour = (v: unknown): v is Neighbour =>
  !!v &&
  typeof v === "object" &&
  typeof (v as Neighbour).id === "string" &&
  typeof (v as Neighbour).name === "string";
/** An app says which database it uses, and a database says who uses it. Everything else says nothing. */
function normalizeNeighbours(x: Record<string, unknown>) {
  return {
    ...(isOwnApp(x.template as string) && "database" in x
      ? { database: neighbour(x.database) ? x.database : null }
      : {}),
    ...(Array.isArray(x.used_by)
      ? { used_by: x.used_by.filter(neighbour) }
      : {}),
  };
}
export function normalizeOperation(v: unknown): Operation {
  if (!v || typeof v !== "object") throw Error("Invalid operation response");
  const x = v as Record<string, unknown>;
  if (
    ![
      "id",
      "service_id",
      "kind",
      "state",
      "accepted_at",
      "execution_step",
    ].every((k) => typeof x[k] === "string") ||
    !Number.isSafeInteger(x.generation) ||
    Number(x.generation) < 1
  )
    throw Error("Unsupported operation response");
  return {
    id: x.id as string,
    service_id: x.service_id as string,
    kind: x.kind as string,
    state: x.state as string,
    accepted_at: x.accepted_at as string,
    execution_step: x.execution_step as string,
    generation: x.generation as number,
    recorded_steps: steps(x.recorded_steps),
    went_back: x.went_back === true,
    waits: waitsFrom(x.waits),
    dispatch_state:
      typeof x.dispatch_state === "string" ? x.dispatch_state : "unknown",
    delivery_status:
      typeof x.delivery_status === "string" ? x.delivery_status : "unknown",
    delivery_attempts:
      typeof x.delivery_attempts === "number" ? x.delivery_attempts : 0,
    ...Object.fromEntries(
      [
        "finished_at",
        "delivery_error",
        "workflow_id",
        "workflow_run_id",
        "requested_source_commit",
        "build_error",
        "trigger",
        "version_of",
        "proposed_by",
        "chosen_database",
      ].map((k) => [k, typeof x[k] === "string" ? x[k] : null]),
    ),
  } as Operation;
}
