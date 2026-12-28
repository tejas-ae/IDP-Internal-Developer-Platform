import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { floors } from "./floors";
import { flow, GROUND, marks, placeAt, plots, requests, SIZE } from "./journey";
import type { Request } from "./journey";
import {
  arrived,
  DEEP,
  floorAt,
  gapsAt,
  Layers,
  onSheet,
  topsAt,
  WIDE,
} from "./Layers";
import styles from "./layers.css?raw";

const first = (count: number) => {
  const coming = requests();
  return Array.from({ length: count }, () => coming.next().value);
};
const all = first(40);
const woken = ({ awake }: Request, part: string) =>
  awake.filter(([name]) => name === part);

describe("a request", () => {
  it("passes every floor from above, and its proof comes back to the catalog", () => {
    for (const { way, shapes } of all) {
      const passed = way
        .map(({ floor }) => floor)
        .filter((floor, index, list) => floor !== list[index - 1]);
      expect(passed).toEqual([0, 1, 2, 3, 4, GROUND, 1]);
      expect(shapes[0][0]).toBe("paper");
      expect(shapes.slice(-2).map(([shape]) => shape)).toEqual([
        "box",
        "proof",
      ]);
      for (let i = 1; i < way.length; i++)
        expect(way[i].at).toBeGreaterThanOrEqual(way[i - 1].at);
    }
  });
  it("is carried out alone, in the order in which it was saved", () => {
    for (let i = 1; i < all.length; i++) {
      expect(all[i].asked).toBeGreaterThan(all[i - 1].asked);
      expect(all[i].saved).toBeGreaterThan(all[i - 1].saved);
      expect(all[i].taken).toBeGreaterThan(all[i - 1].done);
    }
    // Never more than two wait, so they have room in front of the catalog.
    for (const { saved } of all)
      expect(
        all.filter((one) => one.saved <= saved && one.taken > saved).length,
      ).toBeLessThan(4);
  });
  it("of an agent goes to a person first, and leaves with their yes", () => {
    for (const request of all) {
      const agent = request.number % 3 === 2;
      const yes = request.shapes.find(([shape]) => shape === "yes");
      expect(Boolean(yes), `request ${request.number}`).toBe(agent);
      if (!agent) continue;
      const [[, from, to]] = woken(request, "seat-0");
      const [[, api]] = woken(request, "api");
      expect(yes![1]).toBeGreaterThan(from);
      expect(yes![1]).toBeLessThan(to);
      expect(api).toBeGreaterThan(yes![1]);
    }
  });
  it("prepares the ground once, and brings only a new image after that", () => {
    for (const request of all)
      expect(woken(request, "terraform")).toHaveLength(
        request.version === 1 ? 1 : 0,
      );
    for (const plot of plots.keys())
      expect(
        all.filter((one) => one.plot === plot).map(({ version }) => version),
      ).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  });
  it("goes on at the last mark when the program was killed, and makes no mark twice", () => {
    const killed = all.filter((one) => woken(one, "crash").length);
    expect(killed.length).toBeGreaterThan(5);
    for (const request of all)
      for (const index of marks.keys())
        expect(woken(request, "mark-" + index)).toHaveLength(1);
    for (const request of killed) {
      const [[, from, to]] = woken(request, "crash");
      expect(placeAt(request, from + 10)).toBeNull();
      expect(placeAt(request, to - 10)).toBeNull();
      const back = request.hidden.find(([gone]) => gone === from)![1];
      const { floor, x, y } = placeAt(request, back)!;
      expect([floor, Math.round(x), Math.round(y)]).toEqual([2, ...marks[2]]);
      const made = marks.map((_, i) => woken(request, "mark-" + i)[0]);
      expect(made.filter(([, at]) => at < from)).toHaveLength(3);
      // The marks from before are still there for whoever takes over.
      for (const [, , gone] of made) expect(gone).toBeGreaterThan(back);
    }
  });
});

describe("the pile", () => {
  it("opens for everybody who stops at its heading, in every window", () => {
    // How high the sheet and the window are, from a phone to a large screen
    for (const [height, room] of [
      [709, 1200],
      [709, 900],
      [709, 768],
      [709, 620],
      [558, 700],
      [640, 1112],
      [374, 844],
      [320, 568],
    ]) {
      const where = `${height} in ${room}`;
      // The heading is at the top of the window, and the sheet begins about 200 below it.
      expect(arrived(200, height, room), where).toBeGreaterThan(0.6);
      expect(arrived(-300, height, room), where).toBe(1);
      expect(arrived(room, height, room), where).toBe(0);
      expect(arrived(room - 60, height, room), where).toBe(0);
    }
  });
  it("is as high as before when one floor gets more room", () => {
    const sum = (gaps: number[]) => gaps.reduce((all, gap) => all + gap, 0);
    const [shut, open] = [gapsAt(0, null), gapsAt(1, null)];
    expect(sum(shut)).toBeLessThan(sum(open) / 5);
    for (const floor of floors.keys()) {
      expect(sum(gapsAt(1, floor))).toBeCloseTo(sum(open));
      expect(gapsAt(0, floor)).toEqual(shut);
      if (floor) expect(gapsAt(1, floor)[floor - 1]).toBeGreaterThan(open[0]);
    }
  });
  it("keeps a floor under the mouse that has chosen it", () => {
    const pile = topsAt(gapsAt(1, null));
    const met = new Set<number>();
    for (let across = -280; across <= 280; across += 10) {
      let last = -1;
      for (let down = 0; down < 700; down += 2) {
        const at = floorAt(pile, across, down);
        if (at === null) continue;
        // From above, one comes from floor to floor and never back.
        expect(at).toBeGreaterThanOrEqual(last);
        expect(at - last).toBeLessThan(2);
        last = at;
        met.add(at);
        expect(
          floorAt(topsAt(gapsAt(1, at)), across, down),
          `floor ${at} at ${across} ${down}`,
        ).toBe(at);
      }
      expect(last).toBe(Math.abs(across) > 270 ? -1 : GROUND);
    }
    expect(met.size).toBe(floors.length);
    // Next to the pile, and above and below it, there is nothing.
    expect(floorAt(pile, 300, 300)).toBeNull();
    expect(floorAt(pile, 0, 20)).toBeNull();
    expect(floorAt(pile, 0, 640)).toBeNull();
  });
  it("leaves room for every light below the floor above it, whichever floor gets more", () => {
    const step = flow();
    const piles = [null, ...floors.keys()].map((at) => topsAt(gapsAt(1, at)));
    let looked = 0;
    for (let now = 0; now < 120_000; now += 90)
      for (const { at, shape } of step(now).lights) {
        // Nothing hides the highest floor. Between two floors it falls in front of them, and the proof climbs outside.
        if (at.floor % 1 || at.floor === 0 || shape === "proof") continue;
        for (const tops of piles) {
          const [across, down] = onSheet(tops, at);
          const edge = (2 * SIZE - Math.abs(across) / WIDE) * DEEP + 8;
          // The paper is 22 high.
          expect(
            down - 22,
            `floor ${at.floor} at ${at.x} ${at.y}`,
          ).toBeGreaterThan(tops[at.floor - 1] + edge);
          looked++;
        }
      }
    expect(looked).toBeGreaterThan(5000);
  });
  it("has a name and one short text for each floor", () => {
    expect(floors).toHaveLength(GROUND + 1);
    for (const { name, text } of floors) {
      expect(name).toMatch(/^[A-Z][a-z ]+$/);
      expect(text.length, name).toBeLessThan(100);
    }
    const page = renderToStaticMarkup(<Layers />);
    for (const { text } of floors) expect(page).toContain(`<p>${text}</p>`);
    expect(page).not.toMatch(/NaN|undefined/);
  });
  it("wakes up only what is there", () => {
    const page = renderToStaticMarkup(<Layers />);
    const there = new Set(
      [...page.matchAll(/data-part="([^"]+)"/g)].map(([, name]) => name),
    );
    const wanted = new Set(
      all.flatMap(({ awake }) => awake.map(([name]) => name)),
    );
    for (const name of wanted)
      if (!name.startsWith("floor-")) expect(there).toContain(name);
    for (const name of there) expect(wanted).toContain(name);
  });
  it("has styles that belong to it only", () => {
    expect(styles.length).toBeGreaterThan(3000);
    for (const [rule] of styles.matchAll(/^\s*(?:\.|:root)[^{;]*(?=\{)/gm))
      for (const selector of rule.split(/,(?![^(]*\))/))
        expect(selector.trim()).toMatch(/^\.home \.plan\b/);
  });
});
