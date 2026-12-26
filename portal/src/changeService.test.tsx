import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { DeleteDialog } from "./DeleteDialog";
import { demoOperations, demoServices } from "./fixtures";
import type { Operation } from "./domain";
import { isChangeable, operationStatus, project } from "./domain";
import { ReleaseDialog } from "./ReleaseDialog";
import { requestSentence } from "./summary";
import { ServiceGrid } from "./ServiceGrid";
import { bundledTemplates, settingText } from "./templates";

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
      mayRelease={(s, o) =>
        mayDelete && s.template === "python-http" && isChangeable(o)
      }
      mayDelete={(_, o) => mayDelete && isChangeable(o)}
      onOpen={() => {}}
      onNew={() => {}}
      onRelease={() => {}}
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

describe("A service that comes from Terraform", () => {
  const deletion = (change: Partial<Operation>) =>
    operation(0, {
      kind: "delete",
      state: "accepted",
      execution_step: "accepted",
      delivery_status: "held",
      ...change,
    });
  const say = (o: Operation, application?: boolean) =>
    requestSentence(o, project(o), [], undefined, application);
  it("says that a full bucket waits, and what to do", () => {
    const waits = deletion({ delivery_error: "STILL_HOLDS_FILES" });
    expect(operationStatus(waits).label).toBe("Waiting to be deleted");
    expect(say(waits, false)).toContain("the bucket still holds files");
    // The same when it had begun before.
    const begun = {
      state: "running",
      execution_step: "reconciliation_required",
    };
    expect(say({ ...waits, ...begun }, false)).toBe(say(waits, false));
    expect(say(deletion({}), false)).toContain("Nobody has started it yet");
  });
  it("does not promise the order of a web service", () => {
    const working = deletion({ state: "running", execution_step: "deleting" });
    expect(say(working, false)).toContain("Terraform removes exactly");
    expect(say(working)).toContain("writers are blocked first");
  });
  it("counts one day as one day", () => {
    const database = bundledTemplates.find(
      (t) => t.name === "postgres-database",
    )!;
    const days = database.inputs.find((i) => i.name === "backup_days")!;
    expect([1, 7].map((n) => settingText(days, n))).toEqual([
      "1 day",
      "7 days",
    ]);
  });
});

describe("Releasing a service", () => {
  it("is offered next to the deletion, and only for a web service", () => {
    const done = demoServices.map((s, i) => ({
      ...demoOperations[0],
      id: `done-${i}`,
      service_id: s.id,
      generation: s.generation,
      kind: "create",
      state: "succeeded",
    }));
    const html = renderToStaticMarkup(
      <ServiceGrid
        services={demoServices}
        operations={done}
        recorded={false}
        demo={false}
        connected
        mayCreate
        error=""
        templates={bundledTemplates}
        statesFor={() => []}
        mayRelease={(s, o) => s.template === "python-http" && isChangeable(o)}
        mayDelete={(_, o) => isChangeable(o)}
        onOpen={() => {}}
        onNew={() => {}}
        onRelease={() => {}}
        onDelete={() => {}}
        onConnect={() => {}}
        paging={null}
      />,
    );
    const machine = demoServices.find((s) => s.template === "virtual-machine")!;
    expect(html).toContain(`aria-label="Release ${inventory.name}"`);
    expect(html).toContain(`aria-label="Delete ${machine.name}"`);
    expect(html).not.toContain(`aria-label="Release ${machine.name}"`);
  });
  it("asks for no commit and says what changes and what stays", () => {
    const html = renderToStaticMarkup(
      <ReleaseDialog
        service={inventory}
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onRelease={() => {}}
      />,
    );
    expect(html).toContain(`Release ${inventory.name}?`);
    expect(html).toMatch(/Changes.*container.*Stays.*address/s);
    expect(html).toContain(
      "The old version answers until the new one is ready.",
    );
    expect(html).not.toContain("<input");
  });
  it("says that it starts by itself, and when it is at work", () => {
    const release = (change: Partial<Operation>) =>
      operationStatus(operation(1, { kind: "release", ...change })).label;
    expect(release({ state: "accepted" })).toBe("Waiting to be released");
    expect(release({ execution_step: "preparing" })).toBe("Releasing");
    expect(
      release({ state: "running", execution_step: "waiting_deployment" }),
    ).toBe("Releasing");
    expect(
      release({ state: "running", execution_step: "reconciliation_required" }),
    ).toBe("Needs reconciliation");
    const waiting = operation(1, { kind: "release" });
    expect(requestSentence(waiting, [], [])).toContain("starts by itself");
  });
  it("says after a failed release that nothing changed", () => {
    const failed = operation(1, { kind: "release", state: "failed" });
    expect(requestSentence(failed, [], [], "The build on GitHub failed.")).toBe(
      "This release did not happen. The build on GitHub failed. The version from before keeps running, and you can release again.",
    );
  });
  it("marks the build as the step where a failed release ended", () => {
    const failed = operation(1, {
      kind: "release",
      state: "failed",
      execution_step: "complete",
      finished_at: "2026-12-26T03:38:38Z",
      recorded_steps: [0, 1, 5],
    });
    expect(project(failed)).toEqual([
      "complete",
      "complete",
      "unknown",
      "failed",
      "unknown",
      "unknown",
    ]);
  });
});
