import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import App from "./App";
import { ArchitectureExplorer } from "./ArchitectureExplorer";
import { demoOperations, demoServices } from "./fixtures";
import Home from "./home/Home";
import Login from "./login/Login";
import { portalPages, viewLinkHash } from "./navigationModel";
import type { ViewLink } from "./navigationModel";
import { isPublic, repository, sourceFor } from "./repository";

function visit(pathname: string, view?: Partial<ViewLink>) {
  const hash = view
    ? viewLinkHash({
        workspace: "local",
        mode: "demo",
        page: "Overview",
        ...view,
      })
    : "";
  vi.stubGlobal("location", { hash, search: "", pathname, origin: "" });
  vi.stubGlobal("localStorage", { getItem: () => null });
  return renderToStaticMarkup(
    pathname === "/" ? (
      <Home />
    ) : pathname === "/login/" ? (
      <Login />
    ) : (
      <App demo />
    ),
  );
}
afterEach(() => vi.unstubAllGlobals());

// All of this holds before and after the repository becomes public.
describe("The way into the repository", () => {
  it("is shown to a visitor only if the visitor can open it", () => {
    for (const html of [
      visit("/"),
      visit("/login/"),
      ...portalPages.map((page) => visit("/demo/", { page })),
    ])
      expect(html.includes(repository)).toBe(isPublic);
    expect(visit("/").includes("git clone")).toBe(isPublic);
  });
  it("takes the page with the guides along", () => {
    const html = visit("/demo/", { page: "Documentation" });
    expect(html.includes(">Docs</button>")).toBe(isPublic);
    // An old link to that page does not end on an empty one.
    expect(html).toMatch(/aria-current="page">(Overview|Docs)<\/button>/);
  });
  it("is always open for the team behind the sign-in", () => {
    expect(sourceFor(true)).toBe(repository);
    const html = renderToStaticMarkup(
      <ArchitectureExplorer
        services={demoServices}
        service={demoServices[0]}
        operation={demoOperations[0]}
        evidence={null}
        history={null}
        demo={false}
        onService={() => {}}
        onHistory={() => {}}
        onEvidence={() => {}}
        onTimeline={() => {}}
      />,
    );
    expect(html).toContain(`href="${repository}/blob/main/docs/`);
  });
});
