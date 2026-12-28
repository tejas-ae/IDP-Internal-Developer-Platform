import { addressOf, docsPath, pageAt } from "./docs/pages";
import { parseViewLink } from "./navigationModel";

/** Every entrance has an address of its own, so a link says where it leads. */
export const demoPath = "/demo/";
export const loginPath = "/login/";
/** The portal of the people who are signed in. */
export const portalPath = "/app/";

export type Entrance = "home" | "demo" | "login" | "app" | "docs";
const paths = { demo: demoPath, login: loginPath, app: portalPath };
/** Where a link leads, if it leads to another door of this site. The browser takes care of everything else. */
export function anotherDoor(
  href: string,
  here: Pick<Location, "origin" | "pathname">,
): URL | null {
  const to = new URL(href, here.origin + here.pathname);
  return to.origin === here.origin &&
    to.pathname !== here.pathname &&
    (["/", demoPath, loginPath].includes(to.pathname) ||
      (to.pathname + "/").startsWith(docsPath))
    ? to
    : null;
}
/** The examples of the demo have these IDs. No real service gets one. */
const example = /^00000000-0000-4000-8000-0{11}[1-7]$/;

/**
 * Which page an address opens, and the address it should have.
 *
 * Links from before the entrances existed, and the answer of the identity server, still arrive at the root.
 * They are handed on with everything they carry.
 */
export function entrance({
  pathname,
  search,
  hash,
}: Pick<Location, "pathname" | "search" | "hash">): {
  page: Entrance;
  address: string;
} {
  const at = (page: Exclude<Entrance, "home" | "docs">) => ({
    page,
    address: paths[page] + search + hash,
  });
  const query = new URLSearchParams(search);
  if (query.has("state") && (query.has("code") || query.has("error")))
    return at("app");
  // A link to a view says itself whether it belongs to the demo.
  const link = parseViewLink(hash);
  if (link.kind === "view")
    return at(link.value.mode === "demo" ? "demo" : "app");
  if (link.kind === "legacy" && example.test(link.service)) return at("demo");
  for (const page of ["demo", "login", "app"] as const)
    if ((pathname + "/").startsWith(paths[page])) return at(page);
  if ((pathname + "/").startsWith(docsPath)) {
    const page = pageAt(pathname);
    return {
      page: "docs",
      address: (page ? addressOf(page) : docsPath) + search + hash,
    };
  }
  if (link.kind === "legacy") return at("app");
  // What looks like a link to a view but is none is explained in the portal. Everything else is a place on this page.
  if (link.kind === "invalid" && hash.includes("="))
    return at(
      new URLSearchParams(hash.slice(1)).get("mode") === "demo"
        ? "demo"
        : "app",
    );
  return { page: "home", address: pathname + search + hash };
}
