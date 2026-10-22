import { beforeEach, afterEach, describe, it, expect, vi } from "vitest";
const sdk = vi.hoisted(() => ({
  client: {
    authenticated: false,
    authServerUrl: "http://127.0.0.1:58080",
    realm: "idp",
    tokenParsed: { sub: "local-user" } as {
      sub: string;
      preferred_username?: string;
    },
    token: undefined as string | undefined,
    init: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
    updateToken: vi.fn(),
    clearToken: vi.fn(),
    onAuthLogout: undefined as (() => void) | undefined,
  },
}));
vi.mock("keycloak-js", () => ({
  default: vi.fn(function () {
    return sdk.client;
  }),
}));
beforeEach(() => {
  vi.resetModules();
  vi.clearAllMocks();
  sdk.client.authenticated = false;
  sdk.client.token = undefined;
  sdk.client.tokenParsed = { sub: "local-user" };
  sdk.client.init.mockResolvedValue(false);
  sdk.client.login.mockResolvedValue(undefined);
  sdk.client.updateToken.mockResolvedValue(true);
  sdk.client.clearToken.mockImplementation(() => {
    sdk.client.authenticated = false;
  });
  vi.stubEnv("VITE_OIDC_URL", "http://127.0.0.1:58080");
  vi.stubEnv("VITE_OIDC_REALM", "idp");
  vi.stubEnv("VITE_OIDC_CLIENT_ID", "platform-portal");
  vi.stubGlobal("location", { origin: "http://127.0.0.1:5173" });
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
describe("Browser identity lifecycle", () => {
  it("shows the authenticated account name without treating it as permission", async () => {
    const auth = await import("./auth");
    await auth.authenticate();
    expect(auth.accountLabel()).toBe("Signed-in user");
    sdk.client.authenticated = true;
    sdk.client.tokenParsed.preferred_username = "reader";
    expect(auth.accountLabel()).toBe("reader");
    sdk.client.authenticated = false;
    expect(auth.accountLabel()).toBe("Signed-in user");
  });
  it("refuses remote plaintext identity endpoints", async () => {
    vi.stubEnv("VITE_OIDC_URL", "http://remote.example.test");
    const auth = await import("./auth");
    await expect(auth.authenticate()).rejects.toThrow("HTTPS");
    expect(sdk.client.init).not.toHaveBeenCalled();
  });
  it("requires all public identity coordinates", async () => {
    vi.stubEnv("VITE_OIDC_CLIENT_ID", "");
    const auth = await import("./auth");
    expect(auth.configured()).toBe(false);
    await expect(auth.authenticate()).rejects.toThrow("Configure");
  });
  it("initializes the adapter once for concurrent callers and requires S256", async () => {
    const auth = await import("./auth");
    await Promise.all([auth.authenticate(), auth.authenticate()]);
    expect(sdk.client.init).toHaveBeenCalledTimes(1);
    expect(sdk.client.init).toHaveBeenCalledWith(
      expect.objectContaining({
        pkceMethod: "S256",
        flow: "standard",
        scope: "openid platform:read platform:write",
      }),
    );
  });
  it("allows a new attempt after failed adapter initialization", async () => {
    sdk.client.init.mockRejectedValueOnce(Error("network"));
    const auth = await import("./auth");
    await expect(auth.authenticate()).rejects.toThrow("network");
    await auth.authenticate();
    expect(sdk.client.init).toHaveBeenCalledTimes(2);
  });
  it("starts redirect login only on explicit action", async () => {
    const auth = await import("./auth");
    await auth.authenticate();
    expect(sdk.client.login).not.toHaveBeenCalled();
    await auth.authenticate(true);
    expect(sdk.client.login).toHaveBeenCalledWith({
      redirectUri: "http://127.0.0.1:5173/",
    });
  });
  it("can explicitly sign in again after a successful initialization later loses its session", async () => {
    sdk.client.init.mockImplementation(async () => {
      sdk.client.authenticated = true;
      return true;
    });
    const auth = await import("./auth");
    expect(await auth.authenticate()).toBe(true);
    sdk.client.updateToken.mockRejectedValueOnce(Error("expired"));
    await expect(auth.accessToken()).rejects.toThrow("expired");
    expect(await auth.authenticate()).toBe(false);
    expect(sdk.client.login).not.toHaveBeenCalled();
    await auth.authenticate(true);
    expect(sdk.client.login).toHaveBeenCalledOnce();
    expect(sdk.client.login).toHaveBeenCalledWith({
      redirectUri: "http://127.0.0.1:5173/",
    });
    expect(sdk.client.init).toHaveBeenCalledOnce();
  });
  it("clears expired tokens and informs the UI instead of leaving a connected workspace", async () => {
    const auth = await import("./auth");
    await auth.authenticate();
    sdk.client.authenticated = true;
    sdk.client.token = "private-memory-token";
    const lost = vi.fn();
    auth.onSessionLost(lost);
    sdk.client.updateToken.mockRejectedValueOnce(Error("expired"));
    await expect(auth.accessToken()).rejects.toThrow("expired");
    expect(sdk.client.clearToken).toHaveBeenCalledOnce();
    expect(lost).toHaveBeenCalledOnce();
    expect(auth.identity()).toBeNull();
  });
  it("forwards logout and permits removing a stale listener", async () => {
    const auth = await import("./auth");
    await auth.authenticate();
    const lost = vi.fn();
    const unsubscribe = auth.onSessionLost(lost);
    sdk.client.onAuthLogout?.();
    expect(lost).toHaveBeenCalledOnce();
    unsubscribe();
    sdk.client.onAuthLogout?.();
    expect(lost).toHaveBeenCalledOnce();
  });
});
