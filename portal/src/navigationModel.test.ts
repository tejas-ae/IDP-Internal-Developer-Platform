import { describe, expect, it } from "vitest";
import { demoOperations, demoServices } from "./fixtures";
import {
  linkedOperation,
  matchingCommands,
  moveCommand,
  navigationCommands,
  parseViewLink,
  restoredLink,
  stepAvailable,
  viewLinkHash,
} from "./navigationModel";
import type { ViewLink } from "./navigationModel";

const service = demoServices[1],
  current = demoOperations[1],
  prior = {
    ...current,
    id: "20000000-0000-4000-8000-000000000001",
    generation: 1,
    kind: "create",
  };
const view: ViewLink = {
  workspace: "aws",
  mode: "live",
  page: "Overview",
  service: service.id,
  operation: prior.id,
  step: "provision",
  tab: "Evidence",
};
describe("Bounded view destinations", () => {
  it("round trips a workspace, historical operation, canonical step and detail tab", () =>
    expect(parseViewLink(viewLinkHash(view))).toEqual({
      kind: "view",
      value: view,
    }));
  it.each(["", "#", "#main"])("keeps %s outside view resolution", (hash) =>
    expect(parseViewLink(hash)).toEqual({ kind: "none" }),
  );
  it("retains a legacy service hint without inventing a workspace or operation", () =>
    expect(parseViewLink("#service=" + service.id)).toEqual({
      kind: "legacy",
      service: service.id,
    }));
  it.each([
    "#workspace=aws&mode=demo&page=Overview",
    "#workspace=production&mode=live&page=Overview",
    "#workspace=local&mode=admin&page=Overview",
    "#workspace=local&mode=live&page=Delete",
    "#workspace=local&mode=live&page=Overview&scope=platform:write",
    "#workspace=local&mode=live&page=Overview&redirect=https://example.com",
    "#workspace=local&mode=live&page=Overview&token=secret",
    "#workspace=local&mode=live&page=Overview&page=Services",
    "#workspace=local&mode=live&page=Overview&service=../../admin",
    "#workspace=local&mode=live&page=Overview&operation=" + prior.id,
    "#workspace=local&mode=live&page=Overview&step=verify",
    "#workspace=local&mode=live&page=Overview&tab=Evidence",
    "#workspace=local&mode=live&page=Overview&service=" +
      service.id +
      "&operation=" +
      prior.id +
      "&step=deploy",
    "#workspace=local&mode=live&page=Activity&service=" +
      service.id +
      "&operation=" +
      prior.id +
      "&step=verify",
    "#workspace=local&mode=live&page=Services&service=" +
      service.id +
      "&operation=" +
      prior.id +
      "&tab=Evidence",
    "#service=NOT-A-UUID",
    "#" + "a".repeat(701),
  ])("rejects unsupported link %s", (hash) =>
    expect(parseViewLink(hash)).toEqual({ kind: "invalid" }),
  );
  it("builds page links with no record identity or authorization information", () =>
    expect(
      viewLinkHash({ workspace: "local", mode: "demo", page: "Architecture" }),
    ).toBe("#workspace=local&mode=demo&page=Architecture"));
  it("rejects a builder request that violates the route contract", () =>
    expect(() => viewLinkHash({ ...view, mode: "demo" })).toThrow(
      "Unsupported view link",
    ));
  it("resolves the exact earlier request without replacing it with current", () =>
    expect(linkedOperation(service, prior.id, [current, prior])).toBe(prior));
  it.each(["missing", "foreign", "future", "current-id", "zero"])(
    "leaves %s operations unresolved",
    (change) => {
      const operation = {
        ...current,
        ...(change === "foreign"
          ? { service_id: "foreign" }
          : change === "future"
            ? { generation: 3 }
            : change === "current-id"
              ? { id: prior.id }
              : change === "zero"
                ? { generation: 0 }
                : {}),
      };
      expect(
        linkedOperation(
          service,
          change === "missing" ? "unavailable" : operation.id,
          [operation],
        ),
      ).toBeNull();
    },
  );
  it("resolves no operation without a loaded service", () =>
    expect(linkedOperation(undefined, prior.id, [prior])).toBeNull());
  it("uses canonical step indexes rather than a compressed release position", () => {
    expect(stepAvailable("release", 2)).toBe(false);
    expect(stepAvailable("release", 3)).toBe(true);
    expect(stepAvailable("delete", 2)).toBe(true);
    expect(stepAvailable("delete", 1)).toBe(false);
    expect(stepAvailable("create", 2)).toBe(true);
    expect(stepAvailable("unexpected", 0)).toBe(false);
    expect(stepAvailable("create", 1.5)).toBe(false);
    expect(stepAvailable("create", 2, "virtual-machine")).toBe(true);
    expect(stepAvailable("create", 4, "virtual-machine")).toBe(false);
  });
  const now = 1000000,
    pending = (hash: string, expires = now + 300000) =>
      JSON.stringify({ hash, expires });
  it("restores only a validated short-lived live destination across sign-in", () =>
    expect(restoredLink(pending(viewLinkHash(view)), now)).toEqual({
      link: { kind: "view", value: view },
      hash: viewLinkHash(view),
    }));
  it.each([
    "expired",
    "too-far",
    "bad-time",
    "invalid",
    "demo",
    "bad-json",
    "missing",
    "oversized",
  ])("does not restore %s saved navigation", (change) => {
    const raw =
      change === "expired"
        ? pending(viewLinkHash(view), now - 1)
        : change === "too-far"
          ? pending(viewLinkHash(view), now + 600001)
          : change === "bad-time"
            ? JSON.stringify({ hash: viewLinkHash(view), expires: "tomorrow" })
            : change === "invalid"
              ? pending("#token=private")
              : change === "demo"
                ? pending(
                    viewLinkHash({
                      workspace: "local",
                      mode: "demo",
                      page: "Overview",
                    }),
                  )
                : change === "bad-json"
                  ? "{"
                  : change === "missing"
                    ? null
                    : "a".repeat(1501);
    expect(restoredLink(raw, now)).toBeNull();
  });
});
describe("Loaded workspace command navigation", () => {
  const commands = navigationCommands(
    [service],
    [
      current,
      prior,
      current,
      { ...prior, id: "foreign", service_id: "other-service" },
      { ...prior, id: "future", generation: 3 },
    ],
  );
  it("contains seven pages, one service and two authorized-scope loaded requests without duplicates", () => {
    expect(commands).toHaveLength(10);
    expect(new Set(commands.map((c) => c.id)).size).toBe(10);
    expect(
      commands.filter((c) => c.category === "Request").map((c) => c.operation),
    ).toEqual([current.id, prior.id]);
  });
  it("does not invent request commands for an unloaded service", () =>
    expect(
      navigationCommands([], [current]).every((c) => c.category === "Page"),
    ).toBe(true));
  it("searches multiple case-insensitive terms across category, name, generation and identity", () => {
    expect(
      matchingCommands(commands, "  REQUEST  g1 create ").map(
        (c) => c.operation,
      ),
    ).toEqual([prior.id]);
    expect(
      matchingCommands(commands, prior.id).map((c) => c.operation),
    ).toEqual([prior.id]);
    expect(
      matchingCommands(commands, "documentation").map((c) => c.page),
    ).toEqual(["Documentation"]);
  });
  it("keeps empty and unmatched searches purposeful without mutation commands", () => {
    expect(matchingCommands(commands, "   ")).toEqual(commands);
    expect(matchingCommands(commands, "no-such-destination")).toEqual([]);
    expect(
      commands.every((c) =>
        [
          "Overview",
          "Services",
          "Spending",
          "Requests",
          "Activity",
          "Architecture",
          "Documentation",
        ].includes(c.page),
      ),
    ).toBe(true);
  });
  it("wraps arrow selection and keeps an empty result inert", () => {
    expect(moveCommand(0, -1, 3)).toBe(2);
    expect(moveCommand(2, 1, 3)).toBe(0);
    expect(moveCommand(1, 1, 3)).toBe(2);
    expect(moveCommand(0, 1, 0)).toBe(0);
  });
});
