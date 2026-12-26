import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { DeleteDialog } from "./DeleteDialog";
import { demoOperations, demoServices } from "./demo";
import type { Operation } from "./domain";
import { isDeletable } from "./domain";
import { ServiceGrid } from "./ServiceGrid";
import { bundledTemplates } from "./templates";

const [inventory, payments] = demoServices;
const operation = (index: number, change: Partial<Operation>): Operation => ({
  ...demoOperations[index],
  ...change,
});
function grid(operations: Operation[], mayDelete = true) {
  return renderToStaticMarkup(
    <ServiceGrid
      services={[inventory, payments]}
      operations={operations}
      recorded={false}
      demo={false}
      connected
      mayCreate
      error=""
      templates={bundledTemplates}
      statesFor={() => []}
      mayDelete={(_, o) => mayDelete && isDeletable(o)}
      onOpen={() => {}}
      onNew={() => {}}
      onDelete={() => {}}
      onConnect={() => {}}
      paging={null}
    />,
  );
}

describe("Deleting a service", () => {
  it("is offered on a card only when the catalog would accept it", () => {
    const ready = operation(0, { state: "succeeded" });
    const busy = operation(1, { state: "running" });
    const html = grid([ready, busy]);
    expect(html).toContain(`aria-label="Delete ${inventory.name}"`);
    expect(html).not.toContain(`aria-label="Delete ${payments.name}"`);
    expect(grid([ready, busy], false)).not.toContain('aria-label="Delete');
  });
  it("takes a deleted service off the page and says so", () => {
    const html = grid([
      operation(0, { kind: "delete", state: "succeeded" }),
      operation(1, { state: "succeeded" }),
    ]);
    expect(html).not.toContain(`<strong>${inventory.name}</strong>`);
    expect(html).toContain(`<strong>${payments.name}</strong>`);
    expect(html).toContain("1 deleted service.");
    // One that is still at work stays visible.
    const working = operation(0, { kind: "delete", state: "running" });
    expect(grid([working])).toContain(`<strong>${inventory.name}</strong>`);
  });
  it("names the service, what goes and what stays, and waits for the name", () => {
    const html = renderToStaticMarkup(
      <DeleteDialog
        service={inventory}
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onDelete={() => {}}
      />,
    );
    expect(html).toContain(`Delete ${inventory.name}?`);
    expect(html).toContain("cannot be undone");
    expect(html).toContain("starts by itself");
    expect(html).toMatch(/Goes.*load balancer.*Stays.*history/s);
    expect(html).toMatch(/class="danger solid" disabled=""/);
  });
  it("lets a kind that only needs Terraform say what happens to its data", () => {
    const machine = demoServices.find((s) => s.template === "virtual-machine")!;
    const html = renderToStaticMarkup(
      <DeleteDialog
        service={machine}
        template={bundledTemplates.find((t) => t.name === machine.template)}
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onDelete={() => {}}
      />,
    );
    expect(html).toContain("The disk is removed with the machine.");
    expect(html).not.toContain("load balancer");
    expect(html).toContain("until an operator starts it");
    expect(html).not.toContain("by itself");
  });
});
