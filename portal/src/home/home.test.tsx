import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { answered, costs, created, released, removed } from "../facts";
import Home from "./Home";
import { sheets } from "./sheets";
import request from "../../../evidence/aws-install/portal-request-check.json";
import release from "../../../evidence/aws-install/aws-release-check.json";
import another from "../../../evidence/aws-install/portal-release-check.json";
import deletion from "../../../evidence/aws-install/portal-deletion-check.json";
import estimate from "../../../evidence/aws-foundations/cost-estimate.json";

describe("the numbers", () => {
  it("of the demo are the measured ones as well", () => {
    // The steps of the demo are compared with these reports in demo/demo.test.ts.
    expect(answered.closed).toBe(another.closed_release.seconds);
    expect(answered.steps).toEqual(
      another.release.steps.map((step) => step.seconds),
    );
  });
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
  it("has one main heading and named sections", () => {
    expect(html.match(/<h1/g)).toHaveLength(1);
    for (const id of [
      "architecture",
      "how-it-works",
      "recovery",
      "removal",
      "ownership",
      "try-it",
    ])
      expect(html).toContain(`aria-labelledby="${id}-title"`);
  });
  it("shows two ways in, at the top and before everything else, and says what each one is", () => {
    const header = html.slice(0, html.indexOf("</header>"));
    expect(header).toContain('href="/demo/">Try the demo</a>');
    expect(header).toContain('href="/login/">Sign in</a>');
    const doors = html.slice(html.indexOf("<h1"), html.indexOf('class="line"'));
    expect(doors.split('class="door').length - 1).toBe(3);
    expect(doors).toMatch(/Demo<.*No account needed.*nothing real is created/s);
    expect(doors).toMatch(/href="\/demo\/">Start the demo/);
    expect(doors).toMatch(/Team<.*With the demo account.*filled in for you/s);
    expect(doors).toMatch(/href="\/login\/">Sign in/);
    // One word for one thing: nobody has to know what a dashboard would be.
    expect(html).not.toMatch(/dashboard/i);
  });
  it("says that everything is real behind the door of a connected platform", () => {
    for (const name of ["URL", "REALM", "CLIENT_ID"])
      vi.stubEnv("VITE_OIDC_" + name, "http://127.0.0.1:58080");
    const connected = renderToStaticMarkup(<Home />);
    vi.unstubAllEnvs();
    expect(connected).toMatch(/Team<.*With your account.*Requests are real/s);
    expect(connected).not.toContain("demo account");
  });
  it("names who made it and a way to reach them, without a private address", () => {
    expect(html).toMatch(/built by<\/dt><dd>Tejas Attarde/i);
    expect(html).toContain('<a href="https://github.com/tejas-ae">');
    expect(html).not.toMatch(/mailto:|[a-z0-9.]+@[a-z0-9]+\.[a-z]/i);
  });
  it("tells the way of a request in six short steps", () => {
    const begin = html.indexOf('class="line"');
    const line = html.slice(begin, html.indexOf("<section", begin));
    const names = ["Ask", "Hand over", "Prepare", "Build", "Start", "Check"];
    let last = 0;
    for (const name of names) {
      const at = line.indexOf(`</svg>${name}</button>`);
      expect(at, name).toBeGreaterThan(last);
      last = at;
    }
    // Without movement, the page shows the end of the story right away.
    expect(html).toContain("the service is running.");
    expect(line.match(/class="mark complete"/g)).toHaveLength(6);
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
