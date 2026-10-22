import Keycloak from "keycloak-js";
let session: Keycloak | null = null;
let init: Promise<boolean> | null = null;
const sessionListeners = new Set<() => void>();
export function onSessionLost(listener: () => void) {
  sessionListeners.add(listener);
  return () => {
    sessionListeners.delete(listener);
  };
}
export function expireSession() {
  session?.clearToken();
  sessionListeners.forEach((listener) => listener());
}
export function configured() {
  return !!(
    import.meta.env.VITE_OIDC_URL &&
    import.meta.env.VITE_OIDC_REALM &&
    import.meta.env.VITE_OIDC_CLIENT_ID
  );
}
export function identity() {
  return session?.authenticated &&
    typeof session.tokenParsed?.sub === "string" &&
    session.tokenParsed.sub.length > 0
    ? `${session.authServerUrl}/realms/${session.realm}:${session.tokenParsed?.sub}`
    : null;
}
export function accountLabel() {
  const username = session?.tokenParsed?.preferred_username;
  return session?.authenticated &&
    typeof username === "string" &&
    username.length > 0 &&
    username.length <= 80
    ? username
    : "Signed-in user";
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
    session.onAuthLogout = () =>
      sessionListeners.forEach((listener) => listener());
    init = session
      .init({
        pkceMethod: "S256",
        flow: "standard",
        responseMode: "query",
        checkLoginIframe: false,
        scope: "openid platform:read platform:write",
      })
      .catch((error) => {
        session = null;
        init = null;
        throw error;
      });
  }
  await init;
  if (!session.authenticated && login)
    await session.login({ redirectUri: location.origin + "/" });
  return !!session.authenticated;
}
export async function accessToken() {
  if (!session?.authenticated)
    throw Error("Sign in to connect your workspace.");
  try {
    await session.updateToken(30);
  } catch {
    expireSession();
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
