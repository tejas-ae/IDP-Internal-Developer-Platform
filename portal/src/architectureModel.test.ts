import { describe, expect, it } from "vitest";
import { demoOperations, demoServices } from "./fixtures";
import type { OperationEvidence } from "./history";
import type { WorkflowEvents } from "./workflowEvents";
import {
  architectureEdges,
  architectureGuide,
  architectureNodes,
  architecturePath,
  architectureReferences,
  relatedArchitectureEvents,
  scopedArchitectureRequest,
} from "./architectureModel";
import type { ArchitectureMode } from "./architectureModel";

const service = demoServices[1],
  operation = { ...demoOperations[1], workflow_run_id: "original-run" };
const history: WorkflowEvents = {
  operation_id: operation.id,
  coverage: "saved_workflow_history",
  observed_at: "2026-10-21T12:00:00Z",
  raw_event_count: 8,
  omitted_event_count: 6,
  events: [
    {
      id: "original-run:1",
      source: "saved_history",
      time: "2026-10-16T12:00:00.000000001Z",
      title: "Workflow started",
      detail: "Recorded attempt: 2",
      status: "active",
      node: 1,
    },
    {
      id: "original-run:8",
      source: "saved_history",
      time: "2026-10-16T12:00:01Z",
      title: "Workflow completed",
      detail: "Health is separate",
      status: "complete",
      node: 5,
    },
  ],
};
const evidence: OperationEvidence = {
  operation_id: operation.id,
  service_id: service.id,
  generation: service.generation,
  observed_at: history.observed_at,
  coverage: "catalog_summary",
  records: [
    {
      id: `${operation.id}:acceptance`,
      label: "Request acceptance",
      value: "accepted",
      kind: "catalog",
      node: 0,
      recorded_at: operation.accepted_at,
      href: null,
    },
    {
      id: `${operation.id}:image_digest`,
      label: "Recorded image digest",
      value: "sha256:" + "a".repeat(64),
      kind: "reference",
      node: null,
      recorded_at: null,
      href: null,
    },
  ],
};
describe("Architecture roles and bounded evidence", () => {
  it.each(["systems", "trust", "resources"] as ArchitectureMode[])(
    "keeps %s node identities and positions unique",
    (mode) => {
      const nodes = architectureNodes(mode);
      expect(new Set(nodes.map((n) => n.id)).size).toBe(nodes.length);
      expect(new Set(nodes.map((n) => n.slot)).size).toBe(nodes.length);
      for (const edge of architectureEdges(mode, "create")) {
        const from = nodes.find((n) => n.id === edge.from)!,
          to = nodes.find((n) => n.id === edge.to)!;
        expect(from).toBeDefined();
        expect(to).toBeDefined();
        expect(from.id).not.toBe(to.id);
        expect(architecturePath(from, to)).not.toMatch(/NaN|Infinity/);
      }
    },
  );
  it.each(["systems", "trust", "resources"] as ArchitectureMode[])(
    "draws no build, Git or cluster for a service that only needs Terraform: %s",
    (mode) => {
      const nodes = architectureNodes(mode, "virtual-machine"),
        ids = nodes.map((n) => n.id);
      expect(new Set(nodes.map((n) => n.slot)).size).toBe(nodes.length);
      for (const other of ["build", "git", "argo", "workflow", "repository"])
        expect(ids).not.toContain(other);
      const edges = architectureEdges(mode, "create", "virtual-machine");
      expect(edges).toHaveLength(nodes.length - 1);
      for (const edge of edges) {
        expect(ids).toContain(edge.from);
        expect(ids).toContain(edge.to);
      }
      for (const node of nodes)
        expect(architectureGuide(node)).toMatch(/\/docs\/[A-Z_]+\.md$/);
    },
  );
  it("puts the operator between the catalog and AWS", () => {
    const edges = architectureEdges("trust", "create", "virtual-machine");
    expect(edges.filter((e) => e.to === "cloud").map((e) => e.from)).toEqual([
      "operator",
    ]);
  });
  it("keeps release outside the infrastructure-provisioning edge", () => {
    expect(
      architectureEdges("systems", "release").some((e) => e.to === "runner"),
    ).toBe(false);
    expect(
      architectureEdges("systems", "create").some((e) => e.to === "runner"),
    ).toBe(true);
  });
  it("does not present separately admitted builds as workflow-dispatched builds", () => {
    const edges = architectureEdges("systems", "release");
    expect(edges.some((e) => e.from === "build" && e.to === "workflow")).toBe(
      true,
    );
    expect(edges.some((e) => e.from === "workflow" && e.to === "build")).toBe(
      false,
    );
  });
  it("does not turn deletion into a reversed build/provisioning sequence", () => {
    const edges = architectureEdges("systems", "delete");
    expect(edges.some((e) => e.from === "build" || e.to === "runner")).toBe(
      false,
    );
    expect(
      edges.find((e) => e.from === "workflow" && e.to === "git")!.label,
    ).toContain("Gated");
  });
  it("keeps unsupported operation kinds at the generic control boundary", () =>
    expect(architectureEdges("systems", "unsupported")).toHaveLength(3));
  it("marks every resource-scope edge as unverified", () => {
    const edges = architectureEdges("resources", "release");
    expect(edges).toHaveLength(8);
    expect(
      edges.every(
        (e) => e.from === "service" && e.label.includes("ownership unverified"),
      ),
    ).toBe(true);
  });
  it("retains runner authority in the trust design without claiming release provisioning", () =>
    expect(
      architectureEdges("trust", "release").some((e) => e.to === "runner"),
    ).toBe(true));
  it("accepts matching current and historical requests without replacing current service intent", () => {
    expect(scopedArchitectureRequest(service, operation)).toBe(operation);
    const historical = { ...operation, id: "earlier", generation: 1 };
    expect(scopedArchitectureRequest(service, historical)).toBe(historical);
    expect(service.generation).toBe(2);
  });
  it.each(["service", "future", "zero", "fraction", "current_id", "missing"])(
    "rejects an inconsistent %s selection",
    (change) => {
      const value =
        change === "missing"
          ? null
          : {
              ...operation,
              ...(change === "service"
                ? { service_id: "other" }
                : change === "future"
                  ? { generation: 3 }
                  : change === "zero"
                    ? { generation: 0 }
                    : change === "fraction"
                      ? { generation: 1.5 }
                      : { id: "other" }),
            };
      expect(scopedArchitectureRequest(service, value)).toBeNull();
    },
  );
  it("does not attach a request when no authorized service is loaded", () =>
    expect(scopedArchitectureRequest(undefined, operation)).toBeNull());
  it("keeps original saved record IDs, timestamps and attempt text", () => {
    const result = relatedArchitectureEvents(
      architectureNodes("systems").find((n) => n.id === "workflow")!,
      operation,
      history,
    );
    expect(result).toEqual([history.events[0]]);
    expect(result[0].time).toBe("2026-10-16T12:00:00.000000001Z");
    expect(result[0].detail).toContain("attempt: 2");
  });
  it.each(["demo", "catalog"] as const)(
    "never treats %s rows as saved workflow records",
    (source) => {
      const node = architectureNodes("systems").find(
        (n) => n.id === "workflow",
      )!;
      expect(
        relatedArchitectureEvents(node, operation, {
          ...history,
          events: [{ ...history.events[0], source }],
        }),
      ).toEqual([]);
    },
  );
  it("refuses history from another operation or unavailable coverage", () => {
    const node = architectureNodes("systems").find((n) => n.id === "workflow")!;
    expect(
      relatedArchitectureEvents(node, operation, {
        ...history,
        operation_id: "other",
      }),
    ).toEqual([]);
    expect(
      relatedArchitectureEvents(node, operation, {
        ...history,
        coverage: "unavailable",
      }),
    ).toEqual([]);
  });
  it("does not use a workflow record as native resource ownership", () => {
    const node = architectureNodes("resources").find(
      (n) => n.id === "repository",
    )!;
    expect(relatedArchitectureEvents(node, operation, history)).toEqual([]);
  });
  it("separates operation-wide references from catalog acceptance", () =>
    expect(architectureReferences(operation, evidence)).toEqual([
      evidence.records[1],
    ]));
  it.each(["operation_id", "service_id", "generation"])(
    "rejects mixed %s evidence",
    (key) =>
      expect(
        architectureReferences(operation, {
          ...evidence,
          [key]: key === "generation" ? 1 : "other",
        }),
      ).toEqual([]),
  );
  it("keeps references unavailable without a matching operation", () =>
    expect(architectureReferences(null, evidence)).toEqual([]));
  it("uses maintained repository guides without resource-derived destinations", () => {
    for (const mode of ["systems", "trust", "resources"] as ArchitectureMode[])
      for (const node of architectureNodes(mode))
        expect(architectureGuide(node)).toMatch(
          /^https:\/\/github\.com\/tejas-ae\/IDP-Internal-Developer-Platform\/blob\/main\/docs\/[A-Z_]+\.md$/,
        );
  });
  it("rejects self-connections rather than drawing invalid geometry", () => {
    const node = architectureNodes("systems")[0];
    expect(() => architecturePath(node, node)).toThrow();
  });
});
