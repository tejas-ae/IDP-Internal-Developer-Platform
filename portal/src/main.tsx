import type { ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { configured } from "./auth";
import { connectDoors } from "./doors";
import { anotherDoor, entrance } from "./entry";
import type { Entrance } from "./entry";
import { smoothly } from "./motion";
import { titles } from "./titles";
import "@fontsource-variable/geist/wght.css";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/newsreader/opsz.css";
import "@fontsource-variable/newsreader/opsz-italic.css";
import "./style.css";

// Every page has a bundle of its own. A visitor of the home page does not load the portal.
const views: Record<Entrance, () => Promise<ReactNode>> = {
  home: () => import("./home/Home").then(({ default: Home }) => <Home />),
  login: () => import("./login/Login").then(({ default: Login }) => <Login />),
  demo: () =>
    import("./App").then(({ default: App }) => <App key="demo" demo />),
  app: () =>
    import("./App").then(({ default: App }) => <App key="app" demo={false} />),
};
const root = createRoot(document.getElementById("root")!);
let shown: Entrance;
let turn = 0;

async function show(at: Pick<Location, "pathname" | "search" | "hash">) {
  const { page, address } = entrance(at);
  const view = await views[page]();
  return { page, address, view };
}

/** From one door to the next without a new page in between. `y` is where somebody was who goes back. */
async function go(to: URL, y?: number) {
  const mine = ++turn;
  const { page, address, view } = await show(to);
  // Somebody has already gone somewhere else.
  if (mine !== turn) return;
  if (y === undefined) {
    history.replaceState({ ...history.state, y: scrollY }, "");
    history.pushState(null, "", address);
  }
  smoothly(
    "door",
    () => {
      shown = page;
      document.title = titles[page];
      root.render(view);
    },
    () => {
      const place =
        y === undefined && document.getElementById(to.hash.slice(1));
      if (place) place.scrollIntoView({ behavior: "instant" });
      else if (y) scrollTo({ top: y, behavior: "instant" });
      // Whoever listens to the page or uses the keyboard begins at its title.
      const title = document.querySelector<HTMLElement>("h1");
      if (title) title.tabIndex = -1;
      title?.focus({ preventScroll: true });
    },
  );
}
const load = (to: string | URL) => location.assign(to);
/** A portal with a session is left the usual way. Its session must not stay behind. */
const free = () => shown !== "app" || !configured();
const doorAt = (event: Event) => {
  const link =
    event.target instanceof Element
      ? event.target.closest<HTMLAnchorElement>("a[href]")
      : null;
  return link && !link.target && free()
    ? anotherDoor(link.href, location)
    : null;
};

connectDoors((address) => {
  const to = free() ? anotherDoor(address, location) : null;
  if (to) go(to).catch(() => load(to));
  else load(address);
});
addEventListener("click", (event) => {
  if (
    event.defaultPrevented ||
    event.button ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  )
    return;
  const to = doorAt(event);
  if (!to) return;
  event.preventDefault();
  go(to).catch(() => load(to));
});
// What somebody points at is probably what they want next.
for (const sign of ["pointerover", "focusin"])
  addEventListener(sign, (event) => {
    const to = doorAt(event);
    if (to) views[entrance(to).page]().catch(() => {});
  });
addEventListener("popstate", (event) => {
  const to = new URL(location.href);
  if (entrance(to).page === shown) return;
  if (!free()) return location.reload();
  go(to, event.state?.y ?? 0).catch(() => location.reload());
});

void show(location).then(({ page, address, view }) => {
  shown = page;
  if (address !== location.pathname + location.search + location.hash)
    history.replaceState(null, "", address);
  document.title = titles[page];
  root.render(view);
});
