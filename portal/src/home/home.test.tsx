import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { answered, costs, created, released, removed } from "../facts";
import { pen } from "./axo";
import type { Place } from "./axo";
import { Building, refusals } from "./Building";
import Home from "./Home";
import styles from "./plan.css?raw";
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
      "agents",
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
    expect(doors).toMatch(/Team<.*With your account.*Requests are real/s);
    expect(doors).toMatch(/href="\/login\/">Sign in/);
    // One word for one thing: nobody has to know what a dashboard would be.
    expect(html).not.toMatch(/dashboard/i);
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
  it("gives every id only once, also with two drawings that have arrows", () => {
    const ids = [...html.matchAll(/ id="([^"]+)"/g)].map(([, id]) => id);
    expect(ids).toContain("tip");
    expect(ids).toContain("plan-tip");
    expect(new Set(ids).size).toBe(ids.length);
  });
  it("says in words what an agent does and what it cannot do", () => {
    const begin = html.indexOf('id="agents"');
    const agents = html.slice(begin, html.indexOf("</section>", begin));
    expect(agents.match(/<li class="(open current)?"><button/g)).toHaveLength(
      6,
    );
    // Real names from the interface for agents, so that nobody learns wrong ones here.
    for (const word of ["propose_service", "state: open", "proven: true"])
      expect(agents).toContain(`<code>${word}</code>`);
    for (const { what, answer } of refusals)
      expect(agents).toContain(`<span>${what}</span><em>${answer}</em>`);
    expect(agents).toContain("docs/CODING_AGENTS.md");
    // Without movement, the house stands there at once, and nothing plays by itself.
    expect(agents).toContain("plan ready");
    expect(agents).toMatch(/Play<\/button>/);
  });
});

describe("the house of the agent", () => {
  const draw = (step: number, refusal: string | null = null) =>
    renderToStaticMarkup(
      <svg>
        <Building turn={1} step={step} refusal={refusal} />
      </svg>,
    );
  it("begins as a plan and ends as a view with one scale in all directions", () => {
    const plan = pen(0);
    expect(plan.at(120, 80, 60)).toEqual(plan.at(120, 80));
    expect(plan.at(220, 80)[1]).toBe(plan.at(120, 80)[1]);
    expect(plan.at(120, 180)[0]).toBe(plan.at(120, 80)[0]);
    const [ox, oy] = pen(1).at(100, 100);
    for (const place of [
      [200, 100],
      [100, 200],
      [100, 100, 100],
    ] as Place[]) {
      const [x, y] = pen(1).at(...place);
      expect(Math.hypot(x - ox, y - oy)).toBeCloseTo(100, 0);
    }
  });
  it("stays on its sheet all the way", () => {
    const corners: Place[] = [
      [0, 0, 24],
      [600, 0],
      [600, 200, -9],
      [400, 400, -9],
      [200, 600, -9],
      [0, 600],
      [560, 50, 196],
    ];
    for (let turn = 0; turn <= 1; turn += 0.02)
      for (const corner of corners) {
        const [x, y] = pen(turn).at(...corner);
        expect(x, `${corner} at ${turn}`).toBeGreaterThan(28);
        expect(x, `${corner} at ${turn}`).toBeLessThan(1172);
        expect(y, `${corner} at ${turn}`).toBeGreaterThan(28);
        expect(y, `${corner} at ${turn}`).toBeLessThan(566);
      }
  });
  it("lights another part at every step", () => {
    const pictures = [1, 2, 3, 4, 5, 6].map((step) => draw(step));
    pictures.forEach((picture, index) =>
      expect(picture).toMatch(
        new RegExp(`class="station on">.*?class="n"[^>]*>${index + 1}<`, "s"),
      ),
    );
    expect(new Set(pictures).size).toBe(6);
    // The door to the workshop opens after the yes, and the house is only planned until then.
    for (const [step, door, sign] of [
      [4, "leaf shut", "PLANNED"],
      [5, "leaf open", "BUILT"],
      [6, "leaf open", "CHECKED"],
    ] as const) {
      expect(pictures[step - 1].split(door).length - 1).toBe(
        step === 4 ? 1 : 2,
      );
      expect(pictures[step - 1]).toContain(`>${sign}</text>`);
    }
  });
  it("lets an agent get to its counter and nowhere else", () => {
    // Its own place, the way to its door, the room with the counter, and the open ground around the house.
    const allowed = ([x, y]: Place) =>
      y >= 400 || (x > 8 && x < 196 && y > 204 && y < 400) || x > 424;
    const yard = ([x, y]: Place) => x > 424 && y < 200;
    for (const { mark, way, answer } of refusals) {
      for (const place of way) {
        expect(allowed(place), `${mark} at ${place}`).toBe(true);
        expect(yard(place), `${mark} at ${place}`).toBe(false);
      }
      const picture = draw(1, mark);
      expect(picture).toContain(`>${answer}</text>`);
      expect(picture).not.toMatch(/ on"/);
      // Nobody has said yes, so the workshop is closed and nothing is built.
      expect(picture.split('class="leaf shut"').length - 1).toBe(1);
      expect(picture).toContain("PLANNED");
    }
    expect(draw(1, "E")).toContain("leaf shut no");
    expect(new Set(refusals.map(({ mark }) => mark)).size).toBe(5);
  });
  it("keeps its styles to itself", () => {
    // Other drawings on the page have tags and a ground as well.
    expect(styles.length).toBeGreaterThan(5000);
    for (const [rule] of styles.matchAll(/^\s*(?:\.|:root)[^{;]*(?=\{)/gm))
      for (const selector of rule.split(/,(?![^(]*\))/))
        expect(selector.trim()).toMatch(/\.home \.(studio\.)?plan\b/);
  });
});
