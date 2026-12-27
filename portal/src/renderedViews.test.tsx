import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import App from "./App";
import { DemoBrowser } from "./demo/DemoBrowser";
import { PlanDialog } from "./demo/PlanDialog";
import { runsOf } from "./demo/run";
import { demoServices, demoOperations } from "./fixtures";
import { create, newWorld } from "./demo/world";
import type { World } from "./demo/world";
import Login, { Closed } from "./login/Login";
import { OperationHistory } from "./OperationHistory";
import { viewLinkHash } from "./navigationModel";
import { isPublic, repository } from "./repository";
import type { ViewLink } from "./navigationModel";
import {
  demoTemplates,
  readSettings,
  startingDraft,
  templateResources,
} from "./templates";

/** The demo starts anew for every test, always with the same names and IDs. */
const world = newWorld(Date.now());
const idOf = (name: string) => world.services.find((s) => s.name === name)!.id;
const requestOf = (name: string) =>
  world.requests.filter((r) => r.service === idOf(name)).at(-1)!.id;
function page(hash: string, demo = true) {
  vi.stubGlobal("location", {
    hash,
    search: "",
    pathname: demo ? "/demo/" : "/app/",
    origin: "http://127.0.0.1:5173",
  });
  vi.stubGlobal("localStorage", { getItem: () => null });
  return renderToStaticMarkup(<App demo={demo} />);
}
const render = (view: Partial<ViewLink>) =>
  page(
    viewLinkHash({
      workspace: "local",
      mode: "demo",
      page: "Overview",
      ...view,
    }),
  );
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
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
    const html = render({ page: "Documentation" });
    const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1]);
    expect(new Set(ids).size).toBe(ids.length);
    expect(html).not.toContain('id="portal-dialog-title"');
  });
  it("does not render a different Journey when a linked service is unavailable", () => {
    const html = render({ service: "ffffffff-ffff-4fff-8fff-ffffffffffff" });
    expect(html).toContain("Linked service unavailable");
    expect(html).not.toContain('class="journey"');
    expect(html).not.toContain("Interactive request journey");
  });
  it("does not fall back to current when the linked request is missing", () => {
    const html = render({
      service: idOf("inventory-api"),
      operation: "ffffffff-ffff-4fff-8fff-ffffffffffff",
      step: "verify",
    });
    expect(html).toContain("Linked request unavailable");
    expect(html).not.toContain("Interactive request journey");
  });
  it("does not render a create-only provisioning step for a release", () => {
    const html = render({
      service: idOf("payments-api"),
      operation: requestOf("payments-api"),
      step: "provision",
    });
    expect(html).toContain("Step unavailable for this request");
    expect(html).not.toContain("Interactive request journey");
  });
  it.each([
    ["inventory-api", 5, "Reconcile workload"],
    ["payments-api", 5, "Verify outcome"],
    ["search-api", 3, "Publish &amp; promote"],
  ])(
    "opens on the current step when the link names none: %s",
    (service, step, title) => {
      const html = render({ service: idOf(service) });
      expect(html).toContain(`<span class="step-number">Step ${step}</span>`);
      expect(html).toContain(`<h2>${title}</h2>`);
    },
  );
  it("starts with the numbers of all services and has a way back to the home page", () => {
    const html = render({ service: idOf("inventory-api") });
    expect(html.indexOf('class="numbers"')).toBeLessThan(html.indexOf("<h1"));
    // The deleted one is not counted.
    expect(html).toMatch(/<strong>5<\/strong><span>Services<\/span>/);
    // Something that needs a person stands out. A zero does not.
    expect(html).toMatch(/class="calls"><strong>1<\/strong><span>Needs/);
    expect(html).toContain('<a class="navigation-item" href="/">Home page</a>');
  });
  it("shows a finished machine with three steps and what its owner can use", () => {
    const html = render({ service: idOf("build-machine") });
    expect(html.split('class="step tap"').length - 1).toBe(3);
    expect(html).toContain('<span class="step-number">Step 3</span>');
    expect(html).toContain("What you can use");
    expect(html).toContain("Private address");
  });
  it("does not open a step that a machine does not have", () =>
    expect(
      render({
        service: idOf("build-machine"),
        operation: requestOf("build-machine"),
        step: "publish",
      }),
    ).toContain("Step unavailable for this request"));
  it.each([
    ["payments-api", true],
    ["build-machine", false],
  ])("offers a release only for a web service: %s", (service, offered) => {
    const html = render({ page: "Services", service: idOf(service) });
    expect(html.includes("Release newest version")).toBe(offered);
    expect(html).toContain("Delete service");
    expect(html).toContain("platform / Virtual machine");
  });
  it.each([
    ["payments-api", "verify", 5],
    ["payments-api", "publish", 3],
    ["notifications", "provision", 2],
    ["notifications", "verify", 3],
  ] as const)(
    "counts only the steps that a request has: %s, %s",
    (service, step, number) =>
      expect(
        render({
          service: idOf(service),
          operation: requestOf(service),
          step,
        }),
      ).toContain(`<span class="step-number">Step ${number}</span>`),
  );
  it("renders the exact supported step and tab, with records that say who made them up", () => {
    const html = render({
      service: idOf("payments-api"),
      operation: requestOf("payments-api"),
      step: "verify",
      tab: "Evidence",
    });
    expect(html).toContain('<span class="step-number">Step 5</span>');
    expect(html).toMatch(/<h1[^>]*>payments-api<\/h1>/);
    expect(html).toMatch(/aria-selected="true"[^>]*>Evidence<\/button>/);
    expect(html).toContain('id="step-tab-evidence"');
    expect(html).toContain('aria-controls="step-detail-panel"');
    expect(html).toContain(
      'role="tabpanel" aria-labelledby="step-tab-evidence" tabindex="0"',
    );
    expect(html).toContain("The demo made these records up.");
    expect(html).toContain("Recorded image digest");
    const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1]);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("Nobody can mix up the demo and the portal", () => {
  const pages = [
    "Overview",
    "Services",
    "Requests",
    "Activity",
    "Architecture",
    "Documentation",
  ] as const;
  it.each(pages)("the demo says so on every page: %s", (name) => {
    const html = render({ page: name });
    expect(html).toMatch(/<aside class="demo-strip" aria-label="Demo">/);
    expect(html).toContain("Nothing is created on AWS.");
    expect(html).toMatch(/<a href="\/login\/">Sign in<\/a>/);
    // A link into somebody's own browser would lead to nothing.
    expect(html).not.toContain("Copy view link");
  });
  it("shows what is written and what exists while a request is at work", () => {
    const html = render({ service: idOf("inventory-api") });
    expect(html).toContain("Creating the load balancer");
    expect(html).toMatch(/class="making">.*?Load balancer.*?Being created/s);
    expect(html).toMatch(/class="planned">.*?Public address.*?Not there yet/s);
    expect(html).toMatch(/Done in about \d+ seconds/);
  });
  it("does not show an empty portal to somebody who is not signed in", () => {
    for (const hash of [
      "",
      viewLinkHash({ workspace: "aws", mode: "live", page: "Services" }),
    ]) {
      const html = page(hash, false);
      expect(html.replace(/<\/?em>/g, "")).toContain("Open your platform.");
      // Without a platform behind it, the form looks at nothing. No field has a name or a value.
      const fields = html.match(/<input[^>]*>/g)!;
      expect(fields).toHaveLength(2);
      for (const field of fields) expect(field).not.toMatch(/ (name|value)=/);
      expect(html).not.toContain("switched off");
      expect(html).toContain('href="/demo/"');
      for (const portal of ["New service", "journey", "inventory-api"])
        expect(html).not.toContain(portal);
    }
  });
  it("says that the sign-in is closed, why, and where to go instead", () => {
    const html = renderToStaticMarkup(<Closed />);
    expect(html).toMatch(/role="alert".*Sign-in is switched off/s);
    expect(html.includes("repository is currently private")).toBe(!isPublic);
    expect(html.includes(`href="${repository}"`)).toBe(isPublic);
    expect(html).toContain("Nothing you typed was sent or saved.");
    expect(html).toContain('href="/demo/"');
  });
  it("has one button for the sign-in once it is connected, and says why somebody is back", () => {
    vi.stubGlobal("localStorage", { getItem: () => null });
    for (const [name, value] of [
      ["VITE_OIDC_URL", "http://127.0.0.1:58080"],
      ["VITE_OIDC_REALM", "idp"],
      ["VITE_OIDC_CLIENT_ID", "platform-portal"],
    ])
      vi.stubEnv(name, value);
    const html = renderToStaticMarkup(<Login message="It has ended." />);
    expect(html).toContain("Continue to sign-in");
    expect(html).toMatch(/role="alert">It has ended\.</);
    expect(html).not.toContain("<input");
    expect(html).not.toContain("switched off");
    const arriving = renderToStaticMarkup(<Login arriving />);
    expect(arriving).toMatch(/disabled="">Signing you in…/);
  });
});

describe("The dialogs of the demo", () => {
  const add = (template: string) => {
    const kind = demoTemplates.find((t) => t.name === template)!;
    // Every field has something to start with, so a visitor only has to press "Continue".
    const settings = readSettings(kind, startingDraft(kind))!;
    expect(settings, template).not.toBeNull();
    const next: World = create(world, Date.now(), {
      name: "mine",
      team: "platform",
      template,
      settings,
    });
    return {
      next,
      kind,
      run: runsOf(next).find((r) => r.service.name === "mine")!,
    };
  };
  it.each(
    demoTemplates.filter((t) => t.delivery === "terraform").map((t) => t.name),
  )("let the operator read the whole plan with its settings: %s", (name) => {
    const { run, kind } = add(name);
    const html = renderToStaticMarkup(
      <PlanDialog
        run={run}
        template={kind}
        onApprove={() => {}}
        onRefuse={() => {}}
        onClose={() => {}}
      />,
    );
    const resources = templateResources(name);
    expect(resources.length).toBe(kind.creates);
    for (const address of resources) expect(html).toContain(address);
    for (const field of kind.inputs) expect(html).toContain(field.label);
    expect(html).toContain("Approve this plan");
  });
  it("show the answer of a service only while it is online", () => {
    const { next, run } = add("own-app");
    const look = (at: number, name = "mine") =>
      renderToStaticMarkup(
        <DemoBrowser
          played={{
            world: next,
            runs: runsOf(next),
            now: at,
            logOf: () => [],
          }}
          service={next.services.find((s) => s.name === name)!}
          onClose={() => {}}
        />,
      );
    expect(look(Date.now())).toContain("Nobody answers at this address.");
    // The demo cannot know what the app of somebody else would say.
    expect(look(run.end!)).toContain("does not open or run the code of");
    expect(look(Date.now(), "payments-api")).toContain(
      "&quot;generation&quot;: 2",
    );
  });
});
