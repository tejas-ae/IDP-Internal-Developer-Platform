import { visibleSteps } from "./domain";
import type { Operation, Service } from "./domain";

export const portalPages = [
  "Overview",
  "Services",
  "Spending",
  "Requests",
  "Activity",
  "Architecture",
  "Documentation",
] as const;
export const linkSteps = [
  "accepted",
  "coordinate",
  "provision",
  "publish",
  "reconcile",
  "verify",
] as const;
export const detailTabs = [
  "Overview",
  "Activity",
  "Technical",
  "Evidence",
] as const;
export type ViewLink = {
  workspace: "local" | "aws";
  mode: "demo" | "live";
  page: (typeof portalPages)[number];
  service?: string;
  operation?: string;
  step?: (typeof linkSteps)[number];
  tab?: (typeof detailTabs)[number];
};
export type ParsedLink =
  | { kind: "none" }
  | { kind: "invalid" }
  | { kind: "legacy"; service: string }
  /** An agent has sent its person here to decide. */
  | { kind: "proposal"; proposal: string }
  | { kind: "view"; value: ViewLink };
const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
export function parseViewLink(hash: string): ParsedLink {
  if (["", "#", "#main"].includes(hash)) return { kind: "none" };
  if (hash.length > 700 || !hash.startsWith("#")) return { kind: "invalid" };
  const params = new URLSearchParams(hash.slice(1)),
    entries = [...params.entries()];
  if (
    entries.length === 1 &&
    entries[0][0] === "service" &&
    uuid.test(entries[0][1])
  )
    return { kind: "legacy", service: entries[0][1] };
  if (
    entries.length === 1 &&
    entries[0][0] === "proposal" &&
    uuid.test(entries[0][1])
  )
    return { kind: "proposal", proposal: entries[0][1] };
  const allowed = [
    "workspace",
    "mode",
    "page",
    "service",
    "operation",
    "step",
    "tab",
  ];
  if (
    entries.some(([key]) => !allowed.includes(key)) ||
    new Set(entries.map(([key]) => key)).size !== entries.length
  )
    return { kind: "invalid" };
  const values = Object.fromEntries(entries);
  if (
    !["local", "aws"].includes(values.workspace) ||
    !["demo", "live"].includes(values.mode) ||
    !portalPages.includes(values.page as ViewLink["page"]) ||
    (values.workspace === "aws" && values.mode !== "live") ||
    (values.service !== undefined && !uuid.test(values.service)) ||
    (values.operation !== undefined &&
      (!values.service || !uuid.test(values.operation))) ||
    (values.step !== undefined &&
      (!values.operation ||
        values.page !== "Overview" ||
        !linkSteps.includes(values.step as ViewLink["step"] & string))) ||
    (values.tab !== undefined &&
      (!values.operation ||
        values.page !== "Overview" ||
        !detailTabs.includes(values.tab as ViewLink["tab"] & string)))
  )
    return { kind: "invalid" };
  return { kind: "view", value: values as ViewLink };
}
export function viewLinkHash(view: ViewLink): string {
  const params = new URLSearchParams();
  for (const key of [
    "workspace",
    "mode",
    "page",
    "service",
    "operation",
    "step",
    "tab",
  ] as const)
    if (view[key] !== undefined) params.set(key, view[key]!);
  const hash = "#" + params.toString();
  if (parseViewLink(hash).kind !== "view") throw Error("Unsupported view link");
  return hash;
}
/** Where somebody wanted to go before the sign-in. Only a short time ago, and only into the portal. */
export function restoredLink(raw: string | null, now: number) {
  if (!raw || raw.length > 1500 || !Number.isFinite(now)) return null;
  try {
    const pending = JSON.parse(raw);
    if (
      typeof pending?.hash !== "string" ||
      !Number.isFinite(pending.expires) ||
      pending.expires < now ||
      pending.expires > now + 600000
    )
      return null;
    const link = parseViewLink(pending.hash);
    return link.kind === "proposal" ||
      (link.kind === "view" && link.value.mode === "live")
      ? { link, hash: pending.hash as string }
      : null;
  } catch {
    return null;
  }
}
export function linkedOperation(
  service: Service | undefined,
  id: string,
  operations: Operation[],
): Operation | null {
  if (!service) return null;
  const matches = operations.filter(
    (o) =>
      o.id === id &&
      o.service_id === service.id &&
      Number.isSafeInteger(o.generation) &&
      o.generation >= 1 &&
      o.generation <= service.generation &&
      (o.generation !== service.generation ||
        !service.operation_id ||
        o.id === service.operation_id),
  );
  return matches.length ? matches[0] : null;
}
export function stepAvailable(kind: string, step: number, template?: string) {
  return visibleSteps(kind, template).includes(step);
}

export type NavigationCommand = {
  id: string;
  label: string;
  detail: string;
  category: "Page" | "Service" | "Request";
  page: ViewLink["page"];
  service?: string;
  operation?: string;
};
export function navigationCommands(
  services: Service[],
  operations: Operation[],
): NavigationCommand[] {
  const result: NavigationCommand[] = portalPages.map((page) => ({
    id: "page-" + page,
    label: page,
    detail: "Workspace page",
    category: "Page",
    page,
  }));
  const seen = new Set<string>();
  for (const service of services) {
    result.push({
      id: "service-" + service.id,
      label: service.name,
      detail: `${service.team} · Service details`,
      category: "Service",
      page: "Services",
      service: service.id,
    });
    for (const operation of operations) {
      if (
        seen.has(operation.id) ||
        !linkedOperation(service, operation.id, [operation])
      )
        continue;
      seen.add(operation.id);
      result.push({
        id: "request-" + operation.id,
        label: `${service.name} · g${operation.generation} ${operation.kind}`,
        detail: `${operation.state} · ${operation.id}`,
        category: "Request",
        page: "Overview",
        service: service.id,
        operation: operation.id,
      });
    }
  }
  return result;
}
export function matchingCommands(
  commands: NavigationCommand[],
  query: string,
): NavigationCommand[] {
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return commands.filter((command) =>
    terms.every((term) =>
      `${command.category} ${command.label} ${command.detail}`
        .toLowerCase()
        .includes(term),
    ),
  );
}
export function moveCommand(
  index: number,
  delta: number,
  count: number,
): number {
  return count > 0 ? (((index + delta) % count) + count) % count : 0;
}
