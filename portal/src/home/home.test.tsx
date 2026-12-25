import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { costs, created, released } from "./facts";
import Home from "./Home";
import { sheets } from "./sheets";
import request from "../../../evidence/aws-install/portal-request-check.json";
import release from "../../../evidence/aws-install/aws-release-check.json";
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
    for (const id of ["how-it-works", "recovery", "ownership", "try-it"])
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
