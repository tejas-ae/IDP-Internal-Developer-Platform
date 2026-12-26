import { describe, expect, it } from "vitest";
import { demoServices } from "./fixtures";
import { normalizeService } from "./domain";
import type { HealthCheck, Service } from "./domain";
import {
  clock,
  CURRENT_FOR,
  currentHealth,
  healthLine,
  seemsHealthy,
} from "./health";

const now = Date.now();
const ago = (ms: number) => new Date(now - ms).toISOString();
const service = (
  check: Partial<HealthCheck> | null,
  change: Partial<Service> = {},
): Service => ({
  ...demoServices[0],
  observed_health: "healthy",
  observed_at: "2026-10-16T14:23:00Z",
  health_check: check && {
    status: "healthy",
    checked_at: ago(4000),
    since: ago(600_000),
    generation: 2,
    ...check,
  },
  ...change,
});

describe("The automatic health check", () => {
  it("says when the service answered last", () => {
    const current = currentHealth(service({}), now)!;
    expect(current.tone).toBe("complete");
    expect(current.detail).toBe(`checked ${clock(ago(4000))}`);
    expect(healthLine(service({}))).toMatch(/^Healthy now, checked /);
  });
  it("says since when it does not answer", () => {
    const silent = service({ status: "unhealthy", generation: null });
    expect(currentHealth(silent, now)).toMatchObject({
      tone: "failed",
      label: "Not answering",
      detail: `since ${clock(ago(600_000))}`,
    });
    // The recorded value is older and may not hide the problem.
    expect(seemsHealthy(silent)).toBe(false);
  });
  it("does not call an old answer the current one", () => {
    const old = service({ checked_at: ago(CURRENT_FOR + 1000) });
    expect(currentHealth(old, now)).toBeNull();
    expect(healthLine(old)).toMatch(/^Last answer /);
  });
  it("falls back to the recorded value when nobody can ask", () => {
    expect(healthLine(service(null))).toMatch(/^Last seen healthy, /);
    expect(healthLine(service(null), true)).toMatch(/^Recorded healthy, /);
    expect(healthLine(service(null, { observed_health: null }))).toBe(
      "No health observation",
    );
    expect(seemsHealthy(service(null))).toBe(true);
  });
  it("stays silent about a service that is being removed", () => {
    const leaving = service({}, { desired_state: "absent" });
    expect(currentHealth(leaving, now)).toBeNull();
    expect(healthLine(leaving)).not.toContain("now");
  });
  it.each([
    undefined,
    null,
    "healthy",
    { status: "great", checked_at: ago(0), since: ago(0), generation: 1 },
    { status: "healthy", checked_at: "soon", since: ago(0), generation: 1 },
    { status: "healthy", checked_at: ago(0), generation: 1 },
  ])("treats an unusable answer as no answer: %j", (health_check) =>
    expect(
      normalizeService({ ...demoServices[0], health_check }).health_check,
    ).toBeNull(),
  );
  it("keeps the answer of the API and nothing else", () => {
    const answer = {
      status: "healthy",
      checked_at: ago(0),
      since: ago(0),
      generation: "2",
      address: "http://private.example",
    };
    expect(
      normalizeService({ ...demoServices[0], health_check: answer })
        .health_check,
    ).toEqual({
      status: "healthy",
      checked_at: answer.checked_at,
      since: answer.since,
      generation: null,
    });
  });
});
