import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("memory-only-token"),
  expireSession: vi.fn(),
}));
import { apiFor, validMutation } from "./api";
import { listedRequest, matchesRequest } from "./controlCenter";
import { advanceDemo, demoOperations, demoServices } from "./demo";
import {
  canComeBack,
  describeSteps,
  isChangeable,
  nodeFor,
  normalizeOperation,
  normalizeService,
  operationStatus,
  project,
  runningVersion,
  visibleSteps,
} from "./domain";
import type { Operation, Service } from "./domain";
import { Journey } from "./Journey";
import { OperationHistory } from "./OperationHistory";
import { ReleaseDialog } from "./ReleaseDialog";
import { ServiceControlCenter } from "./ServiceControlCenter";
import { requestSentence } from "./summary";

const [FIRST, SECOND] = ["1", "2"].map((n) => n.repeat(40));
const service: Service = {
  ...demoServices[0],
  name: "guestbook",
  template: "own-app",
  source: { repository: "tejas-ae/idp-example-app", branch: "main" },
  every_push: true,
};
const reason =
  "GET /healthz answered 500 in the cluster. It has to answer 200.";
const operation = (
  generation: number,
  change: Partial<Operation> = {},
): Operation => ({
  ...demoOperations[0],
  id: demoOperations[generation].id,
  kind: generation === 1 ? "create" : "release",
  generation,
  state: "succeeded",
  execution_step: "complete",
  delivery_status: "delivered",
  dispatch_state: "ready",
  finished_at: "2026-12-26T14:00:00Z",
  requested_source_commit: generation === 2 ? SECOND : FIRST,
  recorded_steps: [0, 1, 3, 4, 5],
  ...change,
});
const created = operation(1);
const taken = operation(2, {
  state: "failed",
  went_back: true,
  trigger: "push",
  recorded_steps: [0, 1, 3, 5],
});
const back = operation(3, { trigger: "return", version_of: created.id });
const say = (o: Operation, why?: string) =>
  requestSentence(
    o,
    project(o, "own-app"),
    describeSteps(o.kind, "own-app", !!o.version_of).map((s) => s.title),
    why,
  );

describe("A version that was not healthy", () => {
  it("shows where it failed, and that the one from before came back", () => {
    expect(operationStatus(taken)).toEqual({
      label: "Taken back",
      tone: "failed",
    });
    expect(nodeFor(taken)).toBe(4);
    const states = project(taken, "own-app");
    expect([states[3], states[4], states[5]]).toEqual([
      "complete",
      "failed",
      "unknown",
    ]);
    expect(say(taken, reason)).toBe(
      `This version was started and was not healthy. ${reason} The version from before came back.`,
    );
    // A release that was closed early never got that far.
    const closed = { ...taken, went_back: false };
    expect([nodeFor(closed), operationStatus(closed).label]).toEqual([
      3,
      "Failed",
    ]);
  });
  it("says what is going on while the good version comes back, and why", () => {
    const working = { ...back, state: "running", finished_at: null };
    working.execution_step = "waiting_deployment";
    expect(operationStatus(working).label).toBe("Going back");
    expect(say(working, reason)).toContain(
      `is not healthy. ${reason} The last good one is coming back.`,
    );
    const waiting = {
      ...working,
      state: "accepted",
      execution_step: "accepted",
      delivery_status: "held",
    };
    expect(operationStatus(waiting).label).toBe("Waiting to go back");
    expect(matchesRequest(waiting, "operator")).toBe(true);
    expect(say(back, reason)).toMatch(
      /^Version 1111111 is online again since .* was not healthy\. GET/,
    );
    // It asks for a person like everything else that stops.
    const stopped = { ...working, execution_step: "reconciliation_required" };
    expect(operationStatus(stopped).label).toBe("Needs reconciliation");
  });
  it("builds nothing for the way back", () => {
    const step = describeSteps("release", "own-app", true)[3];
    expect(step.title).toBe("Take the earlier image");
    expect(describeSteps("release", "own-app")[3].title).toBe("Build and test");
    let next: Operation = {
      ...back,
      state: "accepted",
      execution_step: "accepted",
      finished_at: null,
    };
    const seen: string[] = [];
    while (!next.finished_at) {
      next = advanceDemo(next, "own-app", "2026-12-26T14:01:00Z");
      seen.push(next.execution_step);
    }
    expect(seen).not.toContain("building");
    expect(visibleSteps("release", "own-app")).toEqual([0, 3, 1, 4, 5]);
  });
  it("reads all of this from the API and from the list", () => {
    const read = normalizeOperation({ ...taken, because: "x" });
    expect([read.went_back, read.trigger]).toEqual([true, "push"]);
    expect(normalizeOperation({ ...created, trigger: 5 }).trigger).toBeNull();
    const row = normalizeService({
      ...service,
      operation_id: back.id,
      operation_kind: "release",
      operation_state: "running",
      operation_step: "preparing",
      operation_accepted_at: "2026-12-26T14:00:00Z",
      operation_trigger: "return",
      operation_version_of: created.id,
    });
    expect(row.every_push).toBe(true);
    expect(operationStatus(listedRequest(row)!).label).toBe("Going back");
    expect(
      normalizeService({ ...service, every_push: "yes" }).every_push,
    ).toBeNull();
  });
});

describe("Going back by hand", () => {
  it("offers versions that were online and are not online now", () => {
    expect([created, taken, back].map(canComeBack)).toEqual([
      true,
      false,
      false,
    ]);
    // A return runs the version that it brought back.
    expect(runningVersion([created, taken, back])).toBe(created.id);
    const good = operation(2);
    expect(runningVersion([good, created])).toBe(good.id);
    const closed = operation(3, { state: "failed" });
    expect(runningVersion([closed, good, created])).toBe(good.id);
    expect(isChangeable(closed)).toBe(true);
  });
  const journey = (onGoBack: (() => void) | null) =>
    renderToStaticMarkup(
      <Journey
        service={service}
        services={[service]}
        operation={created}
        status={operationStatus(created)}
        sentence=""
        titles={describeSteps("create", "own-app").map((s) => s.title)}
        states={project(created, "own-app")}
        visible={visibleSteps("create", "own-app")}
        selected={0}
        notice={null}
        historical="Viewing generation 1."
        replay={null}
        copyable
        onService={() => {}}
        onStep={() => {}}
        onCopy={() => {}}
        onRelease={null}
        onDelete={null}
        onReturn={() => {}}
        onGoBack={onGoBack}
      >
        {null}
      </Journey>,
    );
  it("has its button where the earlier version is shown", () => {
    expect(journey(() => {})).toMatch(
      /Return to current operation.*Go back to this version/s,
    );
    expect(journey(null)).not.toContain("Go back to this version");
    expect(journey(null)).toContain("Every push is released");
  });
  it("names the version and promises no build", () => {
    const html = renderToStaticMarkup(
      <ReleaseDialog
        service={service}
        earlier={created}
        demo={false}
        busy={false}
        error=""
        allowed
        onClose={() => {}}
        onRelease={() => {}}
      />,
    );
    expect(html).toContain("Go back to version 1111111?");
    expect(html).toContain("nothing is built");
    expect(html).toContain("The next push is released again.");
    expect(html).not.toContain("newest");
  });
  it("sends the earlier request and nothing else", () => {
    const path = `/v1/services/${created.id}/releases`;
    const send = (body: unknown) =>
      validMutation({ method: "POST", path, body });
    expect(send({ expected_generation: 3, version_of: created.id })).toBe(true);
    expect(send({ expected_generation: 3 })).toBe(true);
    expect(send({ expected_generation: 3, version_of: "latest" })).toBe(false);
    expect(send({ version_of: created.id })).toBe(false);
  });
});

describe("Releasing every push", () => {
  const center = (change: Partial<Service>, more = {}) =>
    renderToStaticMarkup(
      <ServiceControlCenter
        service={{ ...service, ...change }}
        services={[service]}
        operation={{ ...created, generation: service.generation }}
        kind="Your own app"
        outputs={[]}
        evidence={null}
        loading={false}
        error=""
        canChange
        switching={false}
        restriction=""
        demo={false}
        onService={() => {}}
        onRequest={() => {}}
        onEvidence={() => {}}
        onEveryPush={() => {}}
        onRelease={() => {}}
        onDelete={() => {}}
        {...more}
      />,
    );
  const control = (html: string) =>
    html.match(/<input[^>]*role="switch"[^>]*>/)?.[0];
  it("is a switch of the service, and says what it does", () => {
    const html = center({});
    expect(control(html)).toContain("checked");
    expect(control(center({ every_push: false }))).not.toContain("checked");
    expect(html).toMatch(/New commits on the branch <b>main<\/b> go\s+online/);
    expect(html).toContain("the last good version comes back");
    // Nobody can use it without write access, or while an answer is missing.
    for (const state of [{ canChange: false }, { switching: true }])
      expect(control(center({}, state))).toContain("disabled");
  });
  it("is not there for a service without a branch of its own", () => {
    expect(control(center({ every_push: null, source: null }))).toBe(undefined);
  });
  it("shows in the history who asked for a version", () => {
    const items = [back, { ...taken, went_back: true }, created];
    const html = renderToStaticMarkup(
      <OperationHistory
        services={[service]}
        service={{ ...service, generation: 3 }}
        page={{
          service_id: service.id,
          items,
          next_before_generation: null,
          observed_at: "2026-12-26T14:00:00Z",
          coverage: "operation_snapshots",
        }}
        loading={false}
        error=""
        onService={() => {}}
        onSelect={() => {}}
        onRefresh={() => {}}
        onOlder={() => {}}
      />,
    );
    expect(html).toContain("Back to 1111111, by itself");
    expect(html).toContain("Version 2222222, after a push");
    expect(html).toContain("Taken back");
  });
  afterEach(() => vi.unstubAllGlobals());
  it("sends the switch and takes the answer of the catalog", async () => {
    const fetcher = vi
      .fn()
      .mockImplementation(
        async () => new Response(JSON.stringify({ enabled: true })),
      );
    vi.stubGlobal("fetch", fetcher);
    const { releaseEveryPush } = apiFor("local");
    const signal = new AbortController().signal;
    expect(await releaseEveryPush(service.id, true, signal)).toBe(true);
    const [path, sent] = fetcher.mock.calls[0];
    expect([path, sent.method, sent.body]).toEqual([
      `/api/v1/services/${service.id}/every-push`,
      "PUT",
      '{"enabled":true}',
    ]);
    const path2 = `/v1/services/${service.id}/every-push`;
    for (const body of [undefined, {}, { enabled: "yes" }])
      expect(validMutation({ method: "PUT", path: path2, body })).toBe(false);
  });
});
