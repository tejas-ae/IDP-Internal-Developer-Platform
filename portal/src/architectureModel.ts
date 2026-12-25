import type { JourneyEvent, Operation, Service } from "./domain";
import type { OperationEvidence } from "./history";
import { APPLICATION, isApplication } from "./templates";
import type { WorkflowEvents } from "./workflowEvents";

export type ArchitectureMode = "systems" | "trust" | "resources";
export type ArchitectureNode = {
  id: string;
  title: string;
  group: string;
  role: string;
  boundary: string;
  limit: string;
  guide: string;
  stage: number | null;
  slot: number;
};
export type ArchitectureEdge = { from: string; to: string; label: string };
const nodes: ArchitectureNode[] = [
  {
    id: "identity",
    title: "Identity provider",
    group: "Identity",
    role: "Issue the browser identity used by the platform API.",
    boundary:
      "A dedicated public PKCE client; API token validation remains separate from team authorization.",
    limit:
      "Sign-in does not grant cloud permissions or prove every downstream trust policy.",
    guide: "docs/PORTAL_CONNECTION.md",
    stage: null,
    slot: 0,
  },
  {
    id: "api",
    title: "Platform API",
    group: "Control",
    role: "Validate requests and authorize the caller's team before catalog access.",
    boundary:
      "Existing read/write scopes, membership, generation and immutable retry checks.",
    limit: "An accepted request is not a completed deployment or removal.",
    guide: "docs/ARCHITECTURE.md",
    stage: 0,
    slot: 1,
  },
  {
    id: "catalog",
    title: "Catalog & outbox",
    group: "Control",
    role: "Store service intent and accepted requests with a committed delivery handoff.",
    boundary:
      "Database constraints and scoped identities keep acceptance and delivery durable.",
    limit:
      "Catalog state and dated health do not establish current resource presence.",
    guide: "docs/PORTAL_HISTORY.md",
    stage: 0,
    slot: 2,
  },
  {
    id: "workflow",
    title: "Workflow & worker",
    group: "Execution",
    role: "Coordinate admitted work and recover original durable results.",
    boundary:
      "Original operation/run identity and retry-safe integration contracts.",
    limit:
      "A workflow event does not independently verify cloud or workload state.",
    guide: "docs/WORKFLOWS.md",
    stage: 1,
    slot: 5,
  },
  {
    id: "runner",
    title: "Terraform runner",
    group: "Infrastructure",
    role: "Execute reviewed, scoped infrastructure plans through restricted Jobs.",
    boundary:
      "Runner authority is separate from image publishing and service observation.",
    limit:
      "A role in this design does not prove an active Job, effective IAM policy or current resource ownership.",
    guide: "docs/TERRAFORM_JOBS.md",
    stage: 2,
    slot: 4,
  },
  {
    id: "build",
    title: "Build & registry",
    group: "Delivery",
    role: "Verify the selected source, publish its image and provide an admitted result.",
    boundary:
      "Exact source/run checks, scoped publishing identity and immutable image digest.",
    limit:
      "Build admission is a separate handoff; this map does not imply unattended workflow dispatch.",
    guide: "docs/BUILD_RESULTS.md",
    stage: null,
    slot: 3,
  },
  {
    id: "git",
    title: "Desired Git configuration",
    group: "Delivery",
    role: "Publish the admitted desired application revision with explicit ownership and leases.",
    boundary:
      "Current-intent guards and original candidate identity surround uncertain Git writes.",
    limit:
      "A Git commit does not prove reconciliation, endpoint health or deletion.",
    guide: "docs/GIT_PUBLICATION.md",
    stage: null,
    slot: 6,
  },
  {
    id: "argo",
    title: "Argo CD & Kubernetes",
    group: "Workload",
    role: "Reconcile the desired application configuration into managed workload resources.",
    boundary:
      "Git access and cluster permissions are distinct from runner/publisher authority.",
    limit:
      "This view has no live controller, Pod, namespace or RBAC inventory.",
    guide: "docs/AWS_GITOPS.md",
    stage: 4,
    slot: 7,
  },
  {
    id: "endpoint",
    title: "Outcome verification",
    group: "Observation",
    role: "Observe the selected outcome through its bounded verification contract.",
    boundary:
      "Endpoint/deployment identity and original result admission are checked separately.",
    limit:
      "Historical success or signal receipt cannot establish present health or future absence.",
    guide: "docs/PUBLIC_ROUTING.md",
    stage: 5,
    slot: 8,
  },
];
const resource = (
  id: string,
  title: string,
  slot: number,
  guide: string,
  role: string,
): ArchitectureNode => ({
  id,
  title,
  slot,
  guide,
  role,
  group: "Expected resource category",
  stage: null,
  boundary:
    "Expected service scope from the maintained design; actual ownership requires independent state and inventory.",
  limit:
    "Resource identifier, incarnation, owner binding and current presence are not supplied by this API.",
});
const resources = [
  resource(
    "state",
    "Terraform state",
    0,
    "docs/TERRAFORM_JOBS.md",
    "Record infrastructure ownership under its stable service scope.",
  ),
  resource(
    "namespace",
    "Kubernetes namespace",
    1,
    "docs/AWS_GITOPS.md",
    "Separate the service's workload scope inside the cluster.",
  ),
  resource(
    "workload",
    "Deployment & Service",
    2,
    "docs/AWS_GITOPS.md",
    "Run the desired application and expose its in-cluster endpoint.",
  ),
  resource(
    "repository",
    "Image repository",
    3,
    "docs/BUILD_RESULTS.md",
    "Hold the service's admitted image content.",
  ),
  {
    id: "service",
    title: "Catalog service",
    group: "Catalog metadata",
    role: "Identify the selected service and its catalog owner team.",
    boundary:
      "Catalog identity is not a native-resource ownership attestation.",
    limit:
      "Desired generation and presence remain intent, not independent observations.",
    guide: "docs/PORTAL_CONTROL_CENTER.md",
    stage: 0,
    slot: 4,
  },
  resource(
    "role",
    "Runner / publisher roles",
    5,
    "docs/AWS_SETUP.md",
    "Keep infrastructure and image-publishing authority separate.",
  ),
  resource(
    "gitpath",
    "Desired Git path",
    6,
    "docs/GIT_PUBLICATION.md",
    "Bind desired configuration to its original publication scope.",
  ),
  resource(
    "routing",
    "Load balancer & targets",
    7,
    "docs/PUBLIC_ROUTING.md",
    "Route traffic through separately owned network resources and registered targets.",
  ),
  resource(
    "workload_identity",
    "Workload identity",
    8,
    "docs/AWS_GITOPS.md",
    "Bind workload runtime access independently of build and runner identities.",
  ),
];
// A Terraform service has a shorter way: no build, no Git and no cluster.
const templateGuide = "docs/SERVICE_TEMPLATES.md";
const terraformNodes: ArchitectureNode[] = [
  ...nodes.slice(0, 3),
  {
    id: "operator",
    title: "Operator & Terraform",
    group: "Infrastructure",
    role: "Read the exact plan, approve its checksum and apply that plan once.",
    boundary:
      "A personal and short AWS login on the operator's machine. The portal and the API have no cloud rights.",
    limit:
      "An approved plan is not a finished service. The comparison afterwards decides.",
    guide: templateGuide,
    stage: 2,
    slot: 5,
  },
  {
    id: "cloud",
    title: "AWS resources",
    group: "Infrastructure",
    role: "Hold exactly what the template lists, tagged with the service.",
    boundary:
      "A plan is refused when it touches anything that the template does not list.",
    limit: "This view has no live inventory of the account.",
    guide: templateGuide,
    stage: 2,
    slot: 8,
  },
  {
    id: "comparison",
    title: "Comparison",
    group: "Observation",
    role: "Plan again and accept no difference. After a removal, accept only an empty AWS list.",
    boundary: "Read only. A difference keeps the request open.",
    limit:
      "The result has a date. It does not establish what exists in AWS today.",
    guide: templateGuide,
    stage: 5,
    slot: 7,
  },
];
const terraformEdges: Record<"systems" | "trust", ArchitectureEdge[]> = {
  systems: [
    { from: "identity", to: "api", label: "Authenticated request" },
    { from: "api", to: "catalog", label: "Durable acceptance" },
    { from: "catalog", to: "operator", label: "Waits for an approval" },
    { from: "operator", to: "cloud", label: "Approved plan only" },
    { from: "cloud", to: "comparison", label: "Compare with the template" },
  ],
  trust: [
    { from: "identity", to: "api", label: "Validate browser identity" },
    { from: "api", to: "catalog", label: "Enforce team scope" },
    { from: "catalog", to: "operator", label: "No cloud rights up to here" },
    { from: "operator", to: "cloud", label: "Short personal login" },
    { from: "cloud", to: "comparison", label: "Read only" },
  ],
};
const terraformResources = [
  {
    ...resources.find((n) => n.id === "state")!,
    guide: templateGuide,
    slot: 3,
  },
  { ...resources.find((n) => n.id === "service")!, slot: 4 },
  resource(
    "template",
    "AWS resources",
    5,
    templateGuide,
    "Everything that the template lists, tagged with the service.",
  ),
];
export function architectureNodes(
  mode: ArchitectureMode,
  template = APPLICATION,
) {
  if (isApplication(template)) return mode === "resources" ? resources : nodes;
  return mode === "resources" ? terraformResources : terraformNodes;
}
export function architectureEdges(
  mode: ArchitectureMode,
  kind: string | null,
  template = APPLICATION,
): ArchitectureEdge[] {
  if (mode === "resources")
    return architectureNodes(mode, template)
      .filter((n) => n.id !== "service")
      .map((n) => ({
        from: "service",
        to: n.id,
        label: "Expected scope; ownership unverified",
      }));
  if (!isApplication(template)) return terraformEdges[mode];
  if (mode === "trust")
    return [
      { from: "identity", to: "api", label: "Validate browser identity" },
      { from: "api", to: "catalog", label: "Enforce team scope" },
      { from: "catalog", to: "workflow", label: "Bind original request/run" },
      {
        from: "workflow",
        to: "runner",
        label: "Separate infrastructure authority",
      },
      {
        from: "build",
        to: "workflow",
        label: "Admit original source/image proof",
      },
      {
        from: "workflow",
        to: "git",
        label: "Guard current publication intent",
      },
      { from: "git", to: "argo", label: "Separate Git and cluster access" },
      { from: "argo", to: "endpoint", label: "Verify outcome independently" },
    ];
  const core = [
    { from: "identity", to: "api", label: "Authenticated request" },
    { from: "api", to: "catalog", label: "Durable acceptance" },
    { from: "catalog", to: "workflow", label: "Committed outbox handoff" },
  ];
  if (kind === "delete")
    return [
      ...core,
      {
        from: "workflow",
        to: "git",
        label: "Gated desired-configuration withdrawal",
      },
      { from: "git", to: "argo", label: "Reconcile desired withdrawal" },
      {
        from: "argo",
        to: "endpoint",
        label: "Separate removal and absence verification",
      },
    ];
  if (kind !== null && !["create", "release"].includes(kind)) return core;
  const edges = [
    { from: "identity", to: "api", label: "Authenticated request" },
    { from: "api", to: "catalog", label: "Durable acceptance" },
    { from: "catalog", to: "workflow", label: "Committed outbox handoff" },
    {
      from: "build",
      to: "workflow",
      label: "Separately admitted build result",
    },
    { from: "workflow", to: "git", label: "Conditional desired publication" },
    { from: "git", to: "argo", label: "Desired configuration" },
    {
      from: "argo",
      to: "endpoint",
      label: "Reconciliation and separate verification",
    },
  ];
  if (kind !== "release" && kind !== "delete")
    edges.push({
      from: "workflow",
      to: "runner",
      label: "Reviewed infrastructure work",
    });
  return edges;
}
export function scopedArchitectureRequest(
  service: Service | undefined,
  operation: Operation | null,
) {
  return service &&
    operation &&
    Number.isSafeInteger(operation.generation) &&
    operation.generation >= 1 &&
    operation.service_id === service.id &&
    operation.generation <= service.generation &&
    (operation.generation !== service.generation ||
      !service.operation_id ||
      operation.id === service.operation_id)
    ? operation
    : null;
}
export function relatedArchitectureEvents(
  node: ArchitectureNode,
  operation: Operation | null,
  history: WorkflowEvents | null,
): JourneyEvent[] {
  return node.stage !== null &&
    operation &&
    history?.operation_id === operation.id &&
    history.coverage === "saved_workflow_history"
    ? history.events.filter(
        (e) => e.source === "saved_history" && e.node === node.stage,
      )
    : [];
}
export function architectureReferences(
  operation: Operation | null,
  evidence: OperationEvidence | null,
) {
  return operation &&
    evidence?.operation_id === operation.id &&
    evidence.service_id === operation.service_id &&
    evidence.generation === operation.generation
    ? evidence.records.filter((r) => r.kind !== "catalog")
    : [];
}
export function architectureGuide(node: ArchitectureNode) {
  return (
    "https://github.com/tejas-ae/IDP-Internal-Developer-Platform/blob/main/" +
    node.guide
  );
}
export function architecturePoint(slot: number) {
  return { x: 150 + (slot % 3) * 300, y: 90 + Math.floor(slot / 3) * 180 };
}
export function architecturePath(from: ArchitectureNode, to: ArchitectureNode) {
  const a = architecturePoint(from.slot),
    b = architecturePoint(to.slot),
    dx = b.x - a.x,
    dy = b.y - a.y;
  if (dx === 0 && dy === 0)
    throw Error("Architecture relation must connect different positions");
  const trim = Math.min(
    dx === 0 ? Infinity : 112 / Math.abs(dx),
    dy === 0 ? Infinity : 59 / Math.abs(dy),
  );
  return `M${a.x + dx * trim},${a.y + dy * trim} L${b.x - dx * trim},${b.y - dy * trim}`;
}
