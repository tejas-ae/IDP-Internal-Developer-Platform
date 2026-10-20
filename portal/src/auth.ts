import Keycloak from "keycloak-js";
let session: Keycloak | null = null;
let init: Promise<boolean> | null = null;
export function configured() {
  return !!(
    import.meta.env.VITE_OIDC_URL &&
    import.meta.env.VITE_OIDC_REALM &&
    import.meta.env.VITE_OIDC_CLIENT_ID
  );
}
export function identity() {
  return session?.authenticated
    ? `${session.authServerUrl}/realms/${session.realm}:${session.tokenParsed?.sub}`
    : null;
}
export async function authenticate(login = false): Promise<boolean> {
  if (!configured())
    throw Error(
      "Configure the dedicated portal browser client first. See portal/README.md.",
    );
  if (!session) {
    const url = new URL(import.meta.env.VITE_OIDC_URL);
    if (
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      !(
        url.protocol === "https:" ||
        (url.protocol === "http:" &&
          ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))
      )
    )
      throw Error("Use HTTPS or a loopback identity server.");
    session = new Keycloak({
      url: url.href,
      realm: import.meta.env.VITE_OIDC_REALM,
      clientId: import.meta.env.VITE_OIDC_CLIENT_ID,
    });
    init = session.init({
      pkceMethod: "S256",
      flow: "standard",
      responseMode: "query",
      checkLoginIframe: false,
      scope: "openid platform:read platform:write",
    });
  }
  const ok = await init;
  if (!ok && login) await session.login({ redirectUri: location.origin + "/" });
  return !!session.authenticated;
}
export async function accessToken() {
  if (!session?.authenticated)
    throw Error("Sign in to connect your workspace.");
  try {
    await session.updateToken(30);
  } catch {
    session.clearToken();
    throw Error("Session expired. Sign in again.");
  }
  if (!session.token) throw Error("Sign in again.");
  return session.token;
}
export function signOut() {
  if (session?.authenticated)
    return session.logout({ redirectUri: location.origin + "/" });
  return Promise.resolve();
}
