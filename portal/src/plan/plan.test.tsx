import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { agents } from "./agents";
import { pen, SHEET } from "./axo";
import type { Place } from "./axo";
import styles from "./plan.css?raw";
import { Picture } from "./Plan";
import { scenes } from "./scenes";
import type { Scene } from "./scene";

const all = Object.entries(scenes) as [string, Scene][];
const draw = (scene: Scene, step: number, refusal: string | null = null) =>
  renderToStaticMarkup(
    <svg>
      <Picture scene={scene} turn={1} step={step} refusal={refusal} />
    </svg>,
  );
type Room = { x0: number; y0: number; x1: number; y1: number };
const apart = (a: Room, b: Room) =>
  a.x1 <= b.x0 || b.x1 <= a.x0 || a.y1 <= b.y0 || b.y1 <= a.y0;

describe("the eye", () => {
  const { site } = agents;
  it("begins as a plan and ends as a view with one scale in all directions", () => {
    const plan = pen(0, site);
    expect(plan.at(120, 80, 60)).toEqual(plan.at(120, 80));
    expect(plan.at(220, 80)[1]).toBe(plan.at(120, 80)[1]);
    expect(plan.at(120, 180)[0]).toBe(plan.at(120, 80)[0]);
    const [ox, oy] = pen(1, site).at(100, 100);
    for (const place of [
      [200, 100],
      [100, 200],
      [100, 100, 100],
    ] as Place[]) {
      const [x, y] = pen(1, site).at(...place);
      expect(Math.hypot(x - ox, y - oy)).toBeCloseTo(100, 0);
    }
  });
});

describe.each(all)("the drawing %s", (_, scene) => {
  it("stays on its sheet all the way", () => {
    for (let turn = 0; turn <= 1; turn += 0.02)
      for (const corner of scene.site.outline) {
        const [x, y] = pen(turn, scene.site).at(...corner);
        const where = `${corner} at ${turn.toFixed(2)}`;
        expect(x, where).toBeGreaterThan(28);
        expect(x, where).toBeLessThan(SHEET.w - 28);
        expect(y, where).toBeGreaterThan(28);
        expect(y, where).toBeLessThan(SHEET.h - 74);
      }
  });
  it("lights another part at every step, and names it", () => {
    const pictures = scene.steps.map((_, index) => draw(scene, index + 1));
    for (const picture of pictures) expect(picture).toMatch(/ on"/);
    expect(new Set(pictures).size).toBe(scene.steps.length);
    expect(scene.stations).toHaveLength(scene.steps.length);
    expect(scene.summary.length).toBeGreaterThan(120);
    for (const station of scene.stations)
      if (station) expect(station.name && station.note).toBeTruthy();
  });
  it("has names that touch neither each other nor the frame", () => {
    // The lettering is monospaced, so its size is known without a browser.
    const ink = pen(1, scene.site);
    const labels = scene.stations.flatMap((station, index) => {
      if (!station) return [];
      const { at, to, name, note, right } = station;
      const [x] = ink.at(...at);
      const wide = Math.max(name.length * 7.5, note.length * 6.3) + 17;
      return [
        {
          name,
          index,
          x0: right ? x - 10 : x - wide,
          x1: right ? x + wide : x + 10,
          y0: to - 11,
          y1: to + 17,
        },
      ];
    });
    for (const one of labels) {
      expect(one.x0, one.name).toBeGreaterThan(30);
      expect(one.x1, one.name).toBeLessThan(SHEET.w - 30);
      expect(one.y0, one.name).toBeGreaterThan(30);
      expect(one.y1, one.name).toBeLessThan(SHEET.h - 74);
      for (const other of labels)
        if (one.index < other.index)
          expect(apart(one, other), `${one.name} and ${other.name}`).toBe(true);
    }
    // No pole runs through the name of another place.
    scene.stations.forEach((station, index) => {
      if (!station) return;
      const [x, y] = ink.at(...station.at);
      const pole = {
        x0: x - 1,
        x1: x + 1,
        y0: Math.min(y, station.to),
        y1: Math.max(y, station.to),
      };
      for (const one of labels)
        if (one.index !== index)
          expect(apart(pole, one), `${station.name} through ${one.name}`).toBe(
            true,
          );
    });
    // The words in the title block have their own limit.
    expect(scene.title.length).toBeLessThan(26);
  });
  it("shows where each closed way ends, and what the answer is", () => {
    const closed = scene.refusals?.all ?? [];
    expect(new Set(closed.map(({ mark }) => mark)).size).toBe(closed.length);
    for (const { mark, answer } of closed) {
      const picture = draw(scene, 1, mark);
      expect(picture).toContain(`>${answer}</text>`);
      expect(picture).not.toMatch(/ on"/);
    }
  });
});

describe("the house of the agent", () => {
  const refusals = agents.refusals!.all;
  it("opens the workshop after the yes, and the house is only planned until then", () => {
    for (const [step, shut, sign] of [
      [4, 1, "PLANNED"],
      [5, 0, "BUILT"],
      [6, 0, "CHECKED"],
    ] as const) {
      const picture = draw(agents, step);
      expect(picture.split('class="leaf shut').length - 1).toBe(shut);
      expect(picture).toContain(`>${sign}</text>`);
    }
  });
  it("lets an agent get to its counter and nowhere else", () => {
    // Its own place, the way to its door, the room with the counter, and the open ground around the house.
    const allowed = ([x, y]: Place) =>
      y >= 400 || (x > 8 && x < 196 && y > 204 && y < 400) || x > 424;
    const yard = ([x, y]: Place) => x > 424 && y < 200;
    for (const { mark, way } of refusals) {
      for (const place of way) {
        expect(allowed(place), `${mark} at ${place}`).toBe(true);
        expect(yard(place), `${mark} at ${place}`).toBe(false);
      }
      const picture = draw(agents, 1, mark);
      // Nobody has said yes, so the workshop is closed and nothing is built.
      expect(picture).toContain('class="leaf shut"');
      expect(picture).toContain("PLANNED");
    }
    expect(draw(agents, 1, "E")).toContain("leaf shut no");
  });
});

describe("the styles", () => {
  it("write all colors of one movement in the same way", () => {
    // Between #fff and a mixed color, Chrome counts wrong, and a white machine turns yellow on its way.
    let mixed = 0;
    for (const [, name, steps] of styles.matchAll(
      /@keyframes ([\w-]+) \{((?:[^{}]*\{[^{}]*\})*)/g,
    )) {
      const colors = [...steps.matchAll(/(?:fill|stroke|color): ([^;]+);/g)];
      // The build shortens a mixed color without a variable to a plain one.
      const ways = colors.map(([, color]) => /^color-mix\(.*var\(/.test(color));
      expect(new Set(ways).size, name).toBeLessThan(2);
      if (ways[0]) mixed++;
    }
    expect(mixed).toBe(1);
  });
  it("belong to these drawings only", () => {
    // Other drawings on the page have tags and a ground as well.
    expect(styles.length).toBeGreaterThan(5000);
    for (const [rule] of styles.matchAll(/^\s*(?:\.|:root)[^{;]*(?=\{)/gm))
      for (const selector of rule.split(/,(?![^(]*\))/))
        expect(selector.trim()).toMatch(/\.home \.(studio\.)?plan\b/);
  });
});
