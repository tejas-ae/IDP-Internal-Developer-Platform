import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { demoServices } from "./demo";
import { RequestDialog } from "./RequestDialog";
import type { RequestKind } from "./RequestDialog";
import { bundledTemplates, webService } from "./templates";
import type { Template } from "./templates";

function render(
  kind: RequestKind,
  values: Partial<Parameters<typeof RequestDialog>[0]> = {},
) {
  return renderToStaticMarkup(
    <RequestDialog
      kind={kind}
      demo={false}
      service={demoServices[4]}
      templates={bundledTemplates}
      teams={["platform"]}
      pending={null}
      busy={false}
      error=""
      maySubmit={() => true}
      onClose={() => {}}
      onSubmit={() => {}}
      {...values}
    />,
  );
}
const choices = (html: string) =>
  html.split('class="template-choice"').length - 1;

describe("Request dialog", () => {
  it("lists every kind of service with its cost before anything is filled in", () => {
    const html = render("new");
    expect(choices(html)).toBe(bundledTemplates.length);
    for (const template of bundledTemplates) {
      expect(html).toContain(template.title);
      expect(html).toContain(template.cost);
    }
  });
  it("offers only the web service when the API has no list", () => {
    const html = render("new", { templates: webService });
    expect(choices(html)).toBe(1);
    expect(html).toContain("Python web service");
  });
  it("shows a new kind without a change in the portal", () => {
    const search: Template = {
      ...bundledTemplates[1],
      name: "search-index",
      title: "Search index",
    };
    expect(render("new", { templates: [search] })).toContain("Search index");
  });
  it("says what a removal does to the data and waits for the name", () => {
    const html = render("delete");
    expect(html).toContain("The disk is removed with the machine.");
    expect(html).toMatch(/class="danger" disabled=""/);
    expect(render("delete", { service: demoServices[0] })).not.toContain(
      "disk",
    );
  });
  it("only repeats a saved request and offers no new choices", () => {
    const pending = {
      owner: "issuer/realm/user",
      key: "same-request-identity",
      label: "reports",
      method: "POST",
      path: "/v1/services",
    };
    const html = render("new", { pending });
    expect(html).toContain("Retry exact request");
    expect(html).toContain(pending.key);
    expect(choices(html)).toBe(0);
    expect(render("new", { pending, maySubmit: () => false })).toMatch(
      /class="primary" disabled=""/,
    );
  });
});
