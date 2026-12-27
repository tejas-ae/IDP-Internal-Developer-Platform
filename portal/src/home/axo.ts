/** A place in the building: x runs to the lower right, y to the lower left, z up. */
export type Place = [x: number, y: number, z?: number];

const rad = Math.PI / 180;
const round = (value: number) => Math.round(value * 10) / 10;

/**
 * Draws a building on a flat sheet. At 0 it is the floor plan, seen from straight above. At 1 it stands there
 * as an isometric view, in which all three directions have the same scale. Everything between is the way from
 * one to the other, so walls grow out of the plan as the eye comes down.
 */
export function pen(turn: number) {
  const mix = (plan: number, view: number) => plan + (view - plan) * turn;
  const around = mix(0, 45) * rad;
  const above = mix(90, Math.asin(Math.sqrt(1 / 3)) / rad) * rad;
  // On the way, the corners come closer to the edge of the sheet than at both ends. It grows late, therefore.
  const scale = 0.78 + (Math.sqrt(1.5) - 0.78) * turn ** 3;
  const middle = [600, 300 + 102 * (1 - (1 - turn) ** 1.5)];
  const at = (x: number, y: number, z = 0): [number, number] => {
    const [u, v] = [x - 300, y - 300];
    const across = u * Math.cos(around) - v * Math.sin(around);
    const deep = u * Math.sin(around) + v * Math.cos(around);
    return [
      round(middle[0] + scale * across),
      round(middle[1] + scale * (deep * Math.sin(above) - z * Math.cos(above))),
    ];
  };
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
  return { at, line, lettering };
}
export type Pen = ReturnType<typeof pen>;
