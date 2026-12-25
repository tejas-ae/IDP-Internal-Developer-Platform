import { dateLabel } from "./domain";
import type { Service, Status } from "./domain";

/** After two minutes without news, an answer is only the last one and not the current one. */
export const CURRENT_FOR = 120_000;

export function clock(value: string) {
  return new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}
/** What the automatic check knows right now, or null when it knows nothing current. */
export function currentHealth(
  service: Service,
  now = Date.now(),
): { tone: Status; label: string; detail: string } | null {
  const check = service.health_check;
  if (!check || service.desired_state === "absent") return null;
  if (now - Date.parse(check.checked_at) > CURRENT_FOR) return null;
  return check.status === "healthy"
    ? {
        tone: "complete",
        label: "Healthy now",
        detail: `checked ${clock(check.checked_at)}`,
      }
    : {
        tone: "failed",
        label: "Not answering",
        detail: `since ${clock(check.since)}`,
      };
}
/** One line for a card: the current answer, or else the last one that was recorded. */
export function healthLine(service: Service, recorded = false) {
  const current = currentHealth(service);
  if (current) return `${current.label}, ${current.detail}`;
  if (service.health_check && service.desired_state !== "absent")
    return `Last answer ${dateLabel(service.health_check.checked_at)}`;
  return service.observed_health && service.observed_at
    ? `${recorded ? "Recorded" : "Last seen"} ${service.observed_health}, ${dateLabel(service.observed_at)}`
    : "No health observation";
}
/** Healthy as far as anybody knows: asked just now if possible, recorded otherwise. */
export function seemsHealthy(service: Service) {
  const current = currentHealth(service);
  return current
    ? current.tone === "complete"
    : service.observed_health === "healthy";
}
