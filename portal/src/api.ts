import { accessToken, expireSession } from "./auth";
import { normalizeEvidence, normalizeHistory } from "./history";
import { normalizeWorkflowEvents } from "./workflowEvents";
import { normalizeArtifacts } from "./reportArtifacts";
import { APPLICATION, isOwnApp, normalizeTemplates } from "./templates";
import type { Template } from "./templates";
import { normalizeProposal, normalizeProposals } from "./proposals";
import type { AgentAccess } from "./proposals";
import { normalizeSpending } from "./spending";
import type { Operation, Service } from "./domain";
import { normalizeOperation, normalizeService, validName } from "./domain";
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public refused = status === 422,
  ) {
    super(message);
  }
}
/** Nothing was accepted, so there is nothing to repeat. Every other failure leaves that open. */
export const wasRefused = (error: unknown) =>
  error instanceof ApiError && error.refused;
/** The API explains a no in one sentence. A list of field errors is not for readers. */
async function refusal(response: Response) {
  const detail = (await response.json().catch(() => null))?.detail;
  return typeof detail === "string" && detail.length <= 200 ? detail : null;
}
export async function request(
  path: string,
  signal: AbortSignal,
  method = "GET",
  body?: unknown,
  key?: string,
) {
  if (method !== "GET" && !validMutation({ method, path, body }))
    throw Error("Unsupported mutation request");
  const token = await accessToken();
  const response = await fetch("/api" + path, {
    method,
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(key ? { "Idempotency-Key": key } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!response.ok) {
    if (response.status === 401) expireSession();
    const messages: Record<number, string> = {
      401: "Your session expired. Sign in again.",
      403: "This action requires team write permission.",
      404: "This record is unavailable to your account.",
      409: "The request conflicts with current state. Inspect the service before making a new request.",
      422: "Check the request fields.",
      503: "The catalog is temporarily unavailable. Keep the same request key.",
    };
    // The catalog looks for the key of a request first. So one that was accepted never gets this answer.
    const no = [409, 422].includes(response.status)
      ? await refusal(response)
      : null;
    throw new ApiError(
      response.status,
      no ||
        messages[response.status] ||
        "The API request failed. Keep the same request key.",
      response.status === 422 || !!no,
    );
  }
  return response.json();
}
export type Workspace = "local" | "aws";
export async function workspaces(signal: AbortSignal): Promise<Workspace[]> {
  const data = await request("/v1/workspaces", signal);
  if (
    !Array.isArray(data) ||
    !data.some((x) => x?.id === "local" && x.read_only === false)
  )
    throw Error("Unsupported workspace list");
  return data.some((x) => x?.id === "aws" && x.read_only === true)
    ? ["local", "aws"]
    : ["local"];
}
export async function availableTemplates(
  signal: AbortSignal,
): Promise<Template[]> {
  return normalizeTemplates(await request("/v1/templates", signal));
}
export function apiFor(workspace: Workspace) {
  const prefix = workspace === "aws" ? "/v1/workspaces/aws" : "/v1";
  return {
    artifacts: async (operation: Operation, signal: AbortSignal) =>
      normalizeArtifacts(
        await request(
          `${prefix}/operations/${encodeURIComponent(operation.id)}/artifacts`,
          signal,
        ),
        operation,
      ),
    events: async (operation: Operation, signal: AbortSignal) =>
      normalizeWorkflowEvents(
        await request(
          `${prefix}/operations/${encodeURIComponent(operation.id)}/events`,
          signal,
        ),
        operation,
      ),
    services: async (signal: AbortSignal, offset = 0) => {
      const data = await request(
        `${prefix}/services?limit=50&offset=${offset}`,
        signal,
      );
      if (!Array.isArray(data)) throw Error("Unsupported service list");
      return data.map(normalizeService);
    },
    /** What was taken out of the list. It is read as a whole, because it is seldom opened. */
    archived: async (signal: AbortSignal) => {
      const all: Service[] = [];
      for (let offset = 0; offset < 1000; offset += 100) {
        const data = await request(
          `/v1/services?archived=true&limit=100&offset=${offset}`,
          signal,
        );
        if (!Array.isArray(data)) throw Error("Unsupported service list");
        // An API that does not know the archive yet answers with the whole list.
        all.push(...data.filter((x) => x?.archived_at).map(normalizeService));
        if (data.length < 100) break;
      }
      return all;
    },
    /** Sending it again changes nothing, so there is no request to remember. */
    archive: async (ids: string[], archived: boolean, signal: AbortSignal) => {
      const body = { services: ids, archived };
      await request("/v1/archive", signal, "PUT", body);
    },
    teams: async (signal: AbortSignal) => {
      const data = await request(`${prefix}/teams`, signal);
      if (!Array.isArray(data)) throw Error("Unsupported team list");
      return data.filter(
        (x) =>
          x &&
          typeof x.slug === "string" &&
          ["reader", "writer"].includes(x.role),
      ) as { slug: string; role: string }[];
    },
    service: async (id: string, signal: AbortSignal) =>
      normalizeService(
        await request(`${prefix}/services/${encodeURIComponent(id)}`, signal),
      ),
    operation: async (id: string, signal: AbortSignal) =>
      normalizeOperation(
        await request(`${prefix}/operations/${encodeURIComponent(id)}`, signal),
      ),
    history: async (id: string, signal: AbortSignal, before?: number) => {
      if (before !== undefined && (!Number.isSafeInteger(before) || before < 1))
        throw Error("Invalid history cursor");
      const query = before === undefined ? "" : `&before_generation=${before}`;
      return normalizeHistory(
        await request(
          `${prefix}/services/${encodeURIComponent(id)}/operations?limit=25${query}`,
          signal,
        ),
        id,
        before,
      );
    },
    /** Null if this installation has no entrance for agents, or is older than that. */
    agents: async (signal: AbortSignal): Promise<AgentAccess | null> => {
      const x = await request("/v1/agents", signal);
      return typeof x?.address === "string" &&
        /^https?:\/\/[^\s"<>]{1,200}$/.test(x.address) &&
        validName(x.client_id) &&
        typeof x.allowed === "boolean"
        ? { address: x.address, client_id: x.client_id, allowed: x.allowed }
        : null;
    },
    /** Off stops all of them at once. Sending it again changes nothing. */
    allowAgents: async (allowed: boolean, signal: AbortSignal) => {
      const saved = await request("/v1/agents", signal, "PUT", { allowed });
      if (typeof saved?.allowed !== "boolean")
        throw Error("Unsupported answer to the switch");
      return saved.allowed as boolean;
    },
    proposals: async (signal: AbortSignal) =>
      normalizeProposals(await request("/v1/proposals", signal)),
    proposal: async (id: string, signal: AbortSignal) =>
      normalizeProposal(
        await request(`/v1/proposals/${encodeURIComponent(id)}`, signal),
      ),
    /** The checksum says what this person has read. Sending it again gives the same answer. */
    confirm: async (id: string, digest: string, signal: AbortSignal) => {
      const path = `/v1/proposals/${encodeURIComponent(id)}/confirm`;
      const made = await request(path, signal, "POST", { digest });
      if (
        typeof made?.service_id !== "string" ||
        typeof made.operation_id !== "string"
      )
        throw Error("Unsupported answer to a confirmation");
      return made as { service_id: string; operation_id: string };
    },
    decline: async (id: string, signal: AbortSignal) =>
      normalizeProposal(
        await request(
          `/v1/proposals/${encodeURIComponent(id)}/decline`,
          signal,
          "POST",
        ),
      ),
    spending: async (signal: AbortSignal) =>
      normalizeSpending(await request("/v1/spending", signal), Date.now()),
    /** Sending it again changes nothing, so there is no request to remember. */
    releaseEveryPush: async (
      id: string,
      enabled: boolean,
      signal: AbortSignal,
    ) => {
      const path = `/v1/services/${encodeURIComponent(id)}/every-push`;
      const saved = await request(path, signal, "PUT", { enabled });
      if (typeof saved?.enabled !== "boolean")
        throw Error("Unsupported answer to the switch");
      return saved.enabled as boolean;
    },
    evidence: async (operation: Operation, signal: AbortSignal) =>
      normalizeEvidence(
        await request(
          `${prefix}/operations/${encodeURIComponent(operation.id)}/evidence`,
          signal,
        ),
        operation,
      ),
  };
}
export const api = apiFor("local");
export type PendingRequest = {
  owner: string;
  key: string;
  path: string;
  method: string;
  body?: unknown;
  label: string;
};
const pendingKey = "idp.portal.pending-request";
const uuid = "[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}";
const servicePath = "/v1/services/" + uuid;
function validSettings(value: unknown) {
  const entries =
    value && typeof value === "object" && !Array.isArray(value)
      ? Object.entries(value)
      : null;
  return (
    !!entries &&
    entries.length <= 20 &&
    entries.every(
      ([name, v]) =>
        /^[a-z][a-z0-9_]{0,30}$/.test(name) &&
        (typeof v === "boolean" ||
          Number.isSafeInteger(v) ||
          (typeof v === "string" && v.length > 0 && v.length <= 150)),
    )
  );
}
export function validMutation(x: {
  method: string;
  path: string;
  body?: unknown;
}): boolean {
  const b = x.body as Record<string, unknown> | undefined;
  const exact = (keys: string[]) =>
    !!b &&
    typeof b === "object" &&
    Object.keys(b).sort().join(",") === keys.sort().join(",");
  if (x.method === "POST" && x.path === "/v1/services") {
    const fields = ["name", "team", "template", "environment"];
    // An own app can begin with a database of its team.
    if (b && "database" in b) {
      if (
        !isOwnApp(`${b.template}`) ||
        !new RegExp("^" + uuid + "$").test(`${b.database}`)
      )
        return false;
      fields.push("database");
    }
    return (
      typeof b?.template === "string" &&
      validName(b.template) &&
      (b.template === APPLICATION
        ? exact(fields)
        : exact([...fields, "inputs"]) && validSettings(b.inputs)) &&
      typeof b.name === "string" &&
      validName(b.name) &&
      typeof b.team === "string" &&
      !!b.team &&
      b.environment === "dev"
    );
  }
  if (
    x.method === "POST" &&
    new RegExp("^" + servicePath + "/releases$").test(x.path)
  )
    return (
      (exact(["expected_generation"]) ||
        (exact(["expected_generation", "version_of"]) &&
          new RegExp("^" + uuid + "$").test(`${b!.version_of}`))) &&
      Number.isSafeInteger(b!.expected_generation) &&
      Number(b!.expected_generation) > 0
    );
  if (
    x.method === "PUT" &&
    new RegExp("^" + servicePath + "/database$").test(x.path)
  )
    return (
      exact(["expected_generation", "database"]) &&
      (b!.database === null ||
        new RegExp("^" + uuid + "$").test(`${b!.database}`)) &&
      Number.isSafeInteger(b!.expected_generation) &&
      Number(b!.expected_generation) > 0
    );
  if (
    x.method === "PUT" &&
    new RegExp("^" + servicePath + "/every-push$").test(x.path)
  )
    return exact(["enabled"]) && typeof b!.enabled === "boolean";
  if (
    x.method === "POST" &&
    new RegExp("^/v1/proposals/" + uuid + "/confirm$").test(x.path)
  )
    return exact(["digest"]) && /^[a-f0-9]{64}$/.test(`${b!.digest}`);
  if (
    x.method === "POST" &&
    new RegExp("^/v1/proposals/" + uuid + "/decline$").test(x.path)
  )
    return x.body === undefined;
  if (x.method === "PUT" && x.path === "/v1/agents")
    return exact(["allowed"]) && typeof b!.allowed === "boolean";
  if (x.method === "PUT" && x.path === "/v1/archive")
    return (
      exact(["services", "archived"]) &&
      typeof b!.archived === "boolean" &&
      Array.isArray(b!.services) &&
      b!.services.length > 0 &&
      b!.services.length <= 100 &&
      b!.services.every((id) => new RegExp("^" + uuid + "$").test(`${id}`))
    );
  return (
    x.method === "DELETE" &&
    new RegExp("^" + servicePath + "\\?expected_generation=[1-9][0-9]*$").test(
      x.path,
    ) &&
    Number.isSafeInteger(Number(x.path.split("=")[1])) &&
    x.body === undefined
  );
}
export function pendingFor(owner: string): PendingRequest | null {
  try {
    const x = JSON.parse(sessionStorage.getItem(pendingKey) || "null");
    return x?.owner === owner &&
      typeof x.key === "string" &&
      x.key.length >= 8 &&
      x.key.length <= 128 &&
      typeof x.label === "string" &&
      typeof x.path === "string" &&
      validMutation(x)
      ? x
      : null;
  } catch {
    return null;
  }
}
export function savePending(p: PendingRequest) {
  sessionStorage.setItem(pendingKey, JSON.stringify(p));
}
export function clearPending() {
  sessionStorage.removeItem(pendingKey);
}
