import type { ReactNode } from "react";
import type { Place, Site } from "./axo";
import type { Kit } from "./kit";

/** What travels along a way: a request, a request with a yes on it, a result, or something built. */
export type Load = "paper" | "yes" | "proof" | "box";
export type Step = {
  title: string;
  text: string;
  /** What is typed or answered at this point, in its own words. */
  says?: string;
  /** Where the eye rests on a small screen. */
  look: Place;
  /** The way of the load during this step. With one place, it lies there. */
  track?: Place[];
  load?: Load;
  /** The load becomes a part of what stands at the end of its way. */
  vanishes?: boolean;
  /** Seconds before it sets out. */
  waits?: number;
};
/** The name of a place, on a pole in front of or behind it. Its number is the one of the step. */
export type Station = {
  at: Place;
  /** Where the name stands on the sheet, from above. */
  to: number;
  name: string;
  note: string;
  right?: boolean;
};
/** Something that cannot happen: the way somebody would try, and the place that stops them. */
export type Refusal = {
  mark: string;
  what: string;
  answer: string;
  says?: string;
  way: Place[];
  tag: Place;
};
export type Scene = {
  no: string;
  /** In the title block, in capitals. */
  title: string;
  /** In the bar above the drawing. */
  name: string;
  /** What the drawing shows, for everybody who does not see it. */
  summary: string;
  site: Site;
  steps: Step[];
  /** One for each step, in the same order. */
  stations: (Station | null)[];
  refusals?: { title: string; hint: string; all: Refusal[] };
  draw: (kit: Kit) => ReactNode;
};
