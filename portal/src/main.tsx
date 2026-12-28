import type { ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { configured } from "./auth";
import { anotherDoor, entrance } from "./entry";
import type { Entrance } from "./entry";
import { pageAt } from "./docs/pages";
import { smoothly } from "./motion";
import { titles } from "./titles";
import "@fontsource-variable/archivo/wght.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/ibm-plex-mono/latin-600.css";
import "./style.css";

// Every page has a bundle of its own. A visitor of the home page does not load the portal.
const views: Record<Entrance, (path: string) => Promise<ReactNode>> = {
  home: () => import("./home/Home").then(({ default: Home }) => <Home />),
  login: () => import("./login/Login").then(({ default: Login }) => <Login />),
  demo: () =>
    import("./App").then(({ default: App }) => <App key="demo" demo />),
  app: () =>
    import("./App").then(({ default: App }) => <App key="app" demo={false} />),
  docs: async (path) => {
    const page = pageAt(path);
    const [{ default: Docs }, { guides }] = await Promise.all([
      import("./docs/Docs"),
      import("virtual:guides"),
    ]);
    const text = page && (await guides[page.file]()).default;
    return <Docs key={page?.slug ?? ""} page={page} source={text ?? ""} />;
  },
};
const titleOf = (page: Entrance, path: string) => {
  const guide = page === "docs" && pageAt(path);
  return guide ? `IDP · ${guide.title}` : titles[page];
};
const root = createRoot(document.getElementById("root")!);
let shown: Entrance;
/** The address of the page on the screen. The documentation has many of them behind one door. */
let place = location.pathname;
let turn = 0;

async function show(at: Pick<Location, "pathname" | "search" | "hash">) {
  const { page, address } = entrance(at);
  const view = await views[page](at.pathname);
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
      place = to.pathname;
      document.title = titleOf(page, to.pathname);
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
    if (to) views[entrance(to).page](to.pathname).catch(() => {});
  });
addEventListener("popstate", (event) => {
  const to = new URL(location.href);
  if (
    entrance(to).page === shown &&
    (shown !== "docs" || to.pathname === place)
  )
    return;
  if (!free()) return location.reload();
  go(to, event.state?.y ?? 0).catch(() => location.reload());
});

void show(location).then(({ page, address, view }) => {
  shown = page;
  if (address !== location.pathname + location.search + location.hash)
    history.replaceState(null, "", address);
  document.title = titleOf(page, location.pathname);
  root.render(view);
});
