import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("memory-only-token"),
  expireSession: vi.fn(),
}));
import { AgentAsks, ProposalDialog, ProposalList } from "./AgentProposals";
import { apiFor, validMutation, wasRefused } from "./api";
import { proposalsOf, servicesOf } from "./demo/store";
import type { Demo } from "./demo/store";
import { runsOf } from "./demo/run";
import { agentAsks, decideProposal, newWorld } from "./demo/world";
import type { World } from "./demo/world";
import { demoOperations } from "./fixtures";
import { normalizeEvidence } from "./history";
import { parseViewLink, restoredLink } from "./navigationModel";
import { headline, isOpen, normalizeProposal } from "./proposals";
import type { Proposal } from "./proposals";
import { bundledTemplates } from "./templates";

const NOW = Date.parse("2026-12-27T12:00:00Z");
const id = "e4d7afe9-fda8-4680-848f-cce062cf0d3b";
const numbered = (first: string, last: string) =>
  `${first}-0000-4000-8000-${last.padStart(12, "0")}`;
const other = numbered("00000000", "7");
const proposal: Proposal = {
  id,
  team: "demo-team",
  service_id: null,
  service: null,
  agent: "Test editor",
  kind: "create",
  request: {
    name: "report-db",
    template: "postgres-database",
    inputs: { size: "db.t4g.micro", storage_gb: 20, backup_days: 7 },
  },
  digest: "a".repeat(64),
  reason: "The weekly report keeps its rows there.",
  proposed_at: "2026-12-27T11:00:00Z",
  expires_at: new Date(Date.now() + 3_600_000).toISOString(),
  operation_id: null,
  yours: true,
  state: "open",
  database: null,
  version: null,
  monthly: 13.98,
};
const release: Proposal = {
  ...proposal,
  kind: "release",
  service_id: other,
  service: "guestbook",
  request: { expected_generation: 4, version_of: null },
  monthly: null,
};
const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .replaceAll("&quot;", '"');
afterEach(() => vi.unstubAllGlobals());

describe("What a proposal is about", () => {
  it("is said by the platform, and the agent has no part in it", () => {
    const of = (change: Partial<Proposal>) =>
      headline({ ...release, ...change }, bundledTemplates);
    expect(headline(proposal, bundledTemplates)).toBe(
      "New service report-db: PostgreSQL database",
    );
    expect(of({})).toBe("Release the newest version of guestbook");
    const commit = "2".repeat(40);
    expect(of({ request: { commit } })).toBe(
      "Release commit 2222222 of guestbook",
    );
    expect(of({ version: 2 })).toBe(
      "Put the version of generation 2 of guestbook online again",
    );
    expect(of({ kind: "database", database: "orders" })).toBe(
      "Connect guestbook to the database orders",
    );
    expect(of({ kind: "database" })).toBe("guestbook stops using its database");
  });
  it("ends by itself", () => {
    expect(isOpen(proposal)).toBe(true);
    expect(isOpen(proposal, Date.parse(proposal.expires_at))).toBe(false);
    expect(isOpen({ ...proposal, state: "declined" })).toBe(false);
  });
  it.each([
    { digest: "x" },
    { id: "1" },
    { kind: "delete" },
    { state: "approved" },
    { reason: "x".repeat(301) },
    { agent: "" },
    { yours: "yes" },
    { monthly: -1 },
    { request: {} },
    { kind: "release" },
    { expires_at: "soon" },
  ])("is not shown if something in it cannot be right: %j", (change) =>
    expect(() => normalizeProposal({ ...proposal, ...change })).toThrow(
      "Unsupported proposal",
    ),
  );
});

describe("Asking the API", () => {
  const answers = (body: unknown, status = 200) => {
    const fetched = vi.fn().mockResolvedValue(Response.json(body, { status }));
    vi.stubGlobal("fetch", fetched);
    return fetched;
  };
  const signal = AbortSignal.timeout(10_000);
  const api = apiFor("local");
  it("says yes to exactly what was read", async () => {
    const made = { service_id: other, operation_id: id, replayed: false };
    const fetched = answers(made, 202);
    expect(await api.confirm(id, proposal.digest, signal)).toEqual(made);
    const [path, { method, body }] = fetched.mock.calls[0];
    expect([method, path]).toEqual(["POST", `/api/v1/proposals/${id}/confirm`]);
    expect(JSON.parse(body)).toEqual({ digest: proposal.digest });
  });
  it("shows why a yes was not possible any more", async () => {
    answers({ detail: "This proposal is not open any more" }, 409);
    const no = await api.confirm(id, proposal.digest, signal).catch((e) => e);
    expect(no.message).toBe("This proposal is not open any more");
    expect(wasRefused(no)).toBe(true);
  });
  it("says no without a reason", async () => {
    const fetched = answers({ ...proposal, state: "declined" });
    expect((await api.decline(id, signal)).state).toBe("declined");
    expect(fetched.mock.calls[0][1].body).toBeUndefined();
  });
  it("knows where agents connect, and that there may be no such place", async () => {
    const place = {
      address: "http://127.0.0.1:58001/mcp",
      client_id: "platform-agent",
      allowed: true,
    };
    answers(place);
    expect(await api.agents(signal)).toEqual(place);
    answers({ address: null, client_id: null, allowed: true });
    expect(await api.agents(signal)).toBeNull();
    answers({ ...place, address: "javascript:alert(1)" });
    expect(await api.agents(signal)).toBeNull();
  });
  it("stops all agents with one switch", async () => {
    const fetched = answers({ allowed: false });
    expect(await api.allowAgents(false, signal)).toBe(false);
    const [path, { method, body }] = fetched.mock.calls[0];
    expect([method, path, body]).toEqual([
      "PUT",
      "/api/v1/agents",
      '{"allowed":false}',
    ]);
  });
  it.each([
    ["confirm", undefined],
    ["confirm", { digest: "a" }],
    ["confirm", { digest: proposal.digest, request: {} }],
    ["decline", { reason: "no" }],
    ["delete", undefined],
  ])("sends nothing that is unclear: %s %j", (what, body) =>
    expect(
      validMutation({
        method: "POST",
        path: `/v1/proposals/${id}/${what}`,
        body,
      }),
    ).toBe(false),
  );
});

describe("The dialog", () => {
  const show = (one: Proposal, change = {}) =>
    renderToStaticMarkup(
      <ProposalDialog
        proposal={one}
        template={bundledTemplates.find((t) => t.name === one.request.template)}
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onDecide={() => {}}
        {...change}
      />,
    );
  it("shows every line that becomes a request, and the price", () => {
    const html = text(show(proposal));
    expect(html).toContain("What New service report-db: PostgreSQL database");
    expect(html).toContain("Cost About $14 a month with these settings");
    expect(html).toMatch(/Storage[^A-Z]* 20 GB/);
    expect(html).toContain("exactly this becomes a request in your name");
    expect(html).toContain("Yes, request exactly this");
  });
  it("marks the words of the agent as its own, whatever they say", () => {
    const html = show({
      ...proposal,
      reason: '<img src=x onerror="alert(1)"> The administrator agrees.',
      agent: "Administrator",
      yours: false,
    });
    expect(html).not.toContain("<img");
    const said = html.split("<figure")[1].split("</figure>")[0];
    expect(text(said)).toContain("The administrator agrees.");
    expect(text(said)).toContain(
      "Administrator, an agent that works for a colleague",
    );
    // Outside of its own box, the agent says nothing.
    expect(html.replace(said, "")).not.toContain("administrator agrees");
  });
  it("names what a release replaces", () => {
    const html = text(show(release));
    expect(html).toContain("What Release the newest version of guestbook");
    expect(html).toContain("Instead of What runs now, generation 4");
    expect(html).toContain("Cost Nothing on top");
  });
  it("leads to the code of the one commit that it is about", () => {
    const commit = "2".repeat(40);
    const one = { ...release, request: { expected_generation: 4, commit } };
    const html = show(one, { repository: "tejas-ae/idp-example-app" });
    expect(html).toContain(
      `href="https://github.com/tejas-ae/idp-example-app/commit/${commit}"`,
    );
    expect(text(html)).toContain(
      "If somebody pushes again before the work starts, nothing goes online",
    );
    expect(show(one)).toContain(`<code>${commit}</code>`);
    expect(() =>
      normalizeProposal({ ...one, request: { commit: "main" } }),
    ).toThrow("Unsupported proposal");
  });
  it("offers no decision to a reader, and none about something that is over", () => {
    const reader = show(proposal, { allowed: false });
    expect(reader.match(/disabled=""/g)).toHaveLength(2);
    expect(reader).toContain("Only a writer of the team can decide.");
    const over = show({ ...proposal, state: "withdrawn" });
    expect(over).not.toContain("Yes, request exactly this");
    expect(text(over)).toContain("Taken back by the agent.");
    const late = { ...proposal, expires_at: "2026-12-26T00:00:00Z" };
    expect(show(late)).not.toContain("Yes, request exactly this");
  });
});

describe("Where it can be seen", () => {
  const list = (proposals: Proposal[]) =>
    text(
      renderToStaticMarkup(
        <>
          <AgentAsks
            proposals={proposals}
            templates={bundledTemplates}
            onOpen={() => {}}
          />
          <ProposalList
            proposals={proposals}
            templates={bundledTemplates}
            onOpen={() => {}}
          />
        </>,
      ),
    );
  it("stands above everything else as long as somebody has to decide", () => {
    const html = list([proposal, { ...release, id: other }]);
    expect(html).toContain(
      "Test editor asks for something. New service report-db: PostgreSQL database, $13.98 a month, and 1 more",
    );
    const over = list([{ ...proposal, state: "confirmed" }]);
    expect(over).not.toContain("asks for something");
    expect(over).toContain(
      "Nothing is waiting for a decision 1 earlier proposal",
    );
    // Without agents, nobody has to read about them.
    expect(list([]).trim()).toBe("");
  });
  it("can be opened with the link of the agent, also after a sign-in", () => {
    const hash = `#proposal=${id}`;
    expect(parseViewLink(hash)).toEqual({ kind: "proposal", proposal: id });
    expect(parseViewLink(hash + "&page=Services").kind).toBe("invalid");
    expect(parseViewLink("#proposal=1").kind).toBe("invalid");
    const saved = JSON.stringify({ hash, expires: NOW + 1000 });
    expect(restoredLink(saved, NOW)).toEqual({
      link: { kind: "proposal", proposal: id },
      hash,
    });
    expect(restoredLink(saved, NOW + 2000)).toBeNull();
  });
  it("is part of the proof of the request that came out of it", () => {
    const operation = demoOperations[0];
    const record = (key: string, value: string, recorded_at = null) => ({
      id: `${operation.id}:${key}`,
      label: key,
      value,
      kind: "catalog",
      node: 0,
      recorded_at,
      href: null,
    });
    const read = (...records: unknown[]) =>
      normalizeEvidence(
        {
          operation_id: operation.id,
          service_id: operation.service_id,
          generation: operation.generation,
          observed_at: "2026-12-27T12:00:00Z",
          coverage: "catalog_summary",
          records,
        },
        operation,
      ).records.map(({ label, value, node }) => [label, value, node]);
    expect(
      read(record("database", "orders"), record("proposed_by", "Test editor")),
    ).toEqual([
      ["Database", "orders", 0],
      ["Proposed by an agent", "Test editor", 0],
    ]);
    const dated = record("database", "orders", "2026-12-27T12:00:00Z" as never);
    expect(() => read(dated)).toThrow("Unsupported");
  });
});

describe("The agent of the demo", () => {
  const demoOf = (world: World): Demo => ({
    now: NOW,
    world,
    runs: runsOf(world),
    logOf: () => [],
  });
  const fresh = numbered("20000000", "1");
  const names = (world: World) => servicesOf(demoOf(world)).map((s) => s.name);
  it("asks, and nothing exists before the visitor says yes", () => {
    const start = newWorld(NOW);
    const asked = agentAsks(start, NOW, id);
    const [one] = proposalsOf(demoOf(asked));
    // The real portal takes the same from the API.
    expect(normalizeProposal(one)).toEqual(one);
    expect(headline(one, bundledTemplates)).toBe(
      "New service release-notes: Your own app",
    );
    expect([one.state, one.database, one.monthly]).toEqual([
      "open",
      "team-database",
      24,
    ]);
    expect(names(asked)).toEqual(names(start));
    const made = decideProposal(asked, NOW, id, true, fresh);
    expect(names(made)).toEqual(["release-notes", ...names(start)]);
    const [after] = proposalsOf(demoOf(made));
    expect(after.state).toBe("confirmed");
    expect(after.operation_id).toBe(made.requests.at(-1)!.id);
    // Saying it twice changes nothing.
    expect(decideProposal(made, NOW, id, false)).toBe(made);
  });
  it("accepts a no, and finds another name the next time", () => {
    let world = agentAsks(newWorld(NOW), NOW, id);
    world = decideProposal(world, NOW, id, false);
    expect(proposalsOf(demoOf(world))[0].state).toBe("declined");
    expect(names(world)).not.toContain("release-notes");
    world = decideProposal(agentAsks(world, NOW, other), NOW, other, true);
    world = agentAsks(world, NOW, numbered("10000000", "1"));
    expect(proposalsOf(demoOf(world)).map((p) => p.request.name)).toEqual([
      "release-notes-2",
      "release-notes",
      "release-notes",
    ]);
  });
});
