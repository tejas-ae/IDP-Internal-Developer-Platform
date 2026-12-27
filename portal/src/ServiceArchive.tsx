import type { Ref } from "react";
import { dateLabel, isDeleted } from "./domain";
import type { Operation, Service } from "./domain";
import { templateTitle } from "./templates";
import type { Template } from "./templates";

export type Archive = {
  /** What is in it. Null until somebody has opened it. */
  services: Service[] | null;
  /** The last request of each of them, the newest one first. */
  requests: Operation[];
  /** Something is being moved right now. */
  busy: boolean;
  /** Whether this person may move this service. */
  may: (service: Service) => boolean;
  onOpen: () => void;
  /** Into the archive, or out of it again. */
  onMove: (services: Service[], into: boolean) => Promise<void>;
};
/** Deleted services that nobody needs in the lists any more. Everything about them is still there. */
export function ServiceArchive({
  archive: { services, requests, busy, may, onOpen, onMove },
  templates,
  fold,
}: {
  archive: Archive;
  templates: Template[];
  fold: Ref<HTMLDetailsElement>;
}) {
  return (
    <details
      className="fold"
      ref={fold}
      onToggle={(e) => e.currentTarget.open && onOpen()}
    >
      <summary>
        Archive
        {services &&
          `, ${services.length || "no"} ${services.length === 1 ? "service" : "services"}`}
      </summary>
      <p className="muted small">
        {services && !services.length
          ? "A deleted service can wait here, so that the lists stay short."
          : "Nothing in here was erased. The requests, the proof and what it has cost are still on record, and the name stays reserved."}
      </p>
      {!!services?.length && (
        <ul className="archived">
          {requests.map((request) => {
            const service = services.find((s) => s.id === request.service_id)!;
            return (
              <li key={service.id}>
                <span>
                  <strong>{service.name}</strong>
                  <small>
                    {templateTitle(service.template, templates)},{" "}
                    {isDeleted(request) ? "deleted" : "cancelled"}{" "}
                    {dateLabel(request.finished_at)}
                  </small>
                </span>
                {may(service) && (
                  <button
                    disabled={busy}
                    aria-label={`Bring ${service.name} back`}
                    onClick={() => onMove([service], false)}
                  >
                    Bring back
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </details>
  );
}
