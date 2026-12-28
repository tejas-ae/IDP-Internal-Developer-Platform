/** Every floor is a square sheet of this size. The lights run along its two front edges. */
export const SIZE = 250;
/** Six floors, counted from above. The last one is the ground. */
export const GROUND = 5;

type Spot = readonly [x: number, y: number];
const right: Spot = [226, 24];
const front: Spot = [226, 226];
const left: Spot = [24, 226];

/** The three places from where somebody asks. */
export const seats: Spot[] = [
  [38, 176],
  [118, 176],
  [198, 176],
];
/** Whoever is not carried out yet waits here, in front of the catalog. */
const queue: Spot[] = [
  [92, 226],
  [128, 226],
  [164, 226],
];
/** The marks that the workflow leaves, one for each step. */
export const marks: Spot[] = [
  [84, 226],
  [122, 226],
  [160, 226],
  [226, 160],
  [226, 122],
  [226, 84],
];
/** The plots on the ground, each with the spot in front of its house. */
export const plots: Spot[] = [
  [226, 58],
  [128, 226],
  [226, 138],
  [52, 226],
];
/** Where the separate check stands: outside of the platform, with a stair of its own. */
export const lookout: Spot = [92, 302];
const stair: Spot = [20, 302];

/** What the coding agent on the last seat asks for needs the yes of the person in front of the portal. */
const PERSON = 0;
const AGENT = 2;
/** On its way down, a request turns into an image. What comes back up is the proof. */
export type Shape = "paper" | "yes" | "box" | "proof";
type Point = { at: number; floor: number; x: number; y: number };
type Span = [from: number, to: number];
export type Request = {
  number: number;
  plot: number;
  /** The first one builds the house, the next ones bring a new version. */
  version: number;
  way: Point[];
  /** What it wakes up, and how long that stays awake. */
  awake: [part: string, ...Span][];
  /** Nobody sees it while it is inside of something, or while the program is gone. */
  hidden: Span[];
  shapes: [shape: Shape, from: number][];
  asked: number;
  saved: number;
  taken: number;
  built: number;
  done: number;
  gone: number;
};

/** Units of a floor in a millisecond, and how long a light needs from one floor to the next. */
const SPEED = 0.27;
const FALL = 420;
const CLIMB = 290;

/**
 * One request after the other, as the platform works: any number may ask and wait, but only one is carried out.
 * The next one is taken when the proof of the one before is in the catalog.
 */
export function* requests(): Generator<Request, never> {
  const earlier: Request[] = [];
  for (let number = 0; ; number++) {
    const [last, second] = earlier;
    const plot = number % plots.length;
    const version = Math.floor(number / plots.length) + 1;
    const asked = last
      ? Math.max(last.asked + 3200, (second?.taken ?? 0) + 1500)
      : 0;
    const way: Point[] = [];
    const awake: Request["awake"] = [];
    const hidden: Span[] = [];
    const shapes: Request["shapes"] = [["paper", asked]];
    let now = asked;
    const who = number % seats.length;
    const seat = seats[who];
    let here = { floor: 0, x: seat[0], y: seat[1] };
    const put = () => way.push({ at: now, ...here });
    const pause = (time: number) => {
      now += time;
      put();
    };
    const go = ([x, y]: Spot) => {
      const far = Math.hypot(x - here.x, y - here.y);
      here = { ...here, x, y };
      pause(far / SPEED);
    };
    const wake = (part: string, time: number, longer = 700) => {
      awake.push([part, now - 200, now + time + longer]);
      if (time) pause(time);
    };
    const on = (floor: number, walk: () => void) => {
      const from = now;
      walk();
      awake.push(["floor-" + floor, from, now]);
    };
    const fall = () => {
      here = { ...here, floor: here.floor + 1 };
      pause(FALL);
    };

    put();
    on(0, () => {
      wake("seat-" + who, 500);
      go([seat[0], 226]);
      if (who === AGENT) {
        go([seats[PERSON][0], 226]);
        wake("seat-" + PERSON, 800);
        shapes.push(["yes", now - 300]);
      }
      go(front);
      go([226, 74]);
      wake("api", 0, 260);
      go(right);
    });
    fall();
    let place = 0;
    on(1, () => {
      go([226, 142]);
      wake("gate", 420, 500);
      go(front);
      const waiting = [last, second].filter((one) => one?.taken > now + 600);
      place = waiting.length;
      go(queue[place]);
      wake("catalog", 0, 1100);
    });
    const saved = now;
    for (const one of [second, last])
      if (one?.taken > saved && place > 0) {
        now = Math.max(now, one.taken + 160);
        put();
        go(queue[--place]);
      }
    now = Math.max(now + 380, last ? last.done + 420 : 0);
    put();
    const taken = now;
    on(1, () => go(left));
    fall();
    on(2, () => {
      const from = now;
      marks.forEach((mark, index) => {
        if (index === 3) {
          go(front);
          if (number % 3 === 1) {
            // The program is killed. A new one reads the marks and goes on at the last one.
            awake.push(["program", from, now], ["crash", now, now + 1500]);
            hidden.push([now, now + 1700]);
            now += 1700;
            here = { ...here, x: marks[2][0], y: marks[2][1] };
            put();
            go(front);
          }
        }
        go(mark);
        awake.push(["mark-" + index, now - 80, 0]);
      });
      go(right);
      awake.push(["program", now - 1600, now + 200]);
      // The marks stay until the last one is made, so that a new program could read them.
      for (const one of awake)
        if (one[0].startsWith("mark-")) one[2] = now + 1300;
    });
    fall();
    on(3, () => {
      go([226, 98]);
      // The ground is prepared once. A new version only brings another image.
      if (version === 1) wake("terraform", 620);
      go(front);
      go([116, 226]);
      wake("build", 760);
      shapes.push(["box", now - 300]);
      go(left);
    });
    fall();
    on(4, () => {
      go([84, 226]);
      wake("branch", 420);
      go(front);
      go([226, 126]);
      wake("argo", 420);
      go(right);
    });
    fall();
    const spot = plots[plot];
    const from = now;
    if (spot[1] === 226) go(front);
    go(spot);
    const built = now;
    // The house stands. Now somebody else has a look at it.
    now += 1700;
    awake.push(["check", built + 700, now + 600]);
    awake.push(["calls-" + plot, built + 700, now + 200]);
    awake.push(["floor-5", from, now]);
    hidden.push([built, now]);
    shapes.push(["proof", now]);
    here = { floor: GROUND, x: lookout[0], y: lookout[1] };
    put();
    go(stair);
    here = { ...here, floor: 1 };
    pause((GROUND - 1) * CLIMB);
    on(1, () => go([62, 200]));
    awake.push(["catalog", now - 200, now + 1200]);
    const request: Request = {
      number,
      plot,
      version,
      way,
      awake,
      hidden,
      shapes,
      asked,
      saved,
      taken,
      built,
      done: now,
      gone: now + 1300,
    };
    earlier.unshift(request);
    earlier.length = Math.min(earlier.length, 2);
    yield request;
  }
}

/** Where a request is at this moment, or nothing while nobody can see it. */
export function placeAt({ way, hidden }: Request, now: number) {
  if (hidden.some(([from, to]) => now >= from && now < to)) return null;
  const next = way.findIndex(({ at }) => at > now);
  if (next < 1) return null;
  const [a, b] = [way[next - 1], way[next]];
  const part = (now - a.at) / (b.at - a.at);
  // It falls faster and faster. Everywhere else it sets out slowly and arrives slowly.
  const eased = b.floor > a.floor ? part ** 2 : part * part * (3 - 2 * part);
  const between = (from: number, to: number) => from + (to - from) * eased;
  return {
    floor: between(a.floor, b.floor),
    x: between(a.x, b.x),
    y: between(a.y, b.y),
  };
}
export type Spotted = NonNullable<ReturnType<typeof placeAt>>;

export type Moment = {
  lights: { number: number; shape: Shape; at: Spotted; trail: Spotted[] }[];
  awake: Set<string>;
  /** The version that runs on each plot. 0 means that there is nothing yet. */
  versions: number[];
};
/** The whole platform at one moment after the other. The time only goes forward. */
export function flow() {
  const coming = requests();
  let next = coming.next().value;
  let active: Request[] = [];
  const versions = plots.map(() => 0);
  return (now: number): Moment => {
    while (next.asked <= now) {
      active.push(next);
      next = coming.next().value;
    }
    const awake = new Set<string>();
    const lights: Moment["lights"] = [];
    for (const request of active) {
      if (request.built <= now) versions[request.plot] = request.version;
      for (const [part, from, to] of request.awake)
        if (now >= from && now < to) awake.add(part);
      const at = placeAt(request, now);
      if (!at) continue;
      const trail = [at];
      for (let i = 1; i < 18; i++) {
        const before = placeAt(request, now - 28 * i);
        if (!before) break;
        trail.push(before);
      }
      const [[shape]] = request.shapes
        .filter(([, from]) => from <= now)
        .slice(-1);
      lights.push({ number: request.number, shape, at, trail });
    }
    active = active.filter(({ gone }) => gone > now);
    return { lights, awake, versions: [...versions] };
  };
}
