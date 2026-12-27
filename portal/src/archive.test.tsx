import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("memory-only-token"),
  expireSession: vi.fn(),
}));
import { ApiError, apiFor, validMutation, wasRefused } from "./api";
import { paidAt, runsOf } from "./demo/run";
import { archivedOf, operationsOf, servicesOf } from "./demo/store";
import type { Demo } from "./demo/store";
import { archive, newWorld } from "./demo/world";
import type { World } from "./demo/world";
import type { Service } from "./domain";
import { demoServices } from "./fixtures";
import { ServiceGrid } from "./ServiceGrid";
import type { Archive } from "./ServiceArchive";

const signal = AbortSignal.timeout(10_000);
const NOW = Date.parse("2026-12-27T12:00:00Z");
const demoOf = (world: World): Demo => ({
  now: NOW,
  world,
  runs: runsOf(world),
  logOf: () => [],
});
const names = (services: Service[]) => services.map((s) => s.name);
afterEach(() => vi.unstubAllGlobals());

describe("Asking the API", () => {
  const answers = (...bodies: unknown[]) => {
    const fetched = vi.fn();
    for (const body of bodies)
      fetched.mockResolvedValueOnce(
        body instanceof Response ? body : Response.json(body),
      );
    vi.stubGlobal("fetch", fetched);
    return fetched;
  };
  const ids = demoServices.map((s) => s.id);
  it("sends the chosen services and which way they go", async () => {
    const fetched = answers({ archived: true, moved: 2 });
    await apiFor("local").archive(ids.slice(0, 2), true, signal);
    const [path, { method, body, headers }] = fetched.mock.calls[0];
    expect([path, method]).toEqual(["/api/v1/archive", "PUT"]);
    expect(JSON.parse(body)).toEqual({
      services: ids.slice(0, 2),
      archived: true,
    });
    // Sending it twice changes nothing, so there is no key.
    expect(headers).not.toHaveProperty("Idempotency-Key");
  });
  it("reads the archive to its end, and the list without it", async () => {
    const row = { ...demoServices[0], archived_at: "2026-12-27T17:00:00Z" };
    const full = Array.from({ length: 100 }, () => row);
    const fetched = answers(full, [row], [row]);
    expect(await apiFor("local").archived(signal)).toHaveLength(101);
    await apiFor("local").services(signal);
    expect(fetched.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/services?archived=true&limit=100&offset=0",
      "/api/v1/services?archived=true&limit=100&offset=100",
      "/api/v1/services?limit=50&offset=0",
    ]);
  });
  it("does not take the list of an older API for the archive", async () => {
    answers(demoServices);
    expect(await apiFor("local").archived(signal)).toEqual([]);
  });
  it("says why something cannot be moved", async () => {
    const detail =
      "Only a deleted or cancelled service can go into the archive";
    answers(Response.json({ detail }, { status: 409 }));
    const no = await apiFor("local")
      .archive([ids[0]], true, signal)
      .catch((e) => e);
    expect(no).toBeInstanceOf(ApiError);
    expect(no.message).toBe(detail);
    expect(wasRefused(no)).toBe(true);
  });
  it.each([
    { services: [], archived: true },
    { services: ["all"], archived: true },
    { services: Array(101).fill(ids[0]), archived: true },
    { services: [ids[0]], archived: "yes" },
    { services: [ids[0]], archived: true, erase: true },
  ])("sends nothing that is unclear: %#", (body) =>
    expect(validMutation({ method: "PUT", path: "/v1/archive", body })).toBe(
      false,
    ),
  );
});

describe("The archive of the demo", () => {
  const world = newWorld(NOW);
  const gone = world.services.find((s) => s.name === "notifications")!;
  it("takes a deleted service out of the list and brings it back", () => {
    const before = demoOf(world);
    const after = demoOf(archive(world, [gone.id], true));
    expect(names(archivedOf(before))).toEqual([]);
    expect(names(archivedOf(after))).toEqual(["notifications"]);
    expect(names(servicesOf(after))).toEqual(
      names(servicesOf(before)).filter((name) => name !== "notifications"),
    );
    // Its requests and what it has cost are still there.
    expect(operationsOf(after)).toEqual(operationsOf(before));
    expect(paidAt(after.runs, NOW)).toEqual(paidAt(before.runs, NOW));
    const back = archive(after.world, [gone.id], false);
    expect(servicesOf(demoOf(back))).toEqual(servicesOf(before));
  });
  it("holds a service once, however often it is moved there", () => {
    const twice = archive(archive(world, [gone.id], true), [gone.id], true);
    expect(twice.archived).toEqual([gone.id]);
  });
});

describe("The archive below the services", () => {
  const demo = demoOf(newWorld(NOW));
  const [all, operations] = [servicesOf(demo), operationsOf(demo)];
  const gone = all.find((s) => s.name === "notifications")!;
  const show = (change: Partial<Archive> | null, services = all) =>
    renderToStaticMarkup(
      <ServiceGrid
        services={services}
        operations={operations}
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
        archive={
          change
            ? {
                services: null,
                requests: [],
                busy: false,
                may: () => true,
                onOpen: () => {},
                onMove: async () => {},
                ...change,
              }
            : undefined
        }
      />,
    );
  const full = {
    services: [gone],
    requests: operations.filter(
      (o) => o.service_id === gone.id && o.kind === "delete",
    ),
  };
  it("offers to move what is deleted, and nothing else", () => {
    expect(show({})).toContain("Move it to the archive");
    const rest = all.filter((s) => s !== gone);
    expect(show({}, rest)).not.toContain("to the archive");
    // Whoever may only read sees the archive, but moves nothing.
    const reader = show({ ...full, may: () => false });
    expect(reader).toContain("Archive, 1 service");
    expect(reader).not.toContain("Move it to the archive");
    expect(reader).not.toContain("Bring back");
  });
  it("says what is in it, since when, and that nothing was erased", () => {
    const html = show(full);
    expect(html).toContain("<strong>notifications</strong>");
    expect(html).toMatch(/Python web service, deleted [A-Z][a-z]{2} \d+/);
    expect(html).toContain('aria-label="Bring notifications back"');
    expect(html).toContain("Nothing in here was erased.");
    // Nobody has opened it yet, so nobody knows how much is in it.
    expect(show({})).toContain("<summary>Archive</summary>");
    expect(show({ services: [] })).toContain("Archive, no services");
  });
  it("stands behind the way to a new service when the list is empty", () => {
    const html = show(full, []);
    expect(html.indexOf("Create a service")).toBeGreaterThan(0);
    expect(html.indexOf("Create a service")).toBeLessThan(
      html.indexOf("Archive, 1 service"),
    );
  });
  it("is missing in a recorded catalog, where nothing can be moved", () => {
    const html = show(null);
    expect(html).toContain("1 deleted service.");
    expect(html).not.toContain("rchive");
  });
});
