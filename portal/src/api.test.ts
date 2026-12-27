import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("memory-only-token"),
  expireSession: vi.fn(),
}));
import { expireSession } from "./auth";
import {
  ApiError,
  apiFor,
  availableTemplates,
  pendingFor,
  request,
  savePending,
  validMutation,
  wasRefused,
  workspaces,
} from "./api";
import { bundledTemplates } from "./templates";
const id = "00000000-0000-0000-0000-000000000001";
const p = {
  owner: "issuer/realm/user",
  key: "same-request-identity",
  label: "example-api",
  method: "POST",
  path: "/v1/services",
  body: {
    team: "platform",
    name: "example-api",
    template: "python-http",
    environment: "dev",
  },
};
let stored = new Map<string, string>();
beforeEach(() => {
  vi.clearAllMocks();
  stored = new Map();
  vi.stubGlobal("sessionStorage", {
    getItem: (k: string) => stored.get(k) ?? null,
    setItem: (k: string, v: string) => stored.set(k, v),
    removeItem: (k: string) => stored.delete(k),
  });
});
afterEach(() => vi.unstubAllGlobals());
describe("Request boundary", () => {
  it("forgets a request only after a clear no", () => {
    expect(wasRefused(new ApiError(422, "There is no Dockerfile"))).toBe(true);
    // Here the catalog may have accepted it, so the same request is kept.
    for (const status of [401, 409, 500, 503])
      expect(wasRefused(new ApiError(status, "x"))).toBe(false);
    expect(wasRefused(new TypeError("Failed to fetch"))).toBe(false);
    expect(wasRefused(new DOMException("late", "TimeoutError"))).toBe(false);
  });
  it("captures each workspace prefix while requests overlap", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response("[]"));
    vi.stubGlobal("fetch", fetcher);
    const local = apiFor("local"),
      aws = apiFor("aws");
    // A new response object is needed for each concurrent body read.
    fetcher.mockImplementation(async () => new Response("[]"));
    await Promise.all([
      aws.teams(new AbortController().signal),
      local.teams(new AbortController().signal),
    ]);
    expect(fetcher.mock.calls.map((call) => call[0])).toEqual([
      "/api/v1/workspaces/aws/teams",
      "/api/v1/teams",
    ]);
  });
  it.each(["POST", "DELETE", "PUT", "PATCH"])(
    "rejects %s in the recorded workspace before sending",
    async (method) => {
      const fetcher = vi.fn();
      vi.stubGlobal("fetch", fetcher);
      await expect(
        request(
          "/v1/workspaces/aws/services",
          new AbortController().signal,
          method,
          p.body,
          p.key,
        ),
      ).rejects.toThrow("Unsupported mutation");
      expect(fetcher).not.toHaveBeenCalled();
    },
  );
  it("offers AWS only when the API marks it read only", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          '[{"id":"local","read_only":false},{"id":"aws","read_only":false}]',
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          '[{"id":"local","read_only":false},{"id":"aws","read_only":true}]',
        ),
      );
    vi.stubGlobal("fetch", fetcher);
    expect(await workspaces(new AbortController().signal)).toEqual(["local"]);
    expect(await workspaces(new AbortController().signal)).toEqual([
      "local",
      "aws",
    ]);
  });
  it("retains the same request after a network failure", async () => {
    const fetcher = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("network"))
      .mockResolvedValueOnce(new Response("{}", { status: 202 }));
    vi.stubGlobal("fetch", fetcher);
    savePending(p);
    await expect(
      request(p.path, new AbortController().signal, p.method, p.body, p.key),
    ).rejects.toThrow();
    const retry = pendingFor(p.owner)!;
    await request(
      retry.path,
      new AbortController().signal,
      retry.method,
      retry.body,
      retry.key,
    );
    expect(fetcher.mock.calls[0][1].body).toBe(fetcher.mock.calls[1][1].body);
    expect(fetcher.mock.calls[1][1].headers["Idempotency-Key"]).toBe(p.key);
  });
  it("never offers another identity a saved request", () => {
    savePending(p);
    expect(pendingFor("different-user")).toBeNull();
  });
  it.each([
    "/v1/services/../../admin",
    "/v1/services-extra",
    "https://example.invalid",
  ])("rejects tampered pending destination %s", (path) => {
    savePending({ ...p, path });
    expect(pendingFor(p.owner)).toBeNull();
  });
  it("accepts only generation checked release/delete requests", () => {
    expect(
      validMutation({
        method: "POST",
        path: `/v1/services/${id}/releases`,
        body: { expected_generation: 2 },
      }),
    ).toBe(true);
    expect(
      validMutation({
        method: "POST",
        path: `/v1/services/${id}/releases`,
        body: {},
      }),
    ).toBe(false);
    expect(
      validMutation({
        method: "DELETE",
        path: `/v1/services/${id}?expected_generation=2`,
      }),
    ).toBe(true);
    expect(
      validMutation({ method: "DELETE", path: `/v1/services/${id}` }),
    ).toBe(false);
  });
  it("sends the settings of a template, and none for a web service", () => {
    const send = (body: object) =>
      validMutation({ method: "POST", path: p.path, body });
    const machine = { ...p.body, template: "virtual-machine" };
    expect(
      send({ ...machine, inputs: { size: "t4g.small", disk_gb: 20 } }),
    ).toBe(true);
    expect(send({ ...machine, inputs: {} })).toBe(true);
    expect(send({ ...p.body, inputs: {} })).toBe(false);
    expect(send(machine)).toBe(false);
    for (const inputs of [
      [],
      null,
      { size: { nested: true } },
      { "disk-gb": 20 },
      { disk_gb: 20.5 },
      { size: "x".repeat(151) },
    ])
      expect(send({ ...machine, inputs })).toBe(false);
    expect(send({ ...machine, template: "../admin", inputs: {} })).toBe(false);
  });
  it("repeats one readable sentence about a refused setting, and nothing else", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        new Response('{"detail":"Disk: this value is not offered"}', {
          status: 422,
        }),
      )
      .mockResolvedValueOnce(
        new Response('{"detail":[{"input":"private value"}]}', { status: 422 }),
      )
      .mockResolvedValueOnce(new Response("no json", { status: 422 }));
    vi.stubGlobal("fetch", fetcher);
    const send = () =>
      request(p.path, new AbortController().signal, p.method, p.body, p.key);
    await expect(send()).rejects.toThrow("Disk: this value is not offered");
    await expect(send()).rejects.toThrow("Check the request fields.");
    await expect(send()).rejects.toThrow("Check the request fields.");
  });
  it("reads the kinds of services from the API", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(bundledTemplates)))
      .mockResolvedValueOnce(new Response("{}", { status: 404 }));
    vi.stubGlobal("fetch", fetcher);
    const signal = new AbortController().signal;
    expect(await availableTemplates(signal)).toEqual(bundledTemplates);
    expect(fetcher.mock.calls[0][0]).toBe("/api/v1/templates");
    await expect(availableTemplates(signal)).rejects.toMatchObject({
      status: 404,
    });
  });
  it("refuses arbitrary mutation fields before sending", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    await expect(
      request(
        p.path,
        new AbortController().signal,
        "POST",
        { ...p.body, activate: true },
        p.key,
      ),
    ).rejects.toThrow("Unsupported mutation");
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("returns a safe conflict message without reflecting server secrets", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(new Response("secret diagnostic", { status: 409 })),
    );
    try {
      await request(
        p.path,
        new AbortController().signal,
        p.method,
        p.body,
        p.key,
      );
      throw Error("missing failure");
    } catch (e) {
      expect(e).toBeInstanceOf(ApiError);
      expect(String(e)).not.toContain("secret");
      // Nobody knows who answered, so the same request is kept.
      expect(wasRefused(e)).toBe(false);
    }
  });
  it("says why the catalog refuses a change, and forgets the request", async () => {
    const detail = "shop and blog use this database. Disconnect it there first";
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(JSON.stringify({ detail }), { status: 409 }),
        ),
    );
    const refused = await request(
      p.path,
      new AbortController().signal,
      p.method,
      p.body,
      p.key,
    ).catch((e) => e);
    expect(refused.message).toBe(detail);
    expect(wasRefused(refused)).toBe(true);
  });
  it("ends the browser session when the API rejects its credentials", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("{}", { status: 401 })),
    );
    await expect(
      request("/v1/teams", new AbortController().signal),
    ).rejects.toThrow("session expired");
    expect(expireSession).toHaveBeenCalledOnce();
  });
  it("does not use cookies or permit redirected bearer requests", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response("[]"));
    vi.stubGlobal("fetch", fetcher);
    await request("/v1/teams", new AbortController().signal);
    expect(fetcher.mock.calls[0][1]).toMatchObject({
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
    });
    expect([...stored.values()].join("")).not.toContain("memory-only-token");
  });
});
