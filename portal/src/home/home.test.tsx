import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { answered, costs, created, released, removed } from "./facts";
import Home from "./Home";
import { sheets } from "./sheets";
import request from "../../../evidence/aws-install/portal-request-check.json";
import release from "../../../evidence/aws-install/aws-release-check.json";
import another from "../../../evidence/aws-install/portal-release-check.json";
import deletion from "../../../evidence/aws-install/portal-deletion-check.json";
import estimate from "../../../evidence/aws-foundations/cost-estimate.json";

describe("the numbers", () => {
  it("are the measured ones", () => {
    expect(created.steps.map((step) => step.seconds)).toEqual(
      request.steps.map((step) => step.seconds),
    );
    expect(released.seconds).toBeCloseTo(
      release.accepted_through_result_seconds,
      1,
    );
    expect(released.recovery).toBeCloseTo(
      release.recovery.replacement_launch_through_original_result_seconds,
      1,
    );
    expect(request.success && release.success).toBe(true);
    const asked = another.asked_during_the_release;
    expect(answered.requests).toBe(asked.requests);
    expect(asked.not_answered).toBe(0);
    expect(another.success).toBe(true);
  });
  it("account for every second of the deletion", () => {
    const measured: Record<string, number> = deletion.seconds;
    for (const { name, keys, seconds } of removed.parts)
      expect(
        keys.reduce((sum, key) => sum + measured[key], 0),
        name,
      ).toBe(seconds);
    expect(removed.parts.flatMap((part) => part.keys).sort()).toEqual(
      Object.keys(measured).sort(),
    );
    expect(deletion.success && deletion.checks.nothing_left).toBe(true);
  });
  it("use the published price estimate", () => {
    expect(costs.platformPerDay).toBeCloseTo(
      Number(estimate.estimated_total_usd_per_day),
      2,
    );
  });
});

describe("the page", () => {
  let html = "";
  beforeAll(() => {
    vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
    html = renderToStaticMarkup(<Home />);
  });
  it("has one main heading, named sections and a way into the portal", () => {
    expect(html.match(/<h1/g)).toHaveLength(1);
    for (const id of [
      "how-it-works",
      "recovery",
      "removal",
      "ownership",
      "try-it",
    ])
      expect(html).toContain(`aria-labelledby="${id}-title"`);
    expect(html).toContain('href="/app/"');
  });
  it("explains every drawing in words and highlights each step", () => {
    for (const { no, summary, steps, draw } of sheets) {
      expect(summary.length, no).toBeGreaterThan(80);
      const pictures = steps.map((_, index) =>
        renderToStaticMarkup(<svg>{draw(index + 1)}</svg>),
      );
      for (const picture of pictures) expect(picture, no).toMatch(/ on"/);
      expect(new Set(pictures).size, no).toBe(steps.length);
    }
  });
});
