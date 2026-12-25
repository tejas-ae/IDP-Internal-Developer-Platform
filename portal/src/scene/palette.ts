import type { Status } from "../domain";

export type Theme = "dark" | "light";
export type Palette = {
  /** The edge of the backdrop is exactly the page background. */
  edge: string;
  glow: string;
  metal: string;
  dark: string;
  glass: string;
  glassTint: string;
  film: string;
  outline: string;
  outlineStrength: number;
  fibre: string;
  status: Record<Status, string>;
  dimmest: number;
  /** Lights bloom on the dark stage. On the light stage they are plain color. */
  glowing: boolean;
};
export const palettes: Record<Theme, Palette> = {
  dark: {
    edge: "#08090c",
    glow: "#161a24",
    metal: "#dfe4ee",
    dark: "#232936",
    glass: "#ffffff",
    glassTint: "#c3cfff",
    film: "#a9b8ff",
    outline: "#93a5d8",
    outlineStrength: 0.55,
    fibre: "#39415a",
    status: {
      complete: "#4ce0a4",
      active: "#5f7dff",
      waiting: "#8d97ac",
      failed: "#ff5c5c",
      unknown: "#7c8492",
    },
    dimmest: 0.12,
    glowing: true,
  },
  light: {
    edge: "#e8eaee",
    glow: "#fbfcfd",
    metal: "#e9edf4",
    dark: "#3a4152",
    glass: "#ffffff",
    glassTint: "#b9c5ff",
    film: "#8fa2ff",
    outline: "#27304a",
    outlineStrength: 0.42,
    fibre: "#b3bac8",
    status: {
      complete: "#0c9b61",
      active: "#2a3fff",
      waiting: "#a9b1c0",
      failed: "#e0303f",
      unknown: "#7f8797",
    },
    dimmest: 0.55,
    glowing: false,
  },
};
