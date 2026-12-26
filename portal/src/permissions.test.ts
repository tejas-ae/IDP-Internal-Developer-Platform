import { describe, it, expect } from "vitest";
import { mayWrite, requestTeam } from "./permissions";
import { demoServices } from "./fixtures";
const memberships = [
  { slug: "platform", role: "reader" },
  { slug: "other-team", role: "writer" },
];
const pending = {
  owner: "user",
  key: "original-key",
  label: "inventory-api",
  method: "POST",
  path: `/v1/services/${demoServices[0].id}/releases`,
  body: { expected_generation: 1, source_commit: "a".repeat(40) },
};
describe("Team-scoped controls", () => {
  it("does not use write access from another team", () =>
    expect(mayWrite("platform", memberships)).toBe(false));
  it("permits only the matching writer team", () =>
    expect(mayWrite("other-team", memberships)).toBe(true));
  it("refuses absent or unknown membership", () => {
    expect(mayWrite(null, memberships)).toBe(false);
    expect(mayWrite("new-team", memberships)).toBe(false);
  });
  it("resolves a retry against its original service rather than the current dialog", () =>
    expect(requestTeam(pending, demoServices)).toBe("platform"));
  it("requires the original service to be loaded before offering a retry", () =>
    expect(requestTeam(pending, [])).toBeNull());
  it("uses the original create team for a saved create request", () =>
    expect(
      requestTeam(
        { ...pending, path: "/v1/services", body: { team: "other-team" } },
        demoServices,
      ),
    ).toBe("other-team"));
});
