import { templateTitle } from "./templates";
import type { Settings, Template } from "./templates";

/** What an agent wants to change. It is not a request before a person has said yes. */
export type Proposal = {
  id: string;
  team: string;
  /** Null for a new service. */
  service_id: string | null;
  service: string | null;
  /** What the agent calls itself. Nobody has checked that. */
  agent: string;
  kind: "create" | "release" | "database";
  request: {
    name?: string;
    template?: string;
    inputs?: Settings;
    database?: string | null;
    version_of?: string | null;
    expected_generation?: number;
    /** The one commit that a release of an own app is about. */
    commit?: string;
  };
  /** The checksum of all that. Whoever says yes says it to exactly this. */
  digest: string;
  /** The sentence of the agent. It is shown as such, and it decides nothing. */
  reason: string;
  proposed_at: string;
  expires_at: string;
  operation_id: string | null;
  /** The agent works for the person who is signed in, and not for a colleague. */
  yours: boolean;
  state: "open" | "confirmed" | "declined" | "withdrawn" | "expired";
  /** The names behind the IDs of the request. */
  database: string | null;
  version: number | null;
  /** Dollars a month. Null if the change has no price of its own. */
  monthly: number | null;
};
/** Where agents connect, and whether they may work for the person who is signed in. */
export type AgentAccess = {
  address: string;
  client_id: string;
  allowed: boolean;
};

const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const text = (value: unknown, limit: number): value is string =>
  typeof value === "string" && value.length > 0 && value.length <= limit;
const nullable = (value: unknown, limit = 100) =>
  value === null || text(value, limit);
const states = ["open", "confirmed", "declined", "withdrawn", "expired"];

export function normalizeProposal(value: unknown): Proposal {
  const x = value as Proposal | null;
  const request = x?.request;
  if (
    !x ||
    !uuid.test(x.id) ||
    !["create", "release", "database"].includes(x.kind) ||
    !states.includes(x.state) ||
    !/^[a-f0-9]{64}$/.test(x.digest) ||
    !text(x.team, 40) ||
    !text(x.agent, 60) ||
    !text(x.reason, 300) ||
    ![x.proposed_at, x.expires_at].every((t) =>
      Number.isFinite(Date.parse(t)),
    ) ||
    ![x.service_id, x.service, x.operation_id, x.database].every((v) =>
      nullable(v),
    ) ||
    !(x.version === null || Number.isSafeInteger(x.version)) ||
    !(x.monthly === null || (Number.isFinite(x.monthly) && x.monthly >= 0)) ||
    typeof x.yours !== "boolean" ||
    !request ||
    typeof request !== "object" ||
    (x.kind === "create"
      ? !text(request.name, 40) || !text(request.template, 40)
      : !x.service || !x.service_id) ||
    !(
      request.commit === undefined || /^[a-f0-9]{40}$/.test(`${request.commit}`)
    )
  )
    throw Error("Unsupported proposal");
  const { id, team, service_id, service, agent, kind, digest, reason } = x;
  const { proposed_at, expires_at, operation_id, yours, state } = x;
  const { database, version, monthly } = x;
  return {
    id,
    team,
    service_id,
    service,
    agent,
    kind,
    request,
    digest,
    reason,
    proposed_at,
    expires_at,
    operation_id,
    yours,
    state,
    database,
    version,
    monthly,
  };
}
export function normalizeProposals(value: unknown): Proposal[] {
  if (!Array.isArray(value)) throw Error("Unsupported list of proposals");
  return value.map(normalizeProposal);
}
export const isOpen = (proposal: Proposal, now = Date.now()) =>
  proposal.state === "open" && Date.parse(proposal.expires_at) > now;
export const serviceName = (proposal: Proposal) =>
  proposal.service ?? proposal.request.name ?? "";
/** What it is about, in the words of the platform. The agent has no part in this sentence. */
export function headline(proposal: Proposal, templates: Template[] = []) {
  const name = serviceName(proposal);
  if (proposal.kind === "create")
    return `New service ${name}: ${templateTitle(proposal.request.template!, templates)}`;
  if (proposal.kind === "database")
    return proposal.database
      ? `Connect ${name} to the database ${proposal.database}`
      : `${name} stops using its database`;
  if (proposal.version !== null)
    return `Put the version of generation ${proposal.version} of ${name} online again`;
  const { commit } = proposal.request;
  return commit
    ? `Release commit ${commit.slice(0, 7)} of ${name}`
    : `Release the newest version of ${name}`;
}
export const outcome: Record<Proposal["state"], string> = {
  open: "Waiting for a decision",
  confirmed: "Confirmed",
  declined: "Declined",
  withdrawn: "Taken back by the agent",
  expired: "Not decided in time",
};
