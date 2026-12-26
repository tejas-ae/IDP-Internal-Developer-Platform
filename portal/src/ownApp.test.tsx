import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { validMutation } from "./api";
import { listedRequest, matchesRequest } from "./controlCenter";
import { DeleteDialog } from "./DeleteDialog";
import {
  advanceDemo,
  demoOperations,
  demoOutputs,
  demoServices,
  demoStates,
} from "./demo";
import {
  describeSteps,
  isCancellable,
  isChangeable,
  isGone,
  normalizeOperation,
  normalizeService,
  operationStatus,
  project,
  visibleSteps,
} from "./domain";
import type { Operation, Service } from "./domain";
import { normalizeEvidence } from "./history";
import { Journey } from "./Journey";
import { ReleaseDialog } from "./ReleaseDialog";
import { ServiceGrid } from "./ServiceGrid";
import { requestSentence } from "./summary";

const COMMIT = "1234567" + "a".repeat(33);
const source = { repository: "tejas-ae/idp-example-app", branch: "main" };
const service: Service = {
  ...demoServices[0],
  name: "guestbook",
  template: "own-app",
  source,
};
const operation = (change: Partial<Operation> = {}): Operation => ({
  ...demoOperations[0],
  state: "accepted",
  execution_step: "accepted",
  delivery_status: "pending",
  requested_source_commit: COMMIT,
  recorded_steps: [0],
  ...change,
});
const reason = "GET / answered 404. It has to answer 200.";
const say = (o: Operation) =>
  requestSentence(
    o,
    project(o, "own-app"),
    describeSteps(o.kind, "own-app").map((s) => s.title),
  );

describe("An app that a developer brings along", () => {
  it("is built before anything is prepared for it", () => {
    expect(visibleSteps("create", "own-app")).toEqual([0, 3, 1, 2, 4, 5]);
    expect(visibleSteps("release", "own-app")).toEqual([0, 3, 1, 4, 5]);
    expect(visibleSteps("create")).toEqual([0, 1, 2, 3, 4, 5]);
    expect(describeSteps("create", "own-app")[3].description).toContain(
      "without any access to the cloud",
    );
  });
  it("shows the build while it runs, and its record afterwards", () => {
    const building = operation({ execution_step: "building" });
    expect(operationStatus(building)).toEqual({
      label: "Building",
      tone: "active",
    });
    expect(project(building, "own-app")[3]).toBe("active");
    expect(say(building)).toContain("Nothing is created before it answers");
    const preparing = operation({
      state: "running",
      execution_step: "preparing",
      recorded_steps: [0, 3],
    });
    const states = project(preparing, "own-app");
    expect([states[3], states[1], states[2]]).toEqual([
      "complete",
      "active",
      "unknown",
    ]);
  });
  it("says why a build failed and that the next commit is tried", () => {
    const failed = operation({ build_error: reason });
    expect(operationStatus(failed)).toEqual({
      label: "Build failed",
      tone: "failed",
    });
    expect(project(failed, "own-app")[3]).toBe("failed");
    expect(say(failed)).toBe(
      `Commit 1234567 was not accepted. ${reason} Push a correction, and it is built by itself.`,
    );
    expect(matchesRequest(failed, "attention")).toBe(true);
    // While the next one is built, the old reason is history.
    expect(
      operationStatus({ ...failed, execution_step: "building" }).label,
    ).toBe("Building");
  });
  it("tells the list the same as the single request", () => {
    const row = normalizeService({
      ...service,
      operation_id: "x",
      operation_kind: "create",
      operation_state: "accepted",
      operation_step: "accepted",
      operation_accepted_at: "2026-12-26T00:00:00Z",
      operation_delivery: "pending",
      operation_build_error: reason,
    });
    expect(row.source).toEqual(source);
    expect(operationStatus(listedRequest(row)!).label).toBe("Build failed");
    expect(
      normalizeOperation({ ...operation(), build_error: reason }).build_error,
    ).toBe(reason);
  });
  it.each([
    null,
    "x",
    { repository: "a/b/c", branch: "main" },
    { repository: "a/b" },
  ])("ignores an odd source %j", (odd) =>
    expect(normalizeService({ ...service, source: odd }).source).toBeNull(),
  );
  it("links the commit that runs", () => {
    const html = renderToStaticMarkup(
      <Journey
        service={service}
        services={[service]}
        operation={operation()}
        status={{ label: "Completed", tone: "complete" }}
        sentence=""
        titles={describeSteps("create", "own-app").map((s) => s.title)}
        states={project(operation(), "own-app")}
        visible={visibleSteps("create", "own-app")}
        selected={0}
        notice={null}
        historical={null}
        replay={null}
        copyable
        onService={() => {}}
        onStep={() => {}}
        onCopy={() => {}}
        onRelease={null}
        onDelete={() => {}}
        onReturn={() => {}}
      >
        {null}
      </Journey>,
    );
    expect(html).toContain(
      `href="https://github.com/${source.repository}/commit/${COMMIT}"`,
    );
    expect(html).toContain("1234567");
    expect(html).toContain('aria-label="Cancel guestbook"');
    expect(html.indexOf("Build and test")).toBeLessThan(
      html.indexOf("Provision infrastructure"),
    );
  });
  it("sends its settings, and the platform's own service sends none", () => {
    const body = { name: "guestbook", team: "platform", environment: "dev" };
    const sent = (template: string, more = {}) =>
      validMutation({
        method: "POST",
        path: "/v1/services",
        body: { ...body, template, ...more },
      });
    expect(
      sent("own-app", {
        inputs: { repository: source.repository, internet: false },
      }),
    ).toBe(true);
    expect(sent("own-app")).toBe(false);
    expect(sent("python-http")).toBe(true);
    expect(sent("python-http", { inputs: {} })).toBe(false);
  });
});

describe("Taking a request back", () => {
  it("is possible only while nobody works on it", () => {
    expect(isCancellable(operation())).toBe(true);
    expect(isCancellable(operation({ delivery_status: "held" }))).toBe(true);
    for (const change of [
      { execution_step: "building" },
      { execution_step: "preparing" },
      { state: "running" },
      { state: "succeeded" },
      { kind: "release" },
      { kind: "delete" },
      { delivery_status: "delivered" },
    ])
      expect(isCancellable(operation(change))).toBe(false);
    expect(isChangeable(operation())).toBe(false);
  });
  it("asks for no name, because nothing exists yet", () => {
    const html = renderToStaticMarkup(
      <DeleteDialog
        service={service}
        unstarted
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onDelete={() => {}}
      />,
    );
    expect(html).toContain("Cancel guestbook?");
    expect(html).toContain("Nothing has been created");
    expect(html).not.toContain("<input");
    expect(html).not.toMatch(/class="danger solid"[^>]*disabled/);
  });
  it("leaves the page like a deleted service", () => {
    const cancelled = operation({ state: "cancelled" });
    expect(isGone(cancelled)).toBe(true);
    expect(isGone(operation({ kind: "delete", state: "succeeded" }))).toBe(
      true,
    );
    // A cancelled release says nothing about the service.
    expect(isGone(operation({ kind: "release", state: "cancelled" }))).toBe(
      false,
    );
    expect(isGone(operation())).toBe(false);
    const html = renderToStaticMarkup(
      <ServiceGrid
        services={[
          {
            ...service,
            id: cancelled.service_id,
            generation: cancelled.generation,
          },
        ]}
        operations={[cancelled]}
        recorded={false}
        demo={false}
        connected
        mayCreate
        error=""
        templates={[]}
        statesFor={() => []}
        mayRelease={() => false}
        mayDelete={() => false}
        onOpen={() => {}}
        onNew={() => {}}
        onRelease={() => {}}
        onDelete={() => {}}
        onConnect={() => {}}
        paging={null}
      />,
    );
    expect(html).not.toContain("<strong>guestbook</strong>");
    expect(html).toContain("1 deleted or cancelled service.");
  });
  it("is told as what it was", () =>
    expect(
      requestSentence(
        operation({ state: "cancelled" }),
        [],
        [],
        "Cancelled before anything was created.",
      ),
    ).toBe("This request was cancelled before anything was created."));
});

describe("Releasing an own app", () => {
  it("names the branch whose newest commit is taken", () => {
    const html = renderToStaticMarkup(
      <ReleaseDialog
        service={service}
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onRelease={() => {}}
      />,
    );
    expect(html).toContain("newest commit of <strong>main</strong> in");
    expect(html).toContain("Only if it answers");
    expect(html).toContain("The commit it was built from");
  });
  it("counts as releasing while its commit is built", () =>
    expect(
      operationStatus(
        operation({ kind: "release", execution_step: "building" }),
      ).label,
    ).toBe("Releasing"));
});

describe("The record of a commit", () => {
  const record = (href: string | null, value = COMMIT) => {
    const o = operation();
    return () =>
      normalizeEvidence(
        {
          operation_id: o.id,
          service_id: o.service_id,
          generation: o.generation,
          coverage: "catalog_summary",
          observed_at: "2026-12-26T00:00:00Z",
          records: [
            {
              id: `${o.id}:app_source`,
              label: "x",
              value,
              kind: "source",
              node: null,
              recorded_at: null,
              href,
            },
          ],
        },
        o,
      ).records[0];
  };
  it("links to exactly this commit on GitHub", () => {
    const href = `https://github.com/${source.repository}/commit/${COMMIT}`;
    expect(record(href)()).toMatchObject({
      label: "Commit of your app",
      href,
      kind: "source",
    });
  });
  it.each([
    null,
    `https://github.com/${source.repository}/commit/${"b".repeat(40)}`,
    `https://example.com/${source.repository}/commit/${COMMIT}`,
    `https://github.com/${source.repository}/commit/${COMMIT}?x=1`,
    `javascript:alert(1)//${COMMIT}`,
  ])("refuses %s", (href) =>
    expect(record(href)).toThrow("Unsupported evidence destination"),
  );
});

describe("The demo", () => {
  it("builds an own app first and ends like every other service", () => {
    let current = operation({ id: "sent-here", recorded_steps: [] });
    const seen: string[] = [];
    while (!current.finished_at) {
      current = advanceDemo(current, "own-app", "2026-12-26T00:00:00Z");
      seen.push(current.execution_step);
      if (current.execution_step === "preparing")
        expect(demoStates(current, "own-app").slice(0, 4)).toEqual([
          "complete",
          "active",
          "waiting",
          "complete",
        ]);
    }
    expect(seen).toEqual([
      "building",
      "preparing",
      "provisioning",
      "waiting_deployment",
      "verifying_endpoint",
      "complete",
    ]);
    expect(new Set(demoStates(current, "own-app"))).toEqual(
      new Set(["complete"]),
    );
    expect(demoOutputs(current, "own-app")).toEqual([]);
  });
});
