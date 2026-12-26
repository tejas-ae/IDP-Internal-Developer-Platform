import { parseViewLink } from "./navigationModel";

/** The portal lives here. The root shows the home page. */
export const portalPath = "/app/";
/** Places on the home page that a link may name. */
export const homeSections = [
  "architecture",
  "drawings",
  "how-it-works",
  "recovery",
  "trust",
  "removal",
  "ownership",
  "try-it",
] as const;

/**
 * The address inside the portal, or null for the home page.
 *
 * Links from before the home page existed, and the answer of the sign-in page, still arrive at the
 * root. They belong to the portal and keep everything they carry.
 */
export function portalAddress({
  pathname,
  search,
  hash,
}: Pick<Location, "pathname" | "search" | "hash">): string | null {
  if (pathname.startsWith(portalPath)) return pathname + search + hash;
  const query = new URLSearchParams(search);
  const returning =
    query.has("state") && (query.has("code") || query.has("error"));
  const named = (homeSections as readonly string[]).includes(hash.slice(1));
  const linked = !named && parseViewLink(hash).kind !== "none";
  return returning || linked ? portalPath + search + hash : null;
}
