/** A place on the site: x runs to the lower right, y to the lower left, z up. */
export type Place = [x: number, y: number, z?: number];
/** The sheet that everything is drawn on. */
export const SHEET = { w: 1200, h: 640 };

const rad = Math.PI / 180;
export const round = (value: number) => Math.round(value * 10) / 10;

export type Site = {
  /** The outermost corners. The eye keeps all of them on the sheet, whatever way it takes. */
  outline: Place[];
  /** Units of the sheet for one unit of the site, in the finished view and as a plan. */
  scale: number;
  flat: number;
  /** Where the middle of the drawing lies on the sheet, from above. */
  middle: number;
};

/**
 * Draws a site on a flat sheet. At 0 it is the plan, seen from straight above. At 1 it stands there as an
 * isometric view, in which all three directions have the same scale. Everything between is the way from one
 * to the other, so walls grow out of the plan as the eye comes down.
 */
export function pen(turn: number, site: Site) {
  const mix = (plan: number, view: number) => plan + (view - plan) * turn;
  const around = mix(0, 45) * rad;
  const above = mix(90, Math.asin(Math.sqrt(1 / 3)) / rad) * rad;
  const eye = ([x, y, z = 0]: Place) => {
    const deep = x * Math.sin(around) + y * Math.cos(around);
    return [
      x * Math.cos(around) - y * Math.sin(around),
      deep * Math.sin(above) - z * Math.cos(above),
    ];
  };
  const seen = site.outline.map(eye);
  const centre = [0, 1].map((side) => {
    const all = seen.map((point) => point[side]);
    return (Math.min(...all) + Math.max(...all)) / 2;
  });
  // On the way, the corners come closer to the edge of the sheet than at both ends. It grows late, therefore.
  const scale =
    site.flat + (site.scale * Math.sqrt(1.5) - site.flat) * turn ** 3;
  const middle = mix(297, site.middle);
  const at = (x: number, y: number, z = 0): [number, number] => {
    const [across, down] = eye([x, y, z]);
    return [
      round(SHEET.w / 2 + scale * (across - centre[0])),
      round(middle + scale * (down - centre[1])),
    ];
  };
  return penFrom(at, -around);
}
/** Everything that draws, once somebody has said where a place lies on the sheet. */
export function penFrom(
  at: (x: number, y: number, z?: number) => [number, number],
  /** Round things: where their outline turns from the front to the back. */
  turning: number,
) {
  const line = (...places: Place[]) =>
    "M" + places.map((place) => at(...place).join(" ")).join("L");
  /** Lettering that lies on the floor or hangs on a wall. `right` and `down` say where its lines run. */
  const lettering = ([x, y, z = 0]: Place, right: Place, down: Place) => {
    const [ox, oy] = at(x, y, z);
    const way = ([dx, dy, dz = 0]: Place) => {
      const [ex, ey] = at(x + dx * 100, y + dy * 100, z + dz * 100);
      return [(ex - ox) / 100, (ey - oy) / 100];
    };
    return `matrix(${[...way(right), ...way(down), ox, oy].join(" ")})`;
  };
  return { at, line, lettering, turning };
}
export type Pen = ReturnType<typeof penFrom>;
