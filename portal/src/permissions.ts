import type { Service } from "./domain";
import type { PendingRequest } from "./api";
export type Membership = { slug: string; role: string };
export function mayWrite(team: string | null, memberships: Membership[]) {
  return (
    !!team && memberships.some((m) => m.slug === team && m.role === "writer")
  );
}
export function requestTeam(
  request: PendingRequest,
  services: Service[],
): string | null {
  if (request.method === "POST" && request.path === "/v1/services") {
    const team = (request.body as { team?: unknown })?.team;
    return typeof team === "string" ? team : null;
  }
  const id = request.path.match(
    /^\/v1\/services\/([a-f0-9-]{36})(?:\/releases|\?expected_generation=[1-9][0-9]*)$/,
  )?.[1];
  return services.find((s) => s.id === id)?.team ?? null;
}
