import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import App from "./App";
import { OperationHistory } from "./OperationHistory";
import { demoOperations, demoServices } from "./demo";
import { viewLinkHash } from "./navigationModel";
import type { ViewLink } from "./navigationModel";

function render(view: ViewLink) {
  vi.stubGlobal("location", {
    hash: viewLinkHash(view),
    search: "",
    pathname: "/",
    origin: "http://127.0.0.1:5173",
  });
  vi.stubGlobal("localStorage", { getItem: () => null });
  return renderToStaticMarkup(<App />);
}
afterEach(() => vi.unstubAllGlobals());
describe("Rendered view boundaries and document identity", () => {
  it.each([true, false])(
    "labels retained versus withdrawn history accurately: %s",
    (retained) => {
      const html = renderToStaticMarkup(
        <OperationHistory
          services={demoServices}
          service={demoServices[0]}
          page={
            retained
              ? {
                  service_id: demoServices[0].id,
                  items: [demoOperations[0]],
                  next_before_generation: null,
                  observed_at: "2026-10-22T00:00:00Z",
                  coverage: "operation_snapshots",
                }
              : null
          }
          loading={false}
          error="Simulated read failure"
          onService={() => {}}
          onSelect={() => {}}
          onRefresh={() => {}}
          onOlder={() => {}}
        />,
      );
      expect(html.includes("Last loaded records are retained.")).toBe(retained);
      expect(html.includes("No history is displayed.")).toBe(!retained);
    },
  );
  it("gives documentation cards unique document IDs without borrowing the dialog title", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Documentation",
    });
    const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1]);
    expect(new Set(ids).size).toBe(ids.length);
    expect(html).not.toContain('id="portal-dialog-title"');
  });
  it("does not render a different Journey when a linked service is unavailable", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      service: "ffffffff-ffff-4fff-8fff-ffffffffffff",
    });
    expect(html).toContain("Linked service unavailable");
    expect(html).not.toContain('class="journey"');
    expect(html).not.toContain("Interactive request journey");
  });
  it("does not fall back to current when the linked request is missing", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      service: demoServices[0].id,
      operation: "ffffffff-ffff-4fff-8fff-ffffffffffff",
      step: "verify",
    });
    expect(html).toContain("Linked request unavailable");
    expect(html).not.toContain("Interactive request journey");
  });
  it("does not render a create-only provisioning step for a release", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      service: demoServices[1].id,
      operation: demoOperations[1].id,
      step: "provision",
    });
    expect(html).toContain("Step unavailable for this request");
    expect(html).not.toContain("Interactive request journey");
  });
  it.each([
    [0, 3, "Provision infrastructure"],
    [1, 1, "Request accepted"],
    [3, 6, "Verify outcome"],
  ])(
    "opens on the current step when the link names none: service %i",
    (service, step, title) => {
      const html = render({
        workspace: "local",
        mode: "demo",
        page: "Overview",
        service: demoServices[service].id,
      });
      expect(html).toContain(`<span class="step-number">Step ${step}</span>`);
      expect(html).toContain(`<h2>${title}</h2>`);
    },
  );
  it("starts with the numbers of all services and has a way back to the home page", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      service: demoServices[0].id,
    });
    expect(html.indexOf('class="numbers"')).toBeLessThan(html.indexOf("<h1"));
    expect(html).toMatch(/<strong>5<\/strong><span>Services<\/span>/);
    // Something that needs a person stands out. A zero does not.
    expect(html).toMatch(/class="calls"><strong>1<\/strong><span>Needs/);
    expect(html).toContain('<a class="navigation-item" href="/">Home page</a>');
  });
  it("shows a finished machine with three steps and what its owner can use", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      service: demoServices[4].id,
    });
    expect(html.split('class="step tap"').length - 1).toBe(3);
    expect(html).toContain('<span class="step-number">Step 3</span>');
    expect(html).toContain("What you can use");
    expect(html).toContain("Private address");
  });
  it("does not open a step that a machine does not have", () =>
    expect(
      render({
        workspace: "local",
        mode: "demo",
        page: "Overview",
        service: demoServices[4].id,
        operation: demoOperations[4].id,
        step: "publish",
      }),
    ).toContain("Step unavailable for this request"));
  it.each([
    [0, true],
    [4, false],
  ])(
    "offers a release only for a web service: service %i",
    (index, offered) => {
      const html = render({
        workspace: "local",
        mode: "demo",
        page: "Services",
        service: demoServices[index].id,
      });
      expect(html.includes("Release newest version")).toBe(offered);
      expect(html).toContain("Delete service");
      expect(html).toContain("platform / Virtual machine");
    },
  );
  it.each([
    [1, "verify", 5],
    [1, "publish", 3],
    [2, "provision", 2],
    [2, "verify", 3],
  ] as const)(
    "counts only the steps that a request has: service %i, %s",
    (service, step, number) =>
      expect(
        render({
          workspace: "local",
          mode: "demo",
          page: "Overview",
          service: demoServices[service].id,
          operation: demoOperations[service].id,
          step,
        }),
      ).toContain(`<span class="step-number">Step ${number}</span>`),
  );
  it("renders the exact supported demo step/tab with its illustrative context", () => {
    const html = render({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      service: demoServices[0].id,
      operation: demoOperations[0].id,
      step: "verify",
      tab: "Evidence",
    });
    expect(html).toContain("Demo workspace.");
    expect(html).toContain('<span class="step-number">Step 6</span>');
    expect(html).toMatch(/<h1[^>]*>inventory-api<\/h1>/);
    expect(html).toMatch(/aria-selected="true"[^>]*>Evidence<\/button>/);
    expect(html).toContain('id="step-tab-evidence"');
    expect(html).toContain('aria-controls="step-detail-panel"');
    expect(html).toContain(
      'role="tabpanel" aria-labelledby="step-tab-evidence" tabindex="0"',
    );
    const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1]);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
